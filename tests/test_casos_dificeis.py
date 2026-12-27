"""Documentos fora do padrão do gerador. Nenhum deles pode ser aprovado com dado errado.

Quase todos vieram da revisão independente do projeto, que os reproduziu como falhas.
"""

import pytest

from extrator_pdf.leitura import ler_pdf
from extrator_pdf.llm import ClienteSimulado
from extrator_pdf.modelos import Item, ItemLLM, Modo, RespostaLLM
from extrator_pdf.pipeline import analisar, processar_lote
from test_extracao import leitura_de

TOPO = [
    "NOTA FISCAL DE VENDA|Nº 000123",
    "Data de emissão: 10/10/2026",
    "Emitente: Papelaria Exemplo Ltda",
    "CNPJ: 99.971.014/9233-15",
]
TABELA = ["Descrição|Qtd.|Unitário|Total", "Caderno|2|10,00|20,00", "Caneta|4|20,00|80,00"]
FIM = ["Total: 100,00", "Forma de pagamento: PIX"]


def analisar_linhas(config, *linhas):
    return analisar("x", leitura_de(*linhas), Modo.REGRAS, config)


def test_documento_de_referencia_e_aprovado(config):
    r = analisar_linhas(config, *TOPO, *TABELA, *FIM)
    assert (r.situacao, r.motivos) == ("aprovado", [])
    assert r.documento.valor_total == 100


@pytest.mark.parametrize(
    ("rodape", "total"),
    [
        (["Total dos produtos: 100,00", "Desconto: 10,00", "Total a pagar: 90,00"], 90),
        (["Valor total dos produtos: 100,00", "Frete: 15,00", "Total geral: 115,00"], 115),
        (["Desconto: 10,00", "Total: 90,00"], 90),
        (["Total dos produtos: 100,00", "Total a pagar: 90,00"], 90),
    ],
)
def test_frete_e_desconto_vao_para_revisao_com_o_total_certo(config, rodape, total):
    r = analisar_linhas(config, *TOPO, *TABELA, *rodape, "Forma de pagamento: PIX")
    assert r.situacao == "revisao"
    assert r.documento.valor_total == total


def test_ajuste_zerado_nao_atrapalha(config):
    r = analisar_linhas(config, *TOPO, *TABELA, "Desconto: 0,00", *FIM)
    assert r.situacao == "aprovado"


def test_cabecalho_total_nao_e_o_total_do_documento(config):
    um_item = [*TABELA[:2], "Desconto: 5,00", "Total: 15,00", FIM[1]]
    r = analisar_linhas(config, *TOPO, *um_item)
    assert (r.situacao, r.documento.valor_total) == ("revisao", 15)


def test_duas_notas_no_mesmo_arquivo_vao_para_revisao(config):
    outra = ["NOTA FISCAL DE VENDA|Nº 000999", *TOPO[1:]]
    item = [TABELA[0], "Mesa|1|5.000,00|5.000,00", "Total: 5.000,00", FIM[1]]
    r = analisar_linhas(config, *TOPO, *TABELA, *FIM, *outra, *item)
    assert {("ambiguo", c) for c in ("numero", "valor_total", "itens")} <= {
        (m.codigo, m.campo) for m in r.motivos
    }


def test_tabela_que_continua_depois_do_subtotal_vai_para_revisao(config):
    linhas = [*TOPO, *TABELA[:2], "Subtotal: 20,00", TABELA[0], TABELA[2], *FIM]
    assert analisar_linhas(config, *linhas).situacao == "revisao"


@pytest.mark.parametrize(
    ("trocas", "campo"),
    [
        ({1: "Data de emissão:|Vencimento: 20/10/2026"}, "data_emissao"),
        ({1: "Data de validade: 20/10/2026"}, "data_emissao"),
        ({0: "NOTA FISCAL DE VENDA|Pedido nº 777"}, "numero"),
        ({0: "NOTA FISCAL DE VENDA|Rua das Flores, nº 45"}, "numero"),
        ({2: "Transportadora: Leva Tudo Ltda"}, "emissor_cnpj"),
        ({2: "Transportadora: Leva Tudo Ltda"}, "emissor_nome"),
        ({8: "Forma de pagamento: ( ) PIX (X) Boleto ( ) Dinheiro"}, "forma_pagamento"),
    ],
)
def test_valor_de_outro_campo_nao_e_aproveitado(config, trocas, campo):
    linhas = [trocas.get(i, linha) for i, linha in enumerate([*TOPO, *TABELA, *FIM])]
    r = analisar_linhas(config, *linhas)
    assert r.situacao == "revisao"
    assert not getattr(r.documento, campo)


@pytest.mark.parametrize(
    "itens",
    [
        ["Caderno|2|10,00|20,00", "capa dura azul", "Caneta|4|20,00|80,00"],
        ["Caderno universitário", "200 folhas|2|10,00|20,00", "Caneta|4|20,00|80,00"],
        ["001 Caderno|2|10,00|20,00", "002 Caneta|4|20,00|80,00"],
        ["Caderno|2|10,00|20,00", "Caneta|4|20,00|80,00", "Brinde sem valor"],
    ],
)
def test_descricao_incerta_vai_para_revisao(config, itens):
    r = analisar_linhas(config, *TOPO, TABELA[0], *itens, *FIM)
    assert r.situacao == "revisao"
    assert "itens" in {m.campo for m in r.motivos}


def test_texto_fora_dos_limites_nao_derruba_o_lote(config, amostra, tmp_path):
    from reportlab.pdfgen.canvas import Canvas

    longo = analisar_linhas(
        config, *TOPO[:2], "Emitente: " + "Exemplo " * 40 + "Ltda", *TABELA, *FIM
    )
    assert longo.situacao == "revisao"
    assert "fora_dos_limites" in {m.codigo for m in longo.motivos}

    pdf = tmp_path / "muitos.pdf"
    c = Canvas(str(pdf), pagesize=(600, 12_000))
    c.drawString(20, 11_900, "Descrição")
    c.drawString(400, 11_900, "Total")
    for n in range(600):
        c.drawString(20, 11_880 - 15 * n, "Caneta 1 1,00 1,00")
    c.save()
    bom = amostra("a_01_digital")[0]
    assert [r.situacao for r in processar_lote([pdf, bom], Modo.REGRAS, config)] == [
        "revisao",
        "aprovado",
    ]


def test_falha_inesperada_fica_restrita_ao_documento(config, amostra, monkeypatch):
    def falhar(*_):
        raise RuntimeError("detalhe interno")

    monkeypatch.setattr("extrator_pdf.pipeline.extrair", falhar)
    (r,) = processar_lote([amostra("a_01_digital")[0]], Modo.REGRAS, config)
    assert r.situacao == "erro"
    assert "detalhe interno" not in r.model_dump_json()


def test_pdf_com_imagem_de_pagina_inteira_nao_confia_no_texto_embutido(config, tmp_path):
    from PIL import Image
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen.canvas import Canvas

    pdf = tmp_path / "camada.pdf"
    c = Canvas(str(pdf), pagesize=(300, 300))
    c.drawImage(ImageReader(Image.new("L", (600, 600), 255)), 0, 0, 300, 300)
    c.drawString(10, 200, "Texto de um OCR antigo, longo o bastante para parecer digital.")
    c.save()
    assert ler_pdf(pdf, config).origem == "ocr"


def resposta(**mudancas) -> RespostaLLM:
    item = ItemLLM(descricao="Caderno", quantidade="2", valor_unitario="10,00", valor_total="20,00")
    base = RespostaLLM(
        tipo="nota_fiscal",
        numero="000123",
        data_emissao="10/10/2026",
        emissor_nome="Papelaria Exemplo Ltda",
        emissor_cnpj="99.971.014/9233-15",
        itens=[item],
        valor_total="20,00",
        forma_pagamento="pix",
    )
    return base.model_copy(update=mudancas)


@pytest.mark.parametrize(
    ("trocas", "campo"),
    [
        ({}, None),
        ({5: "Caderno||10,00|20,00"}, "itens"),
        ({7: "Forma de pagamento: a combinar", 8: "x", 9: "x", 10: "Chave Pix para doações"},
         "forma_pagamento"),
        ({2: "Cliente: Papelaria Exemplo Ltda"}, "emissor_cnpj"),
        ({0: "Documento|Nº 000123"}, "tipo"),
    ],
)  # fmt: skip
def test_llm_so_e_aceito_com_o_valor_no_lugar_certo(config, trocas, campo):
    linhas = [*TOPO, *TABELA[:2], "Total: 20,00", FIM[1], "", "", ""]
    linhas = [trocas.get(i, linha) for i, linha in enumerate(linhas)]
    cliente = ClienteSimulado({"x": resposta()})
    r = analisar("x", leitura_de(*linhas), Modo.LLM, config, cliente)
    if campo is None:
        assert r.motivos == []
    else:
        assert campo in {m.campo for m in r.motivos}


def test_numeros_gigantes_sao_recusados():
    with pytest.raises(ValueError):
        Item(valor_total="1e30000000")
