"""Transforma um PDF digital em uma "digitalização": imagem ruidosa, torta e de baixa resolução."""

import io
import random
from pathlib import Path

import numpy as np
import pypdfium2 as pdfium
from PIL import Image, ImageFilter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

# dpi, rotação máxima em graus, desvio padrão do ruído, desfoque, qualidade JPEG
NIVEIS = {
    "leve": (200, 0.7, 6, 0.3, 80),
    "medio": (150, 2.0, 12, 0.5, 65),
    "pesado": (110, 3.5, 20, 0.6, 50),
}


def digitalizar(origem: Path, destino: Path, nivel: str, rng: random.Random) -> None:
    dpi, rotacao, ruido, desfoque, qualidade = NIVEIS[nivel]
    ruidos = np.random.default_rng(rng.randrange(2**32))
    pdf = pdfium.PdfDocument(origem)
    canvas = Canvas(str(destino), invariant=1)
    canvas.setTitle("DOCUMENTO FICTÍCIO - SEM VALOR FISCAL")
    try:
        for pagina in pdf:
            imagem = pagina.render(scale=dpi / 72).to_pil().convert("L")
            angulo = rng.uniform(rotacao / 2, rotacao) * rng.choice([-1, 1])
            imagem = imagem.rotate(angulo, Image.Resampling.BICUBIC, expand=True, fillcolor=250)
            imagem = imagem.filter(ImageFilter.GaussianBlur(desfoque))
            pixels = np.asarray(imagem, dtype=np.float32) * 0.94 + 6
            pixels += ruidos.normal(0, ruido, pixels.shape)
            imagem = Image.fromarray(np.clip(pixels, 0, 255).astype(np.uint8))
            jpeg = io.BytesIO()
            imagem.save(jpeg, "JPEG", quality=qualidade)
            jpeg.seek(0)
            tamanho = (imagem.width * 72 / dpi, imagem.height * 72 / dpi)
            canvas.setPageSize(tamanho)
            canvas.drawImage(ImageReader(jpeg), 0, 0, *tamanho)
            canvas.showPage()
        canvas.save()
    finally:
        pdf.close()
