"""Controle de gasto da API, somado entre execuções e processos."""

import fcntl
import json
import os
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
        with self.arquivo.with_suffix(".lock").open("w") as trava:
            fcntl.flock(trava, fcntl.LOCK_EX)
            dados = self._ler()
            antes = dict(dados)
            yield dados
            if dados != antes:
                self._gravar(dados)

    def _ler(self) -> dict:
        if not self.arquivo.exists():
            return {"gasto_usd": 0.0}
        # Um registro ilegível bloqueia novas chamadas em vez de recomeçar do zero.
        try:
            return {"gasto_usd": float(json.loads(self.arquivo.read_text())["gasto_usd"])}
        except (ValueError, KeyError, TypeError):
            raise LimiteAtingido(f"O registro de gastos {self.arquivo} está ilegível.") from None

    def _gravar(self, dados: dict) -> None:
        """Troca o arquivo de uma vez: uma queda no meio preserva o valor anterior."""
        novo = self.arquivo.with_suffix(".novo")
        with novo.open("w") as f:
            json.dump(dados, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(novo, self.arquivo)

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
