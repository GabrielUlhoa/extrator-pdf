"""Layout D, reservado para o teste final cego."""

from pathlib import Path

from reportlab.lib.colors import HexColor, black
from reportlab.lib.pagesizes import A5
from reportlab.lib.units import mm

from .base import nova_pagina
from .dados import DadosDocumento, moeda


def layout_d(d: DadosDocumento, caminho: Path) -> None:
    """Comprovante de pagamento em A5 retrato, com faixa lateral e itens em lista numerada."""
    g = d.gabarito
    c = nova_pagina(caminho, A5)
    largura, altura = A5
    verde = HexColor("#2e5e4e")
    cinza = HexColor("#666666")
    esq = 16 * mm
    dir_ = largura - 10 * mm

    # Faixa vertical à esquerda e título.
    c.setFillColor(verde)
    c.rect(0, 0, 7 * mm, altura, fill=1, stroke=0)
    c.setFont("Helvetica-Bold", 14)
    c.drawString(esq, altura - 18 * mm, "COMPROVANTE DE PAGAMENTO")
    c.setStrokeColor(verde)
    c.setLineWidth(1.5)
    c.line(esq, altura - 21 * mm, dir_, altura - 21 * mm)
    c.setLineWidth(0.5)
    c.setFillColor(black)

    def campo(x, y, rotulo, valor, negrito=True):
        c.setFont("Helvetica", 7)
        c.setFillColor(cinza)
        c.drawString(x, y, rotulo.upper())
        c.setFillColor(black)
        c.setFont("Helvetica-Bold" if negrito else "Helvetica", 9.5)
        c.drawString(x, y - 11, valor)

    y = altura - 31 * mm
    campo(esq, y, "Protocolo", g.numero)
    campo(esq + 45 * mm, y, "Emitido em", g.data_emissao.strftime("%d.%m.%Y"))
    campo(esq + 85 * mm, y, "Vencimento", f"{d.vencimento:%d.%m.%Y}", negrito=False)

    y -= 30
    campo(esq, y, "Pago a (favorecido)", g.emissor_nome)
    y -= 28
    campo(esq, y, "CNPJ do favorecido", g.emissor_cnpj)
    campo(esq + 60 * mm, y, "Telefone", d.telefone, negrito=False)
    y -= 28
    campo(esq, y, "Pago por", d.cliente_nome, negrito=False)
    y -= 28
    campo(esq, y, "CNPJ do pagador", d.cliente_cnpj, negrito=False)

    # Lista de itens: quantidade à esquerda, depois descrição, unitário e importe.
    y -= 26
    c.setFillColor(HexColor("#e4eee9"))
    c.rect(esq, y - 4, dir_ - esq, 15, fill=1, stroke=0)
    c.setFillColor(black)
    c.setFont("Helvetica-Bold", 7.5)
    x_qtd, x_desc, x_un, x_imp = esq + 3, esq + 17 * mm, dir_ - 24 * mm, dir_ - 2
    c.drawString(x_qtd, y, "QTDE")
    c.drawString(x_desc, y, "DISCRIMINAÇÃO")
    c.drawRightString(x_un, y, "PREÇO UN.")
    c.drawRightString(x_imp, y, "IMPORTE")
    for _i, item in enumerate(g.itens, 1):
        y -= 17
        c.setFont("Courier-Bold", 9)
        c.drawString(x_qtd, y, f"{item.quantidade}x")
        c.setFont("Helvetica", 8.5)
        c.drawString(x_desc, y, item.descricao)
        c.setFont("Courier", 8.5)
        c.drawRightString(x_un, y, moeda(item.valor_unitario))
        c.drawRightString(x_imp, y, moeda(item.valor_total))
        c.setStrokeColor(HexColor("#bbbbbb"))
        c.setDash(1, 2)
        c.line(esq, y - 5, dir_, y - 5)
        c.setDash()
    y -= 30
    c.setStrokeColor(verde)
    c.line(esq, y + 14, dir_, y + 14)
    c.setFont("Helvetica", 7)
    c.setFillColor(cinza)
    c.drawString(esq, y, "MEIO DE PAGAMENTO")
    c.setFillColor(black)
    c.setFont("Helvetica-Bold", 9.5)
    c.drawString(esq, y - 11, d.pagamento)
    c.setFont("Helvetica", 7)
    c.setFillColor(cinza)
    c.drawRightString(dir_, y, "TOTAL PAGO (R$)")
    c.setFillColor(black)
    c.setFont("Courier-Bold", 14)
    c.drawRightString(dir_, y - 14, moeda(g.valor_total))
    c.save()
