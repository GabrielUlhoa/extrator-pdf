"""Controle de gasto da API, somado entre execuções e processos."""

import fcntl
import json
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


class LimiteAtingido(Exception):
    """A próxima chamada poderia ultrapassar o limite de gasto."""


class Orcamento:
    """Reserva o pior caso antes de cada chamada e ajusta para o custo real depois.

    Se o processo cair no meio da chamada, a reserva fica contada: o erro é sempre para o
    lado de gastar menos do que o limite.
    """

    def __init__(self, arquivo: Path, limite_usd: float):
        self.arquivo = arquivo
        self.limite = limite_usd

    @contextmanager
    def _aberto(self) -> Iterator[dict]:
        self.arquivo.parent.mkdir(parents=True, exist_ok=True)
        with self.arquivo.open("a+", encoding="utf-8") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            f.seek(0)
            # Um arquivo ilegível gera erro em vez de recomeçar do zero e perder o controle.
            dados = json.loads(f.read() or '{"gasto_usd": 0.0}')
            yield dados
            f.seek(0)
            f.truncate()
            json.dump(dados, f)

    @property
    def gasto(self) -> float:
        with self._aberto() as dados:
            return dados["gasto_usd"]

    def reservar(self, valor: float) -> None:
        with self._aberto() as dados:
            if dados["gasto_usd"] + valor > self.limite:
                raise LimiteAtingido(
                    f"Limite de US$ {self.limite:.2f} atingido "
                    f"(já comprometidos US$ {dados['gasto_usd']:.4f})."
                )
            dados["gasto_usd"] += valor

    def ajustar(self, reservado: float, real: float) -> None:
        with self._aberto() as dados:
            dados["gasto_usd"] = max(0.0, dados["gasto_usd"] + real - reservado)
