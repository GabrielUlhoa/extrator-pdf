"""Layouts A, B e C, usados no desenvolvimento das regras.

O layout D fica em `layout_reservado.py` e só entra no teste final.
"""

from pathlib import Path

from reportlab.lib.colors import HexColor, black, white
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm

from .base import nova_pagina
from .dados import DadosDocumento, moeda


def layout_a(d: DadosDocumento, caminho: Path) -> None:
    """Nota de produto em A4, com quadros e tabela de grade."""
    g = d.gabarito
    c = nova_pagina(caminho, A4)
    largura, altura = A4
    m = 15 * mm
    y = altura - 20 * mm
    c.setFont("Helvetica-Bold", 15)
    c.drawString(m, y, "NOTA FISCAL DE VENDA")
    c.setFont("Helvetica-Bold", 12)
    c.drawRightString(largura - m, y, f"Nº {g.numero}")
    c.setFont("Helvetica", 9)
    c.drawRightString(largura - m, y - 14, f"Data de emissão: {g.data_emissao:%d/%m/%Y}")
    c.drawRightString(largura - m, y - 26, f"Vencimento: {d.vencimento:%d/%m/%Y}")

    def quadro(topo, titulo, linhas):
        c.rect(m, topo - 58, largura - 2 * m, 58)
        c.setFont("Helvetica-Bold", 8)
        c.drawString(m + 5, topo - 11, titulo)
        c.setFont("Helvetica", 9.5)
        for i, linha in enumerate(linhas):
            c.drawString(m + 5, topo - 25 - 13 * i, linha)

    y -= 40
    quadro(
        y,
        "EMITENTE",
        [
            f"Razão social: {g.emissor_nome}",
            f"CNPJ: {g.emissor_cnpj}",
            f"{d.endereco}   Tel.: {d.telefone}",
        ],
    )
    y -= 68
    quadro(y, "DESTINATÁRIO", [f"Razão social: {d.cliente_nome}", f"CNPJ: {d.cliente_cnpj}"])
    y -= 84

    colunas = [m, m + 95 * mm, m + 115 * mm, m + 147 * mm, largura - m]
    c.setFillColor(HexColor("#dfe6ee"))
    c.rect(m, y, largura - 2 * m, 16, fill=1)
    c.setFillColor(black)
    c.setFont("Helvetica-Bold", 9)
    c.drawString(colunas[0] + 4, y + 5, "Descrição")
    for x, titulo in zip(colunas[2:], ["Qtd.", "Vl. unitário", "Vl. total"], strict=True):
        c.drawRightString(x - 4, y + 5, titulo)
    c.setFont("Helvetica", 9.5)
    for item in g.itens:
        y -= 17
        c.rect(m, y, largura - 2 * m, 17)
        for x in colunas[1:-1]:
            c.line(x, y, x, y + 17)
        c.drawString(colunas[0] + 4, y + 5, item.descricao)
        c.drawRightString(colunas[2] - 4, y + 5, f"{item.quantidade}")
        c.drawRightString(colunas[3] - 4, y + 5, moeda(item.valor_unitario))
        c.drawRightString(colunas[4] - 4, y + 5, moeda(item.valor_total))
    y -= 24
    c.drawRightString(largura - m - 4, y, f"Tributos aproximados: R$ {moeda(g.valor_total / 10)}")
    y -= 18
    c.setFont("Helvetica-Bold", 12)
    c.drawRightString(largura - m - 4, y, f"VALOR TOTAL DA NOTA: R$ {moeda(g.valor_total)}")
    c.setFont("Helvetica", 9.5)
    c.drawString(m, y, f"Forma de pagamento: {d.pagamento}")
    c.save()


def layout_b(d: DadosDocumento, caminho: Path) -> None:
    """Recibo de balcão estreito, em fonte monoespaçada e item em duas linhas."""
    g = d.gabarito
    largura = 80 * mm
    altura = (96 + 9 * len(g.itens)) * mm
    c = nova_pagina(caminho, (largura, altura))
    m = 5 * mm
    y = altura - 10 * mm

    def linha(texto, fonte="Courier", tamanho=8.0, centro=False, direita=None):
        nonlocal y
        c.setFont(fonte, tamanho)
        if centro:
            c.drawCentredString(largura / 2, y, texto)
        else:
            c.drawString(m, y, texto)
        if direita:
            c.drawRightString(largura - m, y, direita)
        y -= tamanho + 4

    linha(g.emissor_nome, "Courier-Bold", 9, centro=True)
    linha(f"CNPJ {g.emissor_cnpj}", centro=True)
    linha(d.endereco, tamanho=6.5, centro=True)
    linha("-" * 40)
    linha("RECIBO DE VENDA", "Courier-Bold", 10, centro=True)
    linha(f"Recibo no. {g.numero}")
    linha(
        f"Emitido em {g.data_emissao:%d/%m/%y} "
        f"{d.rng.randint(8, 21):02d}:{d.rng.randint(0, 59):02d}"
    )
    linha("-" * 40)
    linha("ITEM", direita="VALOR")
    for item in g.itens:
        linha(item.descricao)
        linha(
            f"  {item.quantidade} x {moeda(item.valor_unitario)}", direita=moeda(item.valor_total)
        )
    linha("-" * 40)
    linha("TOTAL R$", "Courier-Bold", 10, direita=moeda(g.valor_total))
    linha(f"Pago com: {d.pagamento}")
    linha(f"Cliente: {d.cliente_nome}", tamanho=7)
    linha(f"CNPJ do cliente: {d.cliente_cnpj}", tamanho=7)
    linha("Obrigado e volte sempre!", centro=True)
    c.save()


def layout_c(d: DadosDocumento, caminho: Path) -> None:
    """Nota de serviço com duas colunas e rótulos acima dos valores."""
    g = d.gabarito
    c = nova_pagina(caminho, A4)
    largura, altura = A4
    m = 18 * mm
    meio = largura / 2 + 4 * mm
    azul = HexColor("#1f3a5f")
    c.setFillColor(azul)
    c.rect(0, altura - 30 * mm, largura, 30 * mm, fill=1, stroke=0)
    c.setFillColor(white)
    c.setFont("Times-Bold", 18)
    c.drawString(m, altura - 19 * mm, "Nota de Serviços Prestados")
    c.setFillColor(black)

    def par(x, y, rotulo, valor):
        c.setFillColor(HexColor("#555555"))
        c.setFont("Times-Roman", 9)
        c.drawString(x, y, rotulo)
        c.setFillColor(black)
        c.setFont("Times-Bold", 11)
        c.drawString(x, y - 14, valor)

    meses = [
        "janeiro",
        "fevereiro",
        "março",
        "abril",
        "maio",
        "junho",
        "julho",
        "agosto",
        "setembro",
        "outubro",
        "novembro",
        "dezembro",
    ]
    e = g.data_emissao
    y = altura - 42 * mm
    par(m, y, "Número da nota", g.numero)
    par(meio, y, "Emissão", f"{e.day} de {meses[e.month - 1]} de {e.year}")
    y -= 42
    par(m, y, "Prestador", g.emissor_nome)
    par(meio, y, "Tomador", d.cliente_nome)
    y -= 34
    par(m, y, "CNPJ do prestador", g.emissor_cnpj)
    par(meio, y, "CNPJ do tomador", d.cliente_cnpj)
    y -= 46
    c.setFont("Times-Bold", 11)
    c.drawString(m, y, "Serviço")
    c.drawRightString(largura - m - 150, y, "Quantidade")
    c.drawRightString(largura - m - 70, y, "Preço")
    c.drawRightString(largura - m, y, "Subtotal")
    c.line(m, y - 5, largura - m, y - 5)
    c.setFont("Times-Roman", 11)
    for item in g.itens:
        y -= 20
        c.drawString(m, y, item.descricao)
        c.drawRightString(largura - m - 150, y, f"{item.quantidade}")
        c.drawRightString(largura - m - 70, y, f"R$ {moeda(item.valor_unitario)}")
        c.drawRightString(largura - m, y, f"R$ {moeda(item.valor_total)}")
    y -= 10
    c.line(m, y, largura - m, y)
    y -= 28
    par(m, y, "Condição de pagamento", d.pagamento)
    par(meio, y, "Total dos serviços", f"R$ {moeda(g.valor_total)}")
    y -= 40
    c.setFont("Times-Roman", 9)
    c.drawString(m, y, f"Vencimento em {d.vencimento:%d/%m/%Y}. Contato: {d.telefone}.")
    c.save()
