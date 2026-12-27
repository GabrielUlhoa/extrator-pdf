"""Recursos comuns aos layouts: fontes, marca d'água e aviso de documento fictício."""

from pathlib import Path

from reportlab.lib.colors import Color
from reportlab.pdfgen.canvas import Canvas

AVISO = "DOCUMENTO FICTÍCIO - SEM VALOR FISCAL"


def nova_pagina(caminho: Path, tamanho: tuple[float, float]) -> Canvas:
    """Cria o canvas já com a marca "FICTÍCIO" ao fundo e o aviso no rodapé."""
    c = Canvas(str(caminho), pagesize=tamanho, invariant=1)
    c.setTitle(AVISO)
    c.setAuthor("extrator-pdf")
    largura, altura = tamanho
    c.saveState()
    c.setFillColor(Color(0.93, 0.80, 0.80))
    c.translate(largura / 2, altura / 2)
    c.rotate(50)
    c.setFont("Helvetica-Bold", min(largura, altura) / 6)
    c.drawCentredString(0, 0, "FICTÍCIO")
    c.restoreState()
    c.saveState()
    c.setFillColor(Color(0.65, 0.1, 0.1))
    c.setFont("Helvetica-Bold", 7.5)
    c.drawCentredString(largura / 2, 14, AVISO)
    c.restoreState()
    return c
