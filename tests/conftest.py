import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from extrator_pdf.config import Config
from extrator_pdf.modelos import Documento, FormaPagamento, Item, TipoDocumento

AMOSTRAS = Path(__file__).parent.parent / "sample_data"


@pytest.fixture
def config(tmp_path, monkeypatch) -> Config:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    return Config(_env_file=None, dir_dados=tmp_path / "dados", trabalhadores=2,
                  arquivo_gastos=tmp_path / "gastos.json")  # fmt: skip


@pytest.fixture
def amostra():
    def abrir(nome: str) -> tuple[Path, Documento]:
        ficha = json.loads((AMOSTRAS / "gabarito" / f"{nome}.json").read_text(encoding="utf-8"))
        return AMOSTRAS / "pdf" / f"{nome}.pdf", Documento(**ficha["documento"])

    return abrir


@pytest.fixture
def documento() -> Documento:
    return Documento(
        tipo=TipoDocumento.NOTA_FISCAL,
        numero="000123",
        data_emissao=date(2026, 3, 15),
        emissor_nome="Papelaria Exemplo Ltda",
        emissor_cnpj="99.971.014/9233-15",
        itens=[
            Item(descricao="Caderno", quantidade=2, valor_unitario="10.50", valor_total="21.00"),
            Item(descricao="Caneta", quantidade=1, valor_unitario="4.00", valor_total="4.00"),
        ],
        valor_total=Decimal("25.00"),
        forma_pagamento=FormaPagamento.PIX,
    )
