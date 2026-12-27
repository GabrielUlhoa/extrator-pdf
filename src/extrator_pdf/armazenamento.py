"""Guarda os documentos em revisão: SQLite para os dados e uma pasta para os PDFs."""

import shutil
import sqlite3
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from pydantic import BaseModel

from .modelos import Documento, Resultado

_ESQUEMA = """
CREATE TABLE IF NOT EXISTS documentos (
    id TEXT PRIMARY KEY,
    criado_em REAL NOT NULL,
    situacao TEXT NOT NULL,
    resultado TEXT NOT NULL,
    original TEXT NOT NULL,
    paginas INTEGER NOT NULL
)
"""


class Registro(BaseModel):
    id: str
    criado_em: float
    paginas: int
    resultado: Resultado
    # O que a máquina extraiu, preservado para auditar as correções humanas.
    original: Documento


class Armazenamento:
    def __init__(self, pasta: Path):
        self.pasta = pasta
        self.pdfs = pasta / "pdfs"
        self.pdfs.mkdir(parents=True, exist_ok=True)
        self.banco = pasta / "revisao.sqlite3"
        with self._conexao() as c:
            c.execute(_ESQUEMA)

    @contextmanager
    def _conexao(self) -> Iterator[sqlite3.Connection]:
        conexao = sqlite3.connect(self.banco, timeout=10)
        conexao.row_factory = sqlite3.Row
        try:
            with conexao:
                yield conexao
        finally:
            conexao.close()

    def salvar(self, resultado: Resultado, pdf: Path, paginas: int) -> Registro:
        """Registra o resultado. O PDF só é mantido se puder ser exibido na revisão."""
        registro = Registro(
            id=uuid.uuid4().hex,
            criado_em=time.time(),
            paginas=paginas,
            resultado=resultado,
            original=resultado.documento,
        )
        if resultado.situacao != "erro":
            shutil.move(pdf, self.caminho_pdf(registro.id))
        with self._conexao() as c:
            c.execute(
                "INSERT INTO documentos VALUES (?, ?, ?, ?, ?, ?)",
                (
                    registro.id,
                    registro.criado_em,
                    resultado.situacao,
                    resultado.model_dump_json(),
                    registro.original.model_dump_json(),
                    paginas,
                ),
            )
        return registro

    def caminho_pdf(self, id_: str) -> Path:
        return self.pdfs / f"{id_}.pdf"

    @staticmethod
    def _registro(linha: sqlite3.Row) -> Registro:
        return Registro(
            id=linha["id"],
            criado_em=linha["criado_em"],
            paginas=linha["paginas"],
            resultado=Resultado.model_validate_json(linha["resultado"]),
            original=Documento.model_validate_json(linha["original"]),
        )

    def obter(self, id_: str) -> Registro | None:
        with self._conexao() as c:
            linha = c.execute("SELECT * FROM documentos WHERE id = ?", (id_,)).fetchone()
        return self._registro(linha) if linha else None

    def listar(self, situacao: str | None = None) -> list[Registro]:
        filtro, valores = ("WHERE situacao = ?", (situacao,)) if situacao else ("", ())
        with self._conexao() as c:
            linhas = c.execute(
                f"SELECT * FROM documentos {filtro} ORDER BY criado_em, rowid", valores
            ).fetchall()
        return [self._registro(linha) for linha in linhas]

    def atualizar(self, id_: str, resultado: Resultado) -> None:
        with self._conexao() as c:
            c.execute(
                "UPDATE documentos SET situacao = ?, resultado = ? WHERE id = ?",
                (resultado.situacao, resultado.model_dump_json(), id_),
            )

    def apagar(self, id_: str) -> bool:
        with self._conexao() as c:
            apagou = c.execute("DELETE FROM documentos WHERE id = ?", (id_,)).rowcount > 0
        self.caminho_pdf(id_).unlink(missing_ok=True)
        return apagou

    def expurgar(self, horas: float) -> int:
        """Apaga documentos vencidos e PDFs que ficaram sem registro."""
        limite = time.time() - horas * 3600
        with self._conexao() as c:
            vencidos = [
                linha["id"]
                for linha in c.execute("SELECT id FROM documentos WHERE criado_em < ?", (limite,))
            ]
        for id_ in vencidos:
            self.apagar(id_)
        for pdf in self.pdfs.glob("*.pdf"):
            if pdf.stat().st_mtime < limite and self.obter(pdf.stem) is None:
                pdf.unlink(missing_ok=True)
        # Envios interrompidos por uma queda do servidor.
        for sobra in self.pasta.glob("envio-*"):
            if sobra.stat().st_mtime < time.time() - 3600:
                shutil.rmtree(sobra, ignore_errors=True)
        return len(vencidos)
