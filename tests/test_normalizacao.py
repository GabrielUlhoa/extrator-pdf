from datetime import date
from decimal import Decimal

import pytest

from extrator_pdf.normalizacao import cnpj_valido, completar_cnpj, ler_cnpj, ler_data, ler_valor


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("1.234,56", "1234.56"),
        ("R$ 10,00", "10.00"),
        ("R$1.234.567,89", "1234567.89"),
        ("12", "12"),
        ("1.234", "1234"),
        ("12.50", "12.50"),
        ("-5,00", "-5.00"),
        ("1,5", "1.5"),
    ],
)
def test_ler_valor(texto, esperado):
    assert ler_valor(texto) == Decimal(esperado)


@pytest.mark.parametrize("texto", [None, "", "abc", "1.2.3", "1,234.56", "12,3,4", "NaN"])
def test_valor_sem_formato_claro_fica_nulo(texto):
    assert ler_valor(texto) is None


@pytest.mark.parametrize(
    "texto",
    ["15/03/2026", "15-03-2026", "15.03.26", "2026-03-15", "15 de março de 2026", "15 mar 2026"],
)
def test_ler_data(texto):
    assert ler_data(texto) == date(2026, 3, 15)


@pytest.mark.parametrize("texto", [None, "", "31/02/2026", "15/13/2026", "15 de foo de 2026"])
def test_data_impossivel_fica_nula(texto):
    assert ler_data(texto) is None


def test_cnpj_numerico_e_alfanumerico():
    # Exemplo do manual da Receita Federal para o CNPJ alfanumérico.
    assert cnpj_valido("12.ABC.345/01DE-35")
    assert cnpj_valido("99.971.014/9233-15")
    assert not cnpj_valido("99.971.014/9233-16")
    assert not cnpj_valido("00.000.000/0000-00")
    assert not cnpj_valido("123")
    assert cnpj_valido(completar_cnpj("999000009001"))


def test_cnpj_so_e_corrigido_quando_os_digitos_fecham():
    assert ler_cnpj("99.97I.O14/9233-15") == "99.971.014/9233-15"
    # A correção não fecha a conta: o texto lido é preservado e a validação reprova.
    assert ler_cnpj("99.97I.O14/9233-99") == "99.97I.O14/9233-99"
    assert ler_cnpj("99.971.014") is None
