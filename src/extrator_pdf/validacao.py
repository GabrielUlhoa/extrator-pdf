"""Regras de negócio que decidem se um documento pode seguir sem revisão."""

from datetime import date, timedelta
from decimal import Decimal

from .modelos import Documento, Motivo
from .normalizacao import cnpj_valido

CENTAVO = Decimal("0.01")
DATA_MINIMA = date(2000, 1, 1)
NOMES = {
    "tipo": "Tipo do documento",
    "numero": "Número",
    "data_emissao": "Data de emissão",
    "emissor_nome": "Nome do emissor",
    "emissor_cnpj": "CNPJ do emissor",
    "itens": "Itens",
    "valor_total": "Valor total",
    "forma_pagamento": "Forma de pagamento",
}


def _reais(valor: Decimal) -> str:
    return f"R$ {valor:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


def _problema(codigo: str, campo: str, mensagem: str) -> Motivo:
    return Motivo(codigo=codigo, campo=campo, mensagem=mensagem, aciona_llm=True)


def _validar_itens(doc: Documento) -> list[Motivo]:
    motivos = []
    for n, item in enumerate(doc.itens, start=1):
        faltando = [
            nome
            for nome, valor in (
                ("descrição", item.descricao),
                ("quantidade", item.quantidade),
                ("valor unitário", item.valor_unitario),
                ("valor total", item.valor_total),
            )
            if valor is None or valor == ""
        ]
        if faltando:
            texto = f"Item {n} sem {', '.join(faltando)}."
            motivos.append(_problema("item_incompleto", "itens", texto))
            continue
        if item.quantidade <= 0 or item.valor_unitario < 0 or item.valor_total < 0:
            motivos.append(
                _problema("item_invalido", "itens", f"Item {n} tem valor negativo ou zerado.")
            )
        elif abs(item.quantidade * item.valor_unitario - item.valor_total) > CENTAVO:
            motivos.append(
                _problema(
                    "item_nao_fecha",
                    "itens",
                    f"Item {n}: quantidade x valor unitário não dá {_reais(item.valor_total)}.",
                )
            )
    return motivos


def validar(doc: Documento, hoje: date | None = None) -> list[Motivo]:
    """Confere presença, formato, dígitos do CNPJ, data e soma dos itens."""
    hoje = hoje or date.today()
    motivos = [
        _problema("campo_ausente", campo, f"{nome}: não encontrado no documento.")
        for campo, nome in NOMES.items()
        if not getattr(doc, campo) and getattr(doc, campo) != 0
    ]
    if doc.numero and not any(c.isdigit() for c in doc.numero):
        motivos.append(_problema("numero_invalido", "numero", "O número não contém dígitos."))
    if doc.emissor_cnpj and not cnpj_valido(doc.emissor_cnpj):
        motivos.append(
            _problema("cnpj_invalido", "emissor_cnpj", "Os dígitos do CNPJ não conferem.")
        )
    if doc.data_emissao:
        if doc.data_emissao > hoje + timedelta(days=1):
            motivos.append(
                _problema("data_futura", "data_emissao", "A data de emissão está no futuro.")
            )
        elif doc.data_emissao < DATA_MINIMA:
            motivos.append(
                _problema("data_antiga", "data_emissao", "A data de emissão é anterior a 2000.")
            )
    if doc.valor_total is not None and doc.valor_total <= 0:
        motivos.append(
            _problema("total_invalido", "valor_total", "O valor total deve ser maior que zero.")
        )
    motivos += _validar_itens(doc)
    if (
        doc.itens
        and doc.valor_total is not None
        and all(i.valor_total is not None for i in doc.itens)
    ):
        soma = sum(i.valor_total for i in doc.itens)
        if abs(soma - doc.valor_total) > CENTAVO:
            texto = f"Os itens somam {_reais(soma)}, mas o total é {_reais(doc.valor_total)}."
            motivos.append(_problema("soma_diverge", "itens", texto))
            motivos.append(_problema("soma_diverge", "valor_total", texto))
    return motivos


def validar_confianca(confianca: dict[str, float], minimo: float) -> list[Motivo]:
    """Leitura incerta pede conferência humana, mas não justifica pagar pelo LLM."""
    return [
        Motivo(
            codigo="ocr_incerto",
            campo=campo,
            mensagem=f"{NOMES[campo]}: leitura do OCR com confiança de {valor:.0f}%.",
        )
        for campo, valor in confianca.items()
        if valor < minimo
    ]
