"""Extração por regras: rótulos comuns em documentos brasileiros e posição na página.

As regras não sabem qual é o layout. Cada campo procura rótulos conhecidos, olha à direita
e depois abaixo do rótulo e devolve nulo quando não encontra um valor no formato esperado.
"""

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from decimal import Decimal

from .modelos import Documento, FormaPagamento, Item, Palavra, TipoDocumento
from .normalizacao import RE_CNPJ, RE_DATA, RE_VALOR, ler_cnpj, ler_data, ler_valor, sem_acento
from .texto import Linha, Segmento

TIPOS = [
    (TipoDocumento.COMPROVANTE, r"comprovante"),
    (TipoDocumento.NOTA_SERVICO, r"nota (?:fiscal )?(?:eletronica )?de servicos?|nfs-?e"),
    (TipoDocumento.RECIBO, r"recibo|cupom"),
    (TipoDocumento.NOTA_FISCAL, r"nota fiscal|danfe|nf-?e\b"),
]
PAGAMENTOS = [
    (FormaPagamento.PIX, r"\bpix\b"),
    (FormaPagamento.BOLETO, r"\bboleto\b"),
    (FormaPagamento.CREDITO, r"\bcredito\b"),
    (FormaPagamento.DEBITO, r"\bdebito\b"),
    (FormaPagamento.DINHEIRO, r"\bdinheiro\b|\bespecie\b"),
    (FormaPagamento.TRANSFERENCIA, r"\btransferencia\b|\bted\b"),
]
ROTULO_PAGAMENTO = (
    r"(?:forma|meio|condicao|modalidade|tipo) d[eo] (?:pagamento|pagto)"
    r"|pag[oa] (?:com|em|via|por)|pagamento (?:via|por|em)"
)
NUMERO = r"n[º°o]\.?|no\.|num(?:ero)?\.?"
ROTULOS_NUMERO = [
    rf"(?:numero|{NUMERO}) d[aoe] (?:nota|recibo|documento|comprovante|cupom)",
    r"(?:nota|recibo|documento|comprovante|cupom|autenticacao|controle)(?: fiscal)?"
    rf"\s*(?:{NUMERO})",
    rf"(?:^|\s)(?:{NUMERO})(?=[\s:]*\d)",
    r"(?:documento|recibo|nota|comprovante)\s*:",
]
ROTULOS_EMISSAO = [
    r"emissao",
    r"emitid[oa](?: em)?",
    r"data do (?:documento|pagamento)",
    r"(?:realizad|efetuad|pag)o em",
    r"^data\b",
]
ROTULOS_TOTAL = [
    r"valor total d[ao]\b[^:]*",
    r"total (?:geral|a pagar|pago|d[aoe]s? \w+)",
    r"valor (?:total|pago|recebido|final)",
    r"^total\b",
]
FORA_TOTAL = r"subtotal|sub-total|tribut|impost|descont|itens?:"
EMISSOR = (
    r"\b(?:emitente|prestador|emissor|fornecedor|beneficiario|recebedor|favorecido|"
    r"vendedor|cedente)\b"
)
CLIENTE = (
    r"\b(?:destinatario|tomador|cliente|pagador|comprador|consumidor|sacado|"
    r"contratante)\b"
)
ROTULO_NOME = r"razao social|nome(?: empresarial| fantasia)?|empresa"
EMPRESA = r"\b(?:ltda|me|epp|mei|eireli|s\.?/?a\.?|cia)\b\.?$"
CABECALHO_ITENS = r"\b(?:descricao|descritivo|produtos?|servicos?|itens|item|discriminacao)\b"
COLUNAS_VALOR = r"\b(?:valor|vl|vlr|preco|total|subtotal|qtde?|quant|quantidade|unit\w*)\b"
RE_QTD = r"\d{1,5}(?:[.,]\d{1,3})?"


@dataclass
class Extracao:
    documento: Documento
    # Menor confiança de OCR entre as palavras que formaram cada campo.
    confianca: dict[str, float] = field(default_factory=dict)


@dataclass
class Achado:
    valor: object
    palavras: list[Palavra]


def _busca(texto: str) -> str:
    return sem_acento(texto).lower()


def _palavras_do_trecho(palavras: list[Palavra], inicio: int, fim: int) -> list[Palavra]:
    """Palavras cobertas por um intervalo do texto unido por espaços."""
    posicao, saida = 0, []
    for p in palavras:
        if posicao < fim and posicao + len(p.texto) > inicio:
            saida.append(p)
        posicao += len(p.texto) + 1
    return saida


def _vizinhos(linhas: list[Linha], i: int, s: int, fim_rotulo: int) -> Iterator[list[Palavra]]:
    """Candidatos a valor: resto do segmento, segmentos à direita e linhas logo abaixo."""
    segmento = linhas[i].segmentos[s]
    resto = [
        p
        for p in segmento.palavras
        if p not in _palavras_do_trecho(segmento.palavras, 0, fim_rotulo)
    ]
    if resto:
        yield resto
    if s + 1 < len(linhas[i].segmentos):
        yield linhas[i].segmentos[s + 1].palavras
    for abaixo in linhas[i + 1 : i + 3]:
        if abaixo.pagina != linhas[i].pagina:
            break
        margem = 1.5 * linhas[i].altura
        for outro in abaixo.segmentos:
            if outro.x0 < segmento.x1 + margem and outro.x1 > segmento.x0 - margem:
                yield outro.palavras


def _por_rotulo(
    linhas: list[Linha],
    rotulos: list[str],
    interpretar: Callable[[str], tuple[object, int, int] | None],
    fora: str | None = None,
) -> Achado | None:
    """Percorre os rótulos do mais específico ao mais genérico."""
    for rotulo in rotulos:
        for i, linha in enumerate(linhas):
            for s, segmento in enumerate(linha.segmentos):
                texto = _busca(segmento.texto)
                m = re.search(rotulo, texto)
                if not m or (fora and re.search(fora, texto)):
                    continue
                for palavras in _vizinhos(linhas, i, s, m.end()):
                    achado = interpretar(" ".join(p.texto for p in palavras))
                    if achado:
                        valor, a, b = achado
                        return Achado(valor, _palavras_do_trecho(palavras, a, b))
    return None


def _interpretar_data(texto: str):
    m = RE_DATA.search(texto)
    valor = ler_data(m[0]) if m else None
    return (valor, *m.span()) if valor else None


def _interpretar_valor(texto: str):
    achados = [m for m in RE_VALOR.finditer(texto) if ler_valor(m[0]) is not None]
    return (ler_valor(achados[-1][0]), *achados[-1].span()) if achados else None


def _interpretar_numero(texto: str):
    m = re.match(r"[\s:#.\-ºª°]*([A-Z]{0,4}[-/]?\d[\d.\-/]{0,24}\d|\d)(?![\d/,])", texto)
    if not m or RE_DATA.fullmatch(m[1]) or RE_CNPJ.fullmatch(m[1]):
        return None
    return m[1], m.start(1), m.end(1)


def _interpretar_pagamento(texto: str):
    normal = _busca(texto)
    for forma, padrao in PAGAMENTOS:
        if m := re.search(padrao, normal):
            return forma, m.start(), m.end()
    return None


def _tipo(linhas: list[Linha]) -> Achado | None:
    """O título costuma ser o maior texto entre os que citam um tipo de documento."""
    candidatos = []
    for linha in linhas:
        for segmento in linha.segmentos:
            for tipo, padrao in TIPOS:
                m = re.search(padrao, _busca(segmento.texto))
                if m:
                    palavras = _palavras_do_trecho(segmento.palavras, *m.span())
                    altura = max(p.base - p.topo for p in palavras)
                    candidatos.append((altura, tipo, palavras))
                    break
    if not candidatos:
        return None
    maior = max(c[0] for c in candidatos)
    _, tipo, palavras = next(c for c in candidatos if c[0] >= 0.9 * maior)
    return Achado(tipo, palavras)


def _papeis(linhas: list[Linha]) -> Iterator[tuple[str | None, int, Segmento]]:
    """Diz se cada segmento pertence ao emissor ou ao cliente.

    Vale o rótulo no próprio segmento; senão, o último rótulo acima na mesma coluna.
    """
    ativos: list[tuple[float, float, str]] = []
    for i, linha in enumerate(linhas):
        novos = []
        for segmento in linha.segmentos:
            texto = _busca(segmento.texto)
            papel = (
                "cliente"
                if re.search(CLIENTE, texto)
                else "emissor"
                if re.search(EMISSOR, texto)
                else None
            )
            if papel:
                novos.append((segmento.x0, segmento.x1, papel))
            else:
                margem = 2 * linha.altura
                for x0, x1, anterior in reversed(ativos):
                    if segmento.x0 < x1 + margem and segmento.x1 > x0 - margem:
                        papel = anterior
                        break
            yield papel, i, segmento
        ativos += novos


def _cnpj(linhas: list[Linha]) -> Achado | None:
    opcoes: dict[str | None, list[Achado]] = {"emissor": [], "cliente": [], None: []}
    for papel, _, segmento in _papeis(linhas):
        for m in RE_CNPJ.finditer(segmento.texto):
            if valor := ler_cnpj(m[0]):
                palavras = _palavras_do_trecho(segmento.palavras, *m.span())
                opcoes[papel].append(Achado(valor, palavras))
    # Sem rótulo de emissor, só vale um CNPJ que não esteja marcado como do cliente.
    return next(iter(opcoes["emissor"] or opcoes[None]), None)


def _limpar_nome(segmento: Segmento) -> Achado | None:
    """Remove rótulos do começo; recusa o que não parece nome."""
    texto = segmento.texto
    rotulo = rf"^\s*(?:(?:{EMISSOR}|{ROTULO_NOME})(?: d[oe] \w+)?\s*[:\-/]?\s*)+"
    m = re.match(rotulo, _busca(texto)) if len(_busca(texto)) == len(texto) else None
    inicio = m.end() if m else 0
    texto = re.split(r"\s+[-–|]?\s*CNPJ", texto[inicio:])[0].strip(" :-|")
    letras = sum(c.isalpha() for c in texto)
    if letras < 4 or letras < 0.6 * len(texto.replace(" ", "")) or RE_CNPJ.search(texto):
        return None
    return Achado(texto, _palavras_do_trecho(segmento.palavras, inicio, inicio + len(texto)))


def _nome(linhas: list[Linha]) -> Achado | None:
    fracos = []
    for papel, i, segmento in _papeis(linhas):
        if papel == "cliente":
            continue
        achado = _limpar_nome(segmento)
        if not achado or not re.search(EMPRESA, _busca(achado.valor)):
            continue
        if papel == "emissor":
            return achado
        fracos.append((i, achado))
    # Sem rótulo, o emissor é a primeira empresa citada, desde que venha no topo.
    return fracos[0][1] if fracos and fracos[0][0] <= 5 else None


def _numeros_finais(linha: Linha) -> tuple[list[tuple[Decimal, list[Palavra]]], str, int]:
    """Valores em reais da linha, e o texto antes do primeiro deles."""
    texto = linha.texto
    achados = [m for m in RE_VALOR.finditer(texto)]
    valores = [(ler_valor(m[0]), _palavras_do_trecho(linha.palavras, *m.span())) for m in achados]
    inicio = achados[0].start() if achados else len(texto)
    return [v for v in valores if v[0] is not None], texto[:inicio], inicio


def _limpar_descricao(texto: str) -> str:
    texto = re.sub(r"(?i)\s*(?:r\s?[$s]|[|\[\]])\s*$", "", texto.strip())
    return re.sub(r"^[|\[\]\s]*|[|\[\]\s]*$", "", texto)


def _quantidade_ocr(texto: str, unitario: Decimal, total: Decimal):
    """Desfaz trocas como "io" por "10", mas só se quantidade x unitário der o total."""
    m = re.fullmatch(r"(.*[A-Za-z].*?)\s+([0-9IiLlOotT|]{1,3})", texto)
    if m:
        lido = m[2].lower().translate(str.maketrans("ilt|o", "11110"))
        if lido.isdigit() and Decimal(lido) * unitario == total:
            return _limpar_descricao(m[1]), Decimal(lido)
    return _limpar_descricao(texto), None


def _itens(linhas: list[Linha]) -> tuple[list[Item], list[Palavra]]:
    inicio = next(
        (
            i
            for i, linha in enumerate(linhas)
            if re.search(CABECALHO_ITENS, linha.busca)
            and re.search(COLUNAS_VALOR, linha.busca)
            and not RE_VALOR.search(linha.texto)
            and len(linha.segmentos) > 1
        ),
        None,
    )
    if inicio is None:
        return [], []
    itens, usadas, pendente = [], [], None
    for linha in linhas[inicio + 1 :]:
        if re.search(r"^\W*(?:valor |sub-?)?total\b|tribut|" + ROTULO_PAGAMENTO, linha.busca):
            break
        valores, antes, corte = _numeros_finais(linha)
        bruto = re.sub(r"(?i)\s*r\s?[$s]\s*$", "", antes)
        antes = _limpar_descricao(antes)
        if len(valores) < 2:
            if not valores and re.search(r"[A-Za-z]{3}", linha.texto):
                pendente = (linha.texto, linha.palavras)
            continue
        # "3 x 10,00 30,00": quantidade sozinha, com a descrição na linha de cima.
        so_quantidade = re.fullmatch(rf"({RE_QTD})\s*(?:un|und|pc|pcs|h)?\s*[xX×*]", antes)
        com_descricao = re.fullmatch(
            rf"(.*[A-Za-z].*?)[\s|\[\]]+({RE_QTD})\s*(?:un|und|pc|pcs|h)?\s*[xX×*]?", antes
        )
        quantidade = descricao = None
        if so_quantidade:
            quantidade = ler_valor(so_quantidade[1])
            if pendente:
                descricao = _limpar_descricao(pendente[0])
                usadas += pendente[1]
        elif com_descricao:
            descricao, quantidade = com_descricao[1], ler_valor(com_descricao[2])
        elif antes:
            descricao, quantidade = _quantidade_ocr(bruto, valores[-2][0], valores[-1][0])
        itens.append(
            Item(
                descricao=descricao or None,
                quantidade=quantidade,
                valor_unitario=valores[-2][0],
                valor_total=valores[-1][0],
            )
        )
        usadas += _palavras_do_trecho(linha.palavras, 0, corte) + valores[-2][1] + valores[-1][1]
        pendente = None
    return itens, usadas


def extrair(linhas: list[Linha]) -> Extracao:
    itens, palavras_itens = _itens(linhas)
    achados = {
        "tipo": _tipo(linhas),
        "numero": _por_rotulo(linhas, ROTULOS_NUMERO, _interpretar_numero, fora=r"cnpj|cpf|tel"),
        "data_emissao": _por_rotulo(linhas, ROTULOS_EMISSAO, _interpretar_data, fora=r"vencimento"),
        "emissor_nome": _nome(linhas),
        "emissor_cnpj": _cnpj(linhas),
        "valor_total": _por_rotulo(linhas, ROTULOS_TOTAL, _interpretar_valor, fora=FORA_TOTAL),
        "forma_pagamento": _por_rotulo(linhas, [ROTULO_PAGAMENTO], _interpretar_pagamento),
        "itens": Achado(itens, palavras_itens) if itens else None,
    }
    documento = Documento(**{campo: a.valor for campo, a in achados.items() if a})
    confianca = {
        campo: min(p.confianca for p in a.palavras)
        for campo, a in achados.items()
        if a and a.palavras
    }
    return Extracao(documento, confianca)
