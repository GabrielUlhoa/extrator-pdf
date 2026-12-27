import pytest

from extrator_pdf.avaliacao import comparavel
from extrator_pdf.leitura import ler_pdf
from extrator_pdf.modelos import Leitura, Modo, Pagina, Palavra
from extrator_pdf.pipeline import analisar, processar, processar_lote
from extrator_pdf.regras import extrair
from extrator_pdf.texto import montar_linhas


def leitura_de(*linhas: str, origem="digital") -> Leitura:
    """Cria uma leitura a partir de texto; '|' separa colunas distantes."""
    palavras = []
    for n, linha in enumerate(linhas):
        for c, coluna in enumerate(linha.split("|")):
            x = c * 250.0
            for palavra in coluna.split():
                largura = 6.0 * len(palavra)
                palavras.append(
                    Palavra(texto=palavra, x0=x, x1=x + largura, topo=n * 20, base=n * 20 + 10)
                )
                x += largura + 4
    return Leitura(paginas=[Pagina(numero=1, origem=origem, largura=600, altura=800,
                                   palavras=palavras)])  # fmt: skip


@pytest.mark.parametrize("nome", ["a_01_digital", "b_01_digital", "c_01_digital"])
def test_pdf_digital_sai_completo_so_com_regras(nome, amostra, config):
    pdf, gabarito = amostra(nome)
    r = processar(pdf, Modo.REGRAS, config)
    assert r.origem == "digital"
    assert comparavel(r.documento) == comparavel(gabarito)
    assert (r.situacao, r.motivos) == ("aprovado", [])


@pytest.mark.ocr
@pytest.mark.parametrize("nome", ["a_04_medio", "b_02_leve", "c_04_medio"])
def test_pdf_digitalizado_passa_pelo_ocr(nome, amostra, config):
    pdf, gabarito = amostra(nome)
    r = processar(pdf, Modo.REGRAS, config)
    assert r.origem == "ocr"
    obtido, certo = comparavel(r.documento), comparavel(gabarito)
    for campo in ("tipo", "numero", "data_emissao", "emissor_cnpj", "valor_total"):
        assert obtido[campo] == certo[campo], campo


@pytest.mark.ocr
def test_pagina_de_cabeca_para_baixo(amostra, config, tmp_path):
    import pypdfium2 as pdfium

    pdf, gabarito = amostra("a_04_medio")
    documento = pdfium.PdfDocument(pdf)
    documento[0].set_rotation(180)
    documento.save(tmp_path / "virado.pdf")
    r = processar(tmp_path / "virado.pdf", Modo.REGRAS, config)
    assert r.documento.numero == gabarito.numero
    assert r.documento.valor_total == gabarito.valor_total


def test_layout_desconhecido_vai_para_revisao_com_motivo(amostra, config):
    pdf, _ = amostra("d_01_digital")
    r = processar(pdf, Modo.REGRAS, config)
    assert r.situacao == "revisao"
    assert all(m.mensagem for m in r.motivos)


def test_campo_ausente_fica_nulo_e_nao_usa_dado_do_cliente(config):
    leitura = leitura_de(
        "NOTA FISCAL DE VENDA",
        "Destinatário: Comercial Exemplo Ltda",
        "CNPJ do destinatário: 99.971.014/9233-15",
        "Vencimento: 10/10/2026",
        "Subtotal: 10,00",
    )
    doc = extrair(montar_linhas(leitura)).documento
    assert doc.tipo == "nota_fiscal"
    assert (doc.emissor_nome, doc.emissor_cnpj, doc.data_emissao) == (None, None, None)
    assert (doc.numero, doc.valor_total, doc.forma_pagamento, doc.itens) == (None, None, None, [])


def test_valor_abaixo_do_rotulo_na_mesma_coluna():
    leitura = leitura_de("Vencimento|Emissão", "20/10/2026|10/10/2026")
    assert str(extrair(montar_linhas(leitura)).documento.data_emissao) == "2026-10-10"


def test_ocr_de_baixa_confianca_vai_para_revisao(amostra, config):
    pdf, _ = amostra("a_01_digital")
    leitura = ler_pdf(pdf, config)
    for palavra in leitura.paginas[0].palavras:
        palavra.confianca = 50
    r = analisar("x.pdf", leitura, Modo.REGRAS, config)
    assert r.situacao == "revisao"
    assert {m.codigo for m in r.motivos} == {"ocr_incerto"}


def test_lote_preserva_a_ordem_e_isola_o_erro(amostra, config, tmp_path):
    ruim = tmp_path / "ruim.pdf"
    ruim.write_bytes(b"nada")
    caminhos = [amostra("c_01_digital")[0], ruim, amostra("a_01_digital")[0]]
    resultados = list(processar_lote(caminhos, Modo.REGRAS, config))
    assert [r.arquivo for r in resultados] == [c.name for c in caminhos]
    assert [r.situacao for r in resultados] == ["aprovado", "erro", "aprovado"]
