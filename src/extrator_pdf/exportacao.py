"""Exportação para CSV, Excel e JSON, com proteção contra fórmulas injetadas."""

import csv
import io
import json
import re
import unicodedata
from collections.abc import Iterable
from datetime import date
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from .modelos import Resultado

COLUNAS_DOCUMENTO = [
    "arquivo", "situacao", "tipo", "numero", "data_emissao", "emissor_nome", "emissor_cnpj",
    "valor_total", "forma_pagamento", "quantidade_itens", "motivos",
]  # fmt: skip
COLUNAS_ITEM = [
    "arquivo", "numero", "item", "descricao", "quantidade", "valor_unitario", "valor_total",
]  # fmt: skip
_CONTROLE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def neutralizar(texto: str) -> str:
    """Impede que Excel ou LibreOffice interpretem o texto como fórmula.

    O apóstrofo inicial força a célula a ser texto. A checagem ignora espaços e caracteres
    invisíveis do começo e trata as variantes largas (＝, ＋, －, ＠) como as comuns.
    """
    texto = _CONTROLE.sub("", texto)
    visivel = "".join(
        c for c in unicodedata.normalize("NFKC", texto) if unicodedata.category(c) != "Cf"
    )
    if texto[:1] in ("\t", "\r", "\n") or visivel.lstrip()[:1] in ("=", "+", "-", "@", "|", "%"):
        return "'" + texto
    return texto


def _linhas_documentos(resultados: Iterable[Resultado]) -> list[list]:
    return [
        [
            r.arquivo, r.situacao, r.documento.tipo, r.documento.numero, r.documento.data_emissao,
            r.documento.emissor_nome, r.documento.emissor_cnpj, r.documento.valor_total,
            r.documento.forma_pagamento, len(r.documento.itens),
            " ".join(dict.fromkeys(m.mensagem for m in r.motivos)),
        ]
        for r in resultados
    ]  # fmt: skip


def _linhas_itens(resultados: Iterable[Resultado]) -> list[list]:
    return [
        [r.arquivo, r.documento.numero, n, i.descricao, i.quantidade, i.valor_unitario,
         i.valor_total]
        for r in resultados
        for n, i in enumerate(r.documento.itens, start=1)
    ]  # fmt: skip


def _celula_csv(valor) -> str:
    if valor is None:
        return ""
    if isinstance(valor, Decimal):
        return format(valor, "f").replace(".", ",")
    if isinstance(valor, date):
        return valor.isoformat()
    if isinstance(valor, int):
        return str(valor)
    return neutralizar(str(valor))


def para_csv(resultados: list[Resultado], tabela: str = "documentos") -> bytes:
    """CSV no padrão do Excel em português: UTF-8 com BOM, ';' e vírgula decimal."""
    if tabela == "itens":
        colunas, linhas = COLUNAS_ITEM, _linhas_itens(resultados)
    else:
        colunas, linhas = COLUNAS_DOCUMENTO, _linhas_documentos(resultados)
    saida = io.StringIO()
    escritor = csv.writer(saida, delimiter=";", lineterminator="\r\n")
    escritor.writerow(colunas)
    escritor.writerows([_celula_csv(v) for v in linha] for linha in linhas)
    return saida.getvalue().encode("utf-8-sig")


def para_excel(resultados: list[Resultado]) -> bytes:
    livro = Workbook()
    livro.remove(livro.active)
    abas = {
        "Documentos": (COLUNAS_DOCUMENTO, _linhas_documentos(resultados)),
        "Itens": (COLUNAS_ITEM, _linhas_itens(resultados)),
    }
    for nome, (colunas, linhas) in abas.items():
        aba = livro.create_sheet(nome)
        aba.append(colunas)
        for celula in aba[1]:
            celula.font = Font(bold=True, color="FFFFFF")
            celula.fill = PatternFill("solid", fgColor="1F3A5F")
        for n, linha in enumerate(linhas, start=2):
            for c, valor in enumerate(linha, start=1):
                celula = aba.cell(n, c)
                if isinstance(valor, str):
                    celula.value = neutralizar(str(valor))
                    celula.data_type = "s"
                elif valor is not None:
                    celula.value = valor
                    if isinstance(valor, Decimal):
                        quantidade = colunas[c - 1] == "quantidade"
                        celula.number_format = "0.###" if quantidade else "#,##0.00"
                    elif isinstance(valor, date):
                        celula.number_format = "dd/mm/yyyy"
        aba.freeze_panes = "A2"
        aba.auto_filter.ref = aba.dimensions
        for c, coluna in enumerate(aba.columns, start=1):
            maior = max(len(str(x.value or "")) for x in coluna)
            aba.column_dimensions[get_column_letter(c)].width = min(60, maior + 3)
    saida = io.BytesIO()
    livro.save(saida)
    return saida.getvalue()


def para_json(resultados: list[Resultado]) -> bytes:
    dados = [r.model_dump(mode="json") for r in resultados]
    return (json.dumps(dados, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
