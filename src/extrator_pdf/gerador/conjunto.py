"""Gera o conjunto completo de PDFs e o gabarito de cada um."""

import json
import random
import tempfile
from pathlib import Path

from ..modelos import TipoDocumento
from .dados import gerar_dados
from .digitalizacao import NIVEIS, digitalizar
from .layout_reservado import layout_d
from .layouts import layout_a, layout_b, layout_c

LAYOUTS = {
    "a": (layout_a, TipoDocumento.NOTA_FISCAL),
    "b": (layout_b, TipoDocumento.RECIBO),
    "c": (layout_c, TipoDocumento.NOTA_SERVICO),
    "d": (layout_d, TipoDocumento.COMPROVANTE),
}
LAYOUT_RESERVADO = "d"


def gerar_conjunto(destino: Path, por_layout: int = 24, semente: int = 2026) -> list[dict]:
    """Metade digital e metade digitalizada, com os níveis de degradação alternados."""
    pdfs, gabaritos = destino / "pdf", destino / "gabarito"
    pdfs.mkdir(parents=True, exist_ok=True)
    gabaritos.mkdir(parents=True, exist_ok=True)
    niveis = list(NIVEIS)
    fichas = []
    for nome, (desenhar, tipo) in LAYOUTS.items():
        for i in range(por_layout):
            rng = random.Random(f"{semente}-{nome}-{i}")
            dados = gerar_dados(tipo, rng)
            nivel = niveis[(i // 2) % len(niveis)] if i % 2 else "digital"
            arquivo = f"{nome}_{i + 1:02d}_{nivel}.pdf"
            if nivel == "digital":
                desenhar(dados, pdfs / arquivo)
            else:
                with tempfile.TemporaryDirectory() as tmp:
                    limpo = Path(tmp) / "limpo.pdf"
                    desenhar(dados, limpo)
                    digitalizar(limpo, pdfs / arquivo, nivel, rng)
            ficha = {
                "arquivo": arquivo,
                "layout": nome,
                "versao": nivel,
                "conjunto": "teste" if nome == LAYOUT_RESERVADO else "desenvolvimento",
                "documento": dados.gabarito.model_dump(mode="json"),
            }
            (gabaritos / f"{Path(arquivo).stem}.json").write_text(
                json.dumps(ficha, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            fichas.append(ficha)
    return fichas
