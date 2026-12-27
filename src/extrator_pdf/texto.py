"""Organiza palavras soltas em linhas e segmentos, preservando a posição na página."""

import itertools
from dataclasses import dataclass, field
from statistics import median

from .modelos import Leitura, Pagina, Palavra
from .normalizacao import sem_acento


@dataclass
class Segmento:
    """Palavras vizinhas da mesma linha, sem um vão grande entre elas."""

    palavras: list[Palavra]

    @property
    def texto(self) -> str:
        return " ".join(p.texto for p in self.palavras)

    @property
    def x0(self) -> float:
        return self.palavras[0].x0

    @property
    def x1(self) -> float:
        return self.palavras[-1].x1


@dataclass
class Linha:
    segmentos: list[Segmento]
    pagina: int = 1
    altura: float = field(default=0)

    @property
    def palavras(self) -> list[Palavra]:
        return [p for s in self.segmentos for p in s.palavras]

    @property
    def texto(self) -> str:
        return " ".join(s.texto for s in self.segmentos)

    @property
    def topo(self) -> float:
        return min(p.topo for p in self.palavras)

    @property
    def busca(self) -> str:
        return sem_acento(self.texto).lower()


def _agrupar(pagina: Pagina) -> list[Linha]:
    if not pagina.palavras:
        return []
    altura = median(p.base - p.topo for p in pagina.palavras)
    grupos: list[list[Palavra]] = []
    for palavra in sorted(pagina.palavras, key=lambda p: (p.topo + p.base) / 2):
        centro = (palavra.topo + palavra.base) / 2
        if grupos:
            centros = [(p.topo + p.base) / 2 for p in grupos[-1]]
            if centro - sum(centros) / len(centros) <= 0.5 * altura:
                grupos[-1].append(palavra)
                continue
        grupos.append([palavra])
    linhas = []
    for grupo in grupos:
        grupo.sort(key=lambda p: p.x0)
        segmentos = [Segmento([grupo[0]])]
        for anterior, palavra in itertools.pairwise(grupo):
            alt = max(anterior.base - anterior.topo, palavra.base - palavra.topo, altura)
            if palavra.x0 - anterior.x1 > 1.1 * alt:
                segmentos.append(Segmento([palavra]))
            else:
                segmentos[-1].palavras.append(palavra)
        linhas.append(Linha(segmentos, pagina.numero, altura))
    return linhas


def montar_linhas(leitura: Leitura) -> list[Linha]:
    return [linha for pagina in leitura.paginas for linha in _agrupar(pagina)]


def texto_simples(linhas: list[Linha]) -> str:
    """Texto para o LLM: vãos grandes viram ' | ' para conservar as colunas."""
    return "\n".join(" | ".join(s.texto for s in linha.segmentos) for linha in linhas)
