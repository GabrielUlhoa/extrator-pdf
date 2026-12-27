"""Lê o PDF, decide página a página entre texto nativo e OCR e devolve palavras com posição."""

import base64
import io
import resource
import time
from pathlib import Path

import numpy as np
import pdfplumber
import pypdfium2 as pdfium
import pytesseract
from PIL import Image, ImageFilter, ImageOps

from .config import Config
from .isolamento import ErroLeitura, executar_isolado
from .modelos import Leitura, Pagina, Palavra

MAX_LADO_PX = 5000  # evita que uma página gigante vire uma imagem de vários gigabytes
MAX_PALAVRAS = 6_000  # no documento inteiro; uma nota comum tem menos de 500


def verificar_arquivo(caminho: Path, config: Config) -> None:
    """Checagens baratas, feitas antes de abrir o PDF."""
    try:
        tamanho = caminho.stat().st_size
        with caminho.open("rb") as arquivo:
            inicio = arquivo.read(1024)
    except OSError:
        raise ErroLeitura("Não foi possível abrir o arquivo.") from None
    if tamanho == 0:
        raise ErroLeitura("O arquivo está vazio.")
    if tamanho > config.max_mb * 1024 * 1024:
        raise ErroLeitura(f"O arquivo passa do limite de {config.max_mb:g} MB.")
    if b"%PDF-" not in inicio:
        raise ErroLeitura("O arquivo não é um PDF.")


def _abrir(caminho: Path) -> pdfium.PdfDocument:
    try:
        return pdfium.PdfDocument(caminho)
    except pdfium.PdfiumError as erro:
        if "password" in str(erro).lower():
            raise ErroLeitura("O PDF está protegido por senha.") from None
        raise ErroLeitura("O PDF está corrompido ou incompleto.") from None


def _renderizar(pagina: pdfium.PdfPage, dpi: int) -> Image.Image:
    maior = max(pagina.get_size())
    if maior <= 0:
        raise ErroLeitura("O PDF tem uma página com dimensões inválidas.")
    escala = min(dpi / 72, MAX_LADO_PX / maior)
    return pagina.render(scale=escala).to_pil().convert("L")


def _palavras_nativas(pagina: pdfplumber.page.Page) -> list[Palavra]:
    # Texto inclinado é quase sempre marca d'água ou carimbo e só embaralharia as linhas.
    # O atributo "upright" do pdfplumber não basta: ele aceita inclinações de até 90 graus.
    reto = pagina.filter(
        lambda o: o["object_type"] != "char" or abs(o["matrix"][1]) < 0.05 * abs(o["matrix"][0])
    )
    return [
        Palavra(texto=p["text"], x0=p["x0"], x1=p["x1"], topo=p["top"], base=p["bottom"])
        for p in reto.dedupe_chars().extract_words(x_tolerance_ratio=0.15, y_tolerance=2)
    ]


def _texto_utilizavel(palavras: list[Palavra], minimo: int) -> bool:
    texto = "".join(p.texto for p in palavras)
    legiveis = sum(c.isalnum() for c in texto)
    # "(cid:12)" e o caractere de substituição indicam fonte sem mapa de texto.
    ruins = 6 * texto.count("(cid:") + texto.count("\ufffd")
    return legiveis >= minimo and ruins < 0.1 * len(texto)


def _digitalizada(pagina: pdfplumber.page.Page) -> bool:
    """Imagem de página inteira: o texto por cima é OCR de terceiros, sem confiança conhecida."""
    area = float(pagina.width * pagina.height)
    return any(i["width"] * i["height"] >= 0.7 * area for i in pagina.images)


def _angulo(imagem: Image.Image) -> float:
    """Inclinação da página pelo perfil de projeção: linhas retas concentram a tinta."""
    pequena = imagem.copy()
    pequena.thumbnail((900, 900))
    tinta = Image.fromarray(np.where(np.asarray(pequena) < 140, 255, 0).astype(np.uint8))

    def nota(angulo: float) -> float:
        soma = np.asarray(tinta.rotate(angulo, Image.Resampling.BILINEAR)).sum(axis=1, dtype=float)
        return float(np.square(np.diff(soma)).sum())

    grosso = max(np.arange(-5, 5.1, 0.5), key=nota)
    return float(max(np.arange(grosso - 0.4, grosso + 0.41, 0.1), key=nota))


def _trechos_longos(tinta: np.ndarray, tamanho: int) -> np.ndarray:
    """Marca trechos horizontais com ao menos `tamanho` pixels quase todos escuros."""
    if tinta.shape[1] <= tamanho:
        return np.zeros_like(tinta)
    soma = np.cumsum(np.pad(tinta, ((0, 0), (1, 0))), axis=1, dtype=np.int32)
    janela = soma[:, tamanho:] - soma[:, :-tamanho] >= 0.92 * tamanho
    # Espalha cada janela encontrada por toda a sua extensão.
    inicio = np.zeros((tinta.shape[0], tinta.shape[1] + 1), dtype=np.int32)
    inicio[:, : janela.shape[1]] += janela
    inicio[:, tamanho : tamanho + janela.shape[1]] -= janela
    return np.cumsum(inicio, axis=1)[:, :-1] > 0


def _apagar_fios(imagem: Image.Image, dpi: int) -> Image.Image:
    """Remove as linhas de tabelas, que o Tesseract confunde com letras e números."""
    pixels = np.asarray(imagem).copy()
    tinta = pixels < 150
    fios = _trechos_longos(tinta, dpi) | _trechos_longos(tinta.T, dpi // 5).T
    # Um bloco escuro e largo é fundo de título, não fio: só apaga traços finos.
    grossos = _trechos_longos(fios.T, dpi // 15).T & _trechos_longos(fios, dpi // 15)
    fios &= ~grossos
    for eixo in (0, 1):
        fios = fios | np.roll(fios, 1, eixo) | np.roll(fios, -1, eixo)
    pixels[fios & ~grossos] = 255
    return Image.fromarray(pixels)


def _clarear_faixas(imagem: Image.Image, dpi: int) -> Image.Image:
    """Inverte áreas escuras, como títulos em letra branca sobre faixa colorida."""
    pixels = np.asarray(imagem)
    escuro = np.asarray(imagem.filter(ImageFilter.BoxBlur(dpi // 10))) < 115
    return Image.fromarray(np.where(escuro, 255 - pixels, pixels).astype(np.uint8))


def _preparar(imagem: Image.Image, dpi: int) -> Image.Image:
    limpa = imagem.filter(ImageFilter.MedianFilter(3)).filter(ImageFilter.GaussianBlur(1.2))
    limpa = ImageOps.autocontrast(limpa, cutoff=1)
    angulo = _angulo(limpa)
    if abs(angulo) >= 0.1:
        limpa = limpa.rotate(angulo, Image.Resampling.BICUBIC, fillcolor=255)
    limpa = _apagar_fios(_clarear_faixas(limpa, dpi), dpi)
    # Estica o contraste: a marca d'água e o fundo ficam brancos e o texto, preto.
    return limpa.point(lambda v: min(255, max(0, round((v - 60) * 255 / 140))))


def _tesseract(imagem: Image.Image, dpi: int) -> list[Palavra]:
    d = pytesseract.image_to_data(
        imagem,
        lang="por",
        config=f"--oem 1 --psm 6 --dpi {dpi}",
        output_type=pytesseract.Output.DICT,
    )
    return [
        Palavra(texto=t.strip(), x0=x, x1=x + w, topo=y, base=y + h, confianca=float(conf))
        for t, x, y, w, h, conf in zip(
            d["text"], d["left"], d["top"], d["width"], d["height"], d["conf"], strict=True
        )
        if t.strip() and float(conf) >= 0
    ]


def _confianca(palavras: list[Palavra]) -> float:
    letras = sum(len(p.texto) for p in palavras)
    return sum(p.confianca * len(p.texto) for p in palavras) / letras if letras else 0.0


def _ocr(imagem: Image.Image, dpi: int) -> tuple[list[Palavra], Image.Image]:
    pronta = _preparar(imagem, dpi)
    palavras = _tesseract(pronta, dpi)
    if _confianca(palavras) < 55:
        # Leitura ruim pode ser página deitada ou de cabeça para baixo.
        try:
            giro = pytesseract.image_to_osd(imagem, output_type=pytesseract.Output.DICT)["rotate"]
        except pytesseract.TesseractError:
            giro = 0
        if giro:
            girada = _preparar(imagem.rotate(-giro, expand=True), dpi)
            novas = _tesseract(girada, dpi)
            if _confianca(novas) > _confianca(palavras):
                return novas, girada
    return palavras, pronta


def _para_base64(imagem: Image.Image) -> str:
    copia = imagem.copy()
    copia.thumbnail((1568, 1568))
    saida = io.BytesIO()
    copia.save(saida, "JPEG", quality=80)
    return base64.b64encode(saida.getvalue()).decode("ascii")


def _cpu() -> float:
    """Tempo de processador deste processo e dos filhos encerrados, como o Tesseract."""
    usos = [resource.getrusage(q) for q in (resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN)]
    return sum(u.ru_utime + u.ru_stime for u in usos)


def _ler(caminho: str, config: Config) -> Leitura:
    inicio, inicio_cpu = time.perf_counter(), _cpu()
    paginas, imagens = [], []
    pdf = _abrir(Path(caminho))
    if len(pdf) == 0:
        raise ErroLeitura("O PDF não tem páginas.")
    if len(pdf) > config.max_paginas:
        raise ErroLeitura(f"O PDF passa do limite de {config.max_paginas} páginas.")
    try:
        nativo = pdfplumber.open(caminho)
        nativas = nativo.pages
    except Exception:
        nativas = []  # o pdfium abriu; seguimos só com OCR
    for i in range(len(pdf)):
        try:
            nativa = i < len(nativas) and not _digitalizada(nativas[i])
            palavras = _palavras_nativas(nativas[i]) if nativa else []
        except MemoryError:
            raise
        except Exception:
            palavras = []
        if _texto_utilizavel(palavras, config.min_caracteres_digital):
            pagina = Pagina(
                numero=i + 1,
                origem="digital",
                largura=float(nativas[i].width),
                altura=float(nativas[i].height),
                palavras=palavras,
            )
        else:
            try:
                imagem = _renderizar(pdf[i], config.dpi_ocr)
            except pdfium.PdfiumError:
                raise ErroLeitura("O PDF está corrompido ou incompleto.") from None
            try:
                palavras, imagem = _ocr(imagem, config.dpi_ocr)
            except pytesseract.TesseractNotFoundError:
                raise ErroLeitura("O Tesseract não está instalado.") from None
            except pytesseract.TesseractError:
                raise ErroLeitura("O Tesseract falhou; confira o idioma português.") from None
            pagina = Pagina(
                numero=i + 1,
                origem="ocr",
                largura=imagem.width,
                altura=imagem.height,
                palavras=palavras,
                confianca=_confianca(palavras),
            )
            if config.enviar_imagem:
                imagens.append(_para_base64(imagem))
        if sum(len(p.palavras) for p in [*paginas, pagina]) > MAX_PALAVRAS:
            raise ErroLeitura("O PDF tem texto demais para uma nota ou comprovante.")
        paginas.append(pagina)
    return Leitura(
        paginas=paginas,
        imagens=imagens,
        segundos=time.perf_counter() - inicio,
        segundos_cpu=_cpu() - inicio_cpu,
    )


def _imagem_pagina(caminho: str, numero: int, dpi: int) -> bytes:
    pdf = _abrir(Path(caminho))
    if not 1 <= numero <= len(pdf):
        raise ErroLeitura("A página não existe.")
    saida = io.BytesIO()
    maior = max(pdf[numero - 1].get_size())
    escala = min(dpi / 72, MAX_LADO_PX / maior)
    pdf[numero - 1].render(scale=escala).to_pil().convert("RGB").save(saida, "PNG")
    return saida.getvalue()


def ler_pdf(caminho: Path, config: Config) -> Leitura:
    verificar_arquivo(caminho, config)
    return executar_isolado(
        _ler, str(caminho), config, tempo_s=config.tempo_limite_s, memoria_mb=config.memoria_mb
    )


def renderizar_pagina(caminho: Path, numero: int, config: Config, dpi: int = 110) -> bytes:
    return executar_isolado(
        _imagem_pagina,
        str(caminho),
        numero,
        dpi,
        tempo_s=config.tempo_limite_s,
        memoria_mb=config.memoria_mb,
    )
