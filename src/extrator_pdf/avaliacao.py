"""Compara regras, LLM e abordagem combinada contra o gabarito.

Sem `--real`, o LLM é substituído por um simulador que responde com o próprio gabarito. Isso
não mede o LLM: mostra o teto da abordagem combinada, ou seja, o que restaria de erro mesmo
com um LLM perfeito, e quantos documentos precisariam dele.
"""

import json
import platform
import statistics
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

from .config import Config
from .leitura import ler_pdf
from .llm import (
    ClienteClaude,
    ClienteLLM,
    ClienteSimulado,
    custo_provavel,
)
from .modelos import CAMPOS, Documento, ItemLLM, Modo, RespostaLLM, Resultado
from .normalizacao import chave
from .orcamento import Orcamento
from .pipeline import analisar
from .texto import montar_linhas, texto_simples
from .validacao import NOMES


def comparavel(documento: Documento) -> dict:
    """Ignora só caixa, acento e espaços repetidos em textos livres."""
    dados = {campo: getattr(documento, campo) for campo in CAMPOS}
    dados["emissor_nome"] = chave(documento.emissor_nome)
    dados["itens"] = [
        (chave(i.descricao), i.quantidade, i.valor_unitario, i.valor_total) for i in documento.itens
    ]
    return dados


def _reais(valor) -> str | None:
    if valor is None:
        return None
    return f"{valor:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


def resposta_do_gabarito(d: Documento) -> RespostaLLM:
    return RespostaLLM(
        tipo=d.tipo,
        numero=d.numero,
        data_emissao=f"{d.data_emissao:%d/%m/%Y}",
        emissor_nome=d.emissor_nome,
        emissor_cnpj=d.emissor_cnpj,
        itens=[
            ItemLLM(
                descricao=i.descricao,
                quantidade=str(i.quantidade),
                valor_unitario=_reais(i.valor_unitario),
                valor_total=_reais(i.valor_total),
            )
            for i in d.itens
        ],
        valor_total=_reais(d.valor_total),
        forma_pagamento=d.forma_pagamento,
    )


def _resumir(pares: list[tuple[dict, Resultado]]) -> dict:
    total = len(pares)
    acertos = dict.fromkeys(CAMPOS, 0)
    corretos = aprovados = silenciosos = 0
    for ficha, resultado in pares:
        certo = comparavel(Documento(**ficha["documento"]))
        obtido = comparavel(resultado.documento)
        iguais = {campo: certo[campo] == obtido[campo] for campo in CAMPOS}
        for campo in CAMPOS:
            acertos[campo] += iguais[campo]
        corretos += all(iguais.values())
        if resultado.situacao == "aprovado":
            aprovados += 1
            silenciosos += not all(iguais.values())
    tempos = [r.segundos for _, r in pares]
    return {
        "documentos": total,
        "acerto_por_campo": {c: acertos[c] / total for c in CAMPOS},
        "documentos_corretos": corretos,
        "aprovados_sem_revisao": aprovados,
        "erros_silenciosos": silenciosos,
        "chamadas_llm": sum(r.uso.chamadas for _, r in pares),
        "falhas_llm": sum(any(m.codigo == "llm_indisponivel" for m in r.motivos) for _, r in pares),
        "custo_usd": sum(r.uso.custo_usd for _, r in pares),
        "segundos_mediana": statistics.median(tempos),
        "segundos_cpu_mediana": statistics.median(r.segundos_cpu for _, r in pares),
        "segundos_total": sum(tempos),
    }


def _recortes(pares: list[tuple[dict, Resultado]]) -> dict:
    grupos: dict[str, list] = {}
    for ficha, resultado in pares:
        versao = "digital" if ficha["versao"] == "digital" else "digitalizado"
        conjunto = ficha["conjunto"]
        # Conjunto (set): nos digitais, a versão e o tipo de origem têm o mesmo nome.
        for nome in {conjunto, f"{conjunto}/{versao}", f"{conjunto}/{ficha['versao']}"}:
            grupos.setdefault(nome, []).append((ficha, resultado))
    return {nome: _resumir(grupo) for nome, grupo in sorted(grupos.items())}


def avaliar(dados: Path, config: Config, real: bool = False, avisar=print) -> dict:
    fichas = [
        json.loads(p.read_text(encoding="utf-8"))
        for p in sorted((dados / "gabarito").glob("*.json"))
    ]
    if not fichas:
        raise FileNotFoundError(f"Nenhum gabarito em {dados}. Rode antes: extrator gerar")
    avisar(f"Lendo {len(fichas)} documentos...")
    with ThreadPoolExecutor(config.trabalhadores) as grupo:
        leituras = list(grupo.map(lambda f: ler_pdf(dados / "pdf" / f["arquivo"], config), fichas))

    textos = [texto_simples(montar_linhas(leitura)) for leitura in leituras]
    custos = [custo_provavel(config, t, le.imagens) for t, le in zip(textos, leituras, strict=True)]
    regras = [
        analisar(f["arquivo"], le, Modo.REGRAS, config)
        for f, le in zip(fichas, leituras, strict=True)
    ]
    escalados = [any(m.aciona_llm for m in r.motivos) for r in regras]
    estimativa = {
        Modo.LLM: sum(custos),
        Modo.COMBINADO: sum(c for c, e in zip(custos, escalados, strict=True) if e),
    }
    avisar(
        f"Custo estimado com {config.modelo}: US$ {estimativa[Modo.LLM]:.4f} (só LLM) + "
        f"US$ {estimativa[Modo.COMBINADO]:.4f} (combinado)."
    )

    cliente: ClienteLLM
    if real:
        orcamento = Orcamento(config.arquivo_gastos, config.limite_usd)
        disponivel = orcamento.limite - orcamento.gasto
        if sum(estimativa.values()) > disponivel:
            raise ValueError(f"A estimativa passa do saldo de US$ {disponivel:.4f}.")
        cliente = ClienteClaude(config, orcamento)
    else:
        cliente = ClienteSimulado(
            {f["arquivo"]: resposta_do_gabarito(Documento(**f["documento"])) for f in fichas}
        )

    modos = {Modo.REGRAS: regras}
    for modo in (Modo.COMBINADO, Modo.LLM) if real else (Modo.COMBINADO,):
        avisar(f"Avaliando o modo {modo}...")
        modos[modo] = [
            analisar(f["arquivo"], le, modo, config, cliente)
            for f, le in zip(fichas, leituras, strict=True)
        ]
    return {
        "data": datetime.now(UTC).date().isoformat(),
        "llm": "real" if real else "simulado",
        "modelo": config.modelo,
        "ambiente": f"Python {platform.python_version()}, {config.trabalhadores} leituras por vez",
        "custo_estimado_usd": {m.value: v for m, v in estimativa.items()},
        "modos": {
            modo.value: _recortes(list(zip(fichas, resultados, strict=True)))
            for modo, resultados in modos.items()
        },
    }


def _pct(parte: float, total: float = 1) -> str:
    return f"{100 * parte / total:.0f}%" if total else "-"


TITULOS = {"regras": "Regras", "llm": "Só LLM", "combinado": "Combinado"}
CONJUNTOS = {"desenvolvimento": "layouts A, B e C", "teste": "layout D, reservado"}


def relatorio(r: dict) -> str:
    simulado = r["llm"] == "simulado"
    nomes = dict(TITULOS)
    if simulado:
        nomes["combinado"] = "Combinado (teto com LLM perfeito, simulado)"
    linhas = [
        "# Resultados da avaliação",
        "",
        f"Gerado em {r['data']} por `extrator avaliar{'' if simulado else ' --real'}`. "
        f"{r['ambiente']}. Todos os documentos são sintéticos.",
        "",
    ]
    if simulado:
        linhas += [
            "> **As métricas do LLM estão pendentes.** Não havia chave de API. A coluna simulada "
            "usa o gabarito como resposta: indica o limite superior da abordagem combinada, não "
            "o desempenho da Claude. Para medir de verdade: `extrator avaliar --real`.",
            "",
        ]
    for conjunto, descricao in CONJUNTOS.items():
        presentes = {m: v[conjunto] for m, v in r["modos"].items() if conjunto in v}
        if not presentes:
            continue
        total = next(iter(presentes.values()))["documentos"]
        linhas += [
            f"## Conjunto de {conjunto} ({descricao}): {total} documentos",
            "",
            "| Métrica | " + " | ".join(nomes[m] for m in presentes) + " |",
            "|---|" + "---:|" * len(presentes),
        ]

        def linha(titulo, formatar, presentes=presentes):
            return f"| {titulo} | " + " | ".join(formatar(m) for m in presentes.values()) + " |"

        linhas += [linha(NOMES[c], lambda m, c=c: _pct(m["acerto_por_campo"][c])) for c in CAMPOS]
        linhas += [
            linha(
                "**Totalmente corretos**",
                lambda m: f"**{m['documentos_corretos']} de {m['documentos']}**",
            ),
            linha(
                "Aprovados sem revisão",
                lambda m: f"{m['aprovados_sem_revisao']} de {m['documentos']}",
            ),
            linha(
                "Erros silenciosos (aprovados, mas errados)", lambda m: str(m["erros_silenciosos"])
            ),
            linha("Chamadas ao LLM", lambda m: str(m["chamadas_llm"])),
            linha("Chamadas ao LLM com falha", lambda m: str(m["falhas_llm"])),
            linha("Tempo por documento (mediana)", lambda m: f"{m['segundos_mediana']:.2f} s"),
            linha("Tempo de CPU por documento", lambda m: f"{m['segundos_cpu_mediana']:.2f} s"),
        ]
        if not simulado:
            linhas.append(linha("Custo", lambda m: f"US$ {m['custo_usd']:.4f}"))
        linhas += [
            "",
            f"Só regras, por qualidade do arquivo ({conjunto}):",
            "",
            "| Versão | Documentos | Corretos | Aprovados sem revisão | Erros silenciosos "
            "| CPU (mediana) |",
            "|---|---:|---:|---:|---:|---:|",
        ]
        for versao in ("digital", "leve", "medio", "pesado"):
            m = r["modos"]["regras"].get(f"{conjunto}/{versao}")
            if m:
                rotulo = versao if versao == "digital" else f"digitalização {versao}"
                linhas.append(
                    f"| {rotulo.replace('medio', 'média').replace('pesado', 'pesada')} "
                    f"| {m['documentos']} | {m['documentos_corretos']} "
                    f"| {m['aprovados_sem_revisao']} | {m['erros_silenciosos']} "
                    f"| {m['segundos_cpu_mediana']:.2f} s |"
                )
        linhas.append("")
    custo = r["custo_estimado_usd"]
    linhas += [
        "## Custo estimado",
        "",
        f"Com `{r['modelo']}`, sobre os textos e imagens reais deste conjunto: "
        f"US$ {custo['llm']:.4f} enviando tudo ao LLM e US$ {custo['combinado']:.4f} no modo "
        "combinado.",
        "",
    ]
    return "\n".join(linhas)


TINTA, PAPEL = "#1F1B17", "#F2E5D3"


def grafico(r: dict, destino: Path) -> None:
    """Acerto por campo só com regras: conjunto de desenvolvimento contra layout reservado."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    regras = r["modos"]["regras"]
    fig, eixo = plt.subplots(figsize=(9, 4.6), layout="constrained", facecolor=PAPEL)
    eixo.set_facecolor(PAPEL)
    series = [
        ("desenvolvimento", "Layouts A, B e C", TINTA, ""),
        ("teste", "Layout D (reservado)", PAPEL, "/////"),
    ]
    posicoes = range(len(CAMPOS))
    for n, (conjunto, rotulo, cor, trama) in enumerate(series):
        if conjunto not in regras:
            continue
        valores = [100 * regras[conjunto]["acerto_por_campo"][c] for c in CAMPOS]
        barras = eixo.barh(
            [p + (n - 0.5) * 0.38 for p in posicoes],
            valores,
            0.36,
            label=rotulo,
            facecolor=cor,
            edgecolor=TINTA,
            hatch=trama,
        )
        eixo.bar_label(barras, fmt="%.0f%%", padding=3, fontsize=9, color=TINTA)
    eixo.set_yticks(list(posicoes), [NOMES[c] for c in CAMPOS])
    eixo.invert_yaxis()
    eixo.set_xlim(0, 108)
    eixo.set_xticks([0, 25, 50, 75, 100], ["0%", "25%", "50%", "75%", "100%"])
    eixo.grid(axis="x", color="#D8C8B6", linewidth=0.8)
    eixo.set_axisbelow(True)
    eixo.spines[["top", "right", "left"]].set_visible(False)
    eixo.tick_params(length=0)
    eixo.set_title(
        "Acerto por campo só com regras (dados sintéticos)", loc="left", fontweight="bold"
    )
    fig.legend(loc="outside lower center", ncols=2, frameon=False)
    destino.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(destino, dpi=130)
    plt.close(fig)
