"""Conversores compartilhados entre regras, LLM, validação e avaliação."""

import re
import unicodedata
from datetime import date
from decimal import Decimal, InvalidOperation

MESES = {
    nome: i
    for i, nome in enumerate(
        [
            "janeiro",
            "fevereiro",
            "marco",
            "abril",
            "maio",
            "junho",
            "julho",
            "agosto",
            "setembro",
            "outubro",
            "novembro",
            "dezembro",
        ],
        start=1,
    )
}
_PESOS = (6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)
_TROCAS_OCR = str.maketrans(
    {"O": "0", "Q": "0", "D": "0", "I": "1", "L": "1", "S": "5", "B": "8", "Z": "2", "G": "6"}
)

RE_CNPJ = re.compile(
    r"(?<![0-9A-Za-z])[0-9A-Za-z]{2}\s?[.,]?\s?[0-9A-Za-z]{3}\s?[.,]?\s?[0-9A-Za-z]{3}\s?/\s?"
    r"[0-9A-Za-z]{4}\s?-?\s?[0-9A-Za-z]{2}(?![0-9A-Za-z])"
)
RE_VALOR = re.compile(r"(?<![\d.,])\d{1,3}(?:\.?\d{3})*[,.]\d{2}(?![\d%]|[.,]\d)")
RE_DATA = re.compile(
    r"(?<!\d)(?:\d{4}-\d{2}-\d{2}|\d{1,2}\s?[/.-]\s?\d{1,2}\s?[/.-]\s?(?:\d{4}|\d{2})"
    r"|\d{1,2}[ºo°]?\s+(?:de\s+)?[A-Za-zçÇ]{3,9}\.?\s+(?:de\s+)?\d{4})(?!\d)"
)


def sem_acento(texto: str) -> str:
    decomposto = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in decomposto if not unicodedata.combining(c))


def chave(texto: str | None) -> str:
    """Forma canônica para comparar textos: sem acento, caixa ou espaços repetidos."""
    return " ".join(sem_acento(texto or "").casefold().split())


def ler_valor(texto: str | None) -> Decimal | None:
    """Converte '1.234,56' ou 'R$ 10,00'. Devolve None se o formato não for claro."""
    if not texto:
        return None
    limpo = re.sub(r"(?i)r\s?\$|\s", "", texto)
    negativo = limpo.startswith("-")
    limpo = limpo.lstrip("-")
    if re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d{1,4})?|\d+(,\d{1,4})?", limpo):
        limpo = limpo.replace(".", "").replace(",", ".")
    elif not re.fullmatch(r"\d+\.\d{1,2}", limpo):
        return None
    try:
        valor = Decimal(limpo)
    except InvalidOperation:
        return None
    return -valor if negativo else valor


def ler_data(texto: str | None) -> date | None:
    if not texto:
        return None
    t = sem_acento(texto).casefold().strip()
    if m := re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", t):
        ano, mes, dia = map(int, m.groups())
    elif m := re.fullmatch(r"(\d{1,2})\s?[/.-]\s?(\d{1,2})\s?[/.-]\s?(\d{4}|\d{2})", t):
        dia, mes, ano = map(int, m.groups())
        ano += 2000 if ano < 100 else 0
    elif m := re.fullmatch(r"(\d{1,2})[o°]?\s+(?:de\s+)?([a-z]+)\.?\s+(?:de\s+)?(\d{4})", t):
        nome = m[2]
        mes = next((n for mes_nome, n in MESES.items() if mes_nome.startswith(nome)), 0)
        dia, ano = int(m[1]), int(m[3])
    else:
        return None
    try:
        return date(ano, mes, dia)
    except ValueError:
        return None


def _digitos_verificadores(base: str) -> str:
    # O CNPJ alfanumérico (em vigor desde julho de 2026) usa o código ASCII menos 48,
    # o que mantém o cálculo idêntico para CNPJs só com números.
    valores = [ord(c) - 48 for c in base]
    for pesos in (_PESOS[1:], _PESOS):
        resto = sum(v * p for v, p in zip(valores, pesos, strict=True)) % 11
        valores.append(0 if resto < 2 else 11 - resto)
    return f"{valores[-2]}{valores[-1]}"


def cnpj_valido(cnpj: str | None) -> bool:
    c = re.sub(r"[.\-/\s]", "", cnpj or "")
    if not re.fullmatch(r"[0-9A-Z]{12}\d{2}", c) or len(set(c)) == 1:
        return False
    return _digitos_verificadores(c[:12]) == c[12:]


def formatar_cnpj(cnpj: str) -> str:
    return f"{cnpj[:2]}.{cnpj[2:5]}.{cnpj[5:8]}/{cnpj[8:12]}-{cnpj[12:]}"


def completar_cnpj(base: str) -> str:
    return formatar_cnpj(base + _digitos_verificadores(base))


def ler_cnpj(texto: str | None) -> str | None:
    """Normaliza o CNPJ para o formato com pontuação.

    Confusões comuns de OCR (O/0, I/1, S/5...) só são desfeitas quando o texto original
    não fecha os dígitos verificadores e o corrigido fecha.
    """
    c = re.sub(r"[^0-9A-Za-z]", "", texto or "").upper()
    if len(c) != 14:
        return None
    if not cnpj_valido(c):
        for tentativa in (c[:12] + c[12:].translate(_TROCAS_OCR), c.translate(_TROCAS_OCR)):
            if cnpj_valido(tentativa):
                return formatar_cnpj(tentativa)
    return formatar_cnpj(c)
