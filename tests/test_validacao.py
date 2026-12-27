from datetime import date
from decimal import Decimal

import pytest

from extrator_pdf.modelos import Documento, Item
from extrator_pdf.validacao import NOMES, validar, validar_confianca

HOJE = date(2026, 12, 1)


def codigos(doc):
    return {(m.codigo, m.campo) for m in validar(doc, HOJE)}


def test_documento_correto_passa(documento):
    assert validar(documento, HOJE) == []


def test_documento_vazio_aponta_todos_os_campos():
    motivos = validar(Documento(), HOJE)
    assert {m.campo for m in motivos} == set(NOMES)
    assert all(m.aciona_llm for m in motivos)


@pytest.mark.parametrize(
    ("mudanca", "esperado"),
    [
        ({"emissor_cnpj": "99.971.014/9233-16"}, ("cnpj_invalido", "emissor_cnpj")),
        ({"data_emissao": date(2027, 1, 1)}, ("data_futura", "data_emissao")),
        ({"data_emissao": date(1999, 1, 1)}, ("data_antiga", "data_emissao")),
        ({"numero": "ABC"}, ("numero_invalido", "numero")),
        ({"valor_total": Decimal("0")}, ("total_invalido", "valor_total")),
        ({"valor_total": Decimal("25.02")}, ("soma_diverge", "valor_total")),
    ],
)
def test_problemas(documento, mudanca, esperado):
    assert esperado in codigos(documento.model_copy(update=mudanca))


def test_tolera_um_centavo_de_arredondamento(documento):
    assert not codigos(documento.model_copy(update={"valor_total": Decimal("25.01")}))


@pytest.mark.parametrize(
    ("item", "codigo"),
    [
        (Item(descricao="X", quantidade=2, valor_unitario=3, valor_total=7), "item_nao_fecha"),
        (Item(descricao="X", quantidade=None, valor_unitario=3, valor_total=3), "item_incompleto"),
        (Item(descricao="X", quantidade=-1, valor_unitario=3, valor_total=-3), "item_invalido"),
    ],
)
def test_itens_com_problema(documento, item, codigo):
    assert (codigo, "itens") in codigos(documento.model_copy(update={"itens": [item]}))


def test_ocr_incerto_pede_revisao_mas_nao_llm():
    motivos = validar_confianca({"numero": 40, "valor_total": 95}, 70)
    assert [m.campo for m in motivos] == ["numero"]
    assert not motivos[0].aciona_llm
