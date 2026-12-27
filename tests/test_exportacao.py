import csv
import io
import json
from datetime import datetime

import pytest
from openpyxl import load_workbook

from extrator_pdf.exportacao import neutralizar, para_csv, para_excel, para_json
from extrator_pdf.modelos import Modo, Resultado

FORMULAS = ["=1+1", "+1", "-1", "@SUM(A1)", "\t=1", "\n=1", "  =1", "\u200b=1", "＝1", "\x01=1",
            "|x", "%0A"]  # fmt: skip


@pytest.fixture
def resultado(documento):
    documento.emissor_nome = '=HYPERLINK("http://exemplo.invalid")'
    documento.itens[0].descricao = "@SUM(1;2)"
    return Resultado(arquivo="+a.pdf", modo=Modo.REGRAS, situacao="aprovado", documento=documento)


@pytest.mark.parametrize("texto", FORMULAS)
def test_formula_e_neutralizada(texto):
    assert neutralizar(texto).startswith("'")


@pytest.mark.parametrize("texto", ["Papelaria Ltda", "3-em-1", "a=b", ""])
def test_texto_comum_nao_muda(texto):
    assert neutralizar(texto) == texto


def test_csv(resultado):
    linhas = list(csv.DictReader(io.StringIO(para_csv([resultado]).decode("utf-8-sig")),
                                 delimiter=";"))  # fmt: skip
    assert linhas[0]["emissor_nome"].startswith("'=")
    assert linhas[0]["arquivo"] == "'+a.pdf"
    assert (linhas[0]["valor_total"], linhas[0]["data_emissao"]) == ("25,00", "2026-03-15")
    itens = para_csv([resultado], "itens").decode("utf-8-sig")
    assert "'@SUM(1;2)" in itens


def test_excel(resultado):
    livro = load_workbook(io.BytesIO(para_excel([resultado])))
    documentos, itens = livro["Documentos"], livro["Itens"]
    assert all(c.data_type != "f" for aba in livro for linha in aba for c in linha)
    linha = dict(zip([c.value for c in documentos[1]], documentos[2], strict=True))
    assert linha["emissor_nome"].value.startswith("'=")
    assert linha["valor_total"].value == 25
    assert linha["data_emissao"].value == datetime(2026, 3, 15)
    assert linha["numero"].value == "000123"  # zeros à esquerda preservados
    assert itens.max_row == 3


def test_json_mantem_nulos(resultado):
    resultado.documento.forma_pagamento = None
    dados = json.loads(para_json([resultado]))
    assert dados[0]["documento"]["forma_pagamento"] is None
    assert dados[0]["documento"]["valor_total"] == "25.00"


def test_lote_vazio():
    assert len(para_csv([]).splitlines()) == 1
    assert para_excel([])
    assert json.loads(para_json([])) == []
