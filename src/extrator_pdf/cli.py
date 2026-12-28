"""Linha de comando: gerar, processar, avaliar, api e tela."""

import argparse
import os
import sys
from pathlib import Path

from . import __version__
from .config import Config, obter_config


def _pdfs(entradas: list[Path]) -> list[Path]:
    caminhos: list[Path] = []
    for entrada in entradas:
        if entrada.is_dir():
            caminhos += sorted(p for p in entrada.iterdir() if p.suffix.lower() == ".pdf")
        elif entrada.exists():
            caminhos.append(entrada)
        else:
            raise SystemExit(f"Não encontrei: {entrada}")
    if not caminhos:
        raise SystemExit("Nenhum PDF encontrado.")
    return caminhos


def _gerar(args, config: Config) -> int:
    from .gerador.conjunto import gerar_conjunto

    fichas = gerar_conjunto(args.saida, args.por_layout, args.semente)
    print(
        f"{len(fichas)} documentos fictícios em {args.saida}/pdf, gabaritos em "
        f"{args.saida}/gabarito."
    )
    return 0


def _processar(args, config: Config) -> int:
    from .exportacao import para_csv, para_excel, para_json
    from .llm import ClienteClaude
    from .modelos import Modo
    from .orcamento import Orcamento
    from .pipeline import processar_lote

    modo = Modo(args.modo) if args.modo else (Modo.COMBINADO if config.tem_chave else Modo.REGRAS)
    cliente = None
    if modo is not Modo.REGRAS:
        if not config.tem_chave:
            raise SystemExit("Defina ANTHROPIC_API_KEY ou use --modo regras.")
        cliente = ClienteClaude(config, Orcamento(config.arquivo_gastos, config.limite_usd))

    def mostrar(r):
        motivos = "; ".join(dict.fromkeys(m.mensagem for m in r.motivos))
        print(f"{r.situacao:<9} {r.arquivo}{'  ' + motivos if motivos else ''}")

    resultados = list(processar_lote(_pdfs(args.entradas), modo, config, cliente, mostrar))
    args.saida.mkdir(parents=True, exist_ok=True)
    for nome, corpo in {
        "documentos.csv": para_csv(resultados),
        "itens.csv": para_csv(resultados, "itens"),
        "extracao.xlsx": para_excel(resultados),
        "extracao.json": para_json(resultados),
    }.items():
        (args.saida / nome).write_bytes(corpo)
    contagem = {
        s: sum(r.situacao == s for r in resultados) for s in ("aprovado", "revisao", "erro")
    }
    print(
        f"\n{contagem['aprovado']} aprovados, {contagem['revisao']} para revisão, "
        f"{contagem['erro']} com erro. Arquivos em {args.saida}."
    )
    custo = sum(r.uso.custo_usd for r in resultados)
    if custo:
        print(f"Custo do LLM: US$ {custo:.4f}")
    return 1 if contagem["erro"] else 0


def _avaliar(args, config: Config) -> int:
    import json

    from .avaliacao import avaliar, grafico, relatorio

    if args.real and not config.tem_chave:
        raise SystemExit("Defina ANTHROPIC_API_KEY para a avaliação real.")
    try:
        resultado = avaliar(args.dados, config, args.real)
    except (FileNotFoundError, ValueError) as erro:
        raise SystemExit(str(erro)) from None
    args.saida.mkdir(parents=True, exist_ok=True)
    texto = relatorio(resultado)
    (args.saida / "avaliacao.json").write_text(
        json.dumps(resultado, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (args.saida / "avaliacao.md").write_text(texto, encoding="utf-8")
    grafico(resultado, args.saida / "acerto-por-campo.png")
    print("\n" + texto)
    return 0


def _api(args, config: Config) -> int:
    import uvicorn

    uvicorn.run(
        "extrator_pdf.api:criar_app",
        factory=True,
        host=args.host,
        port=args.porta or config.porta_api,
    )
    return 0


# Paleta e fontes do estilo Buril. O restante do visual está em estilo.css.
TEMA = {
    "base": "light",
    "primaryColor": "#1F1B17",
    "backgroundColor": "#E7D6C2",
    "secondaryBackgroundColor": "#FAF2E6",
    "textColor": "#1F1B17",
    "linkColor": "#3A3128",
    "borderColor": "#1F1B17",
    "showWidgetBorder": "true",
    "baseRadius": "none",
    "font": "Spectral, Georgia, serif",
    "headingFont": "'IM Fell English', Georgia, serif",
    "dataframeBorderColor": "#B2A595",
    "dataframeHeaderBackgroundColor": "#D8C8B6",
    "sidebar.backgroundColor": "#F2E5D3",
}


def _tela(args, config: Config) -> int:
    tela = Path(__file__).with_name("tela.py")
    os.execv(sys.executable, [
        sys.executable, "-m", "streamlit", "run", str(tela),
        "--server.address", args.host, "--server.port", str(args.porta or config.porta_tela),
        "--server.headless", "true", "--browser.gatherUsageStats", "false",
        "--client.toolbarMode", "minimal", "--server.enableStaticServing", "true",
        *(f"--theme.{opcao}={valor}" for opcao, valor in TEMA.items()),
        "--server.maxUploadSize", str(max(1, int(config.max_mb))),
    ])  # fmt: skip


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="extrator", description="Extrai dados de notas em PDF.")
    parser.add_argument("--version", action="version", version=__version__)
    comandos = parser.add_subparsers(required=True, metavar="comando")

    p = comandos.add_parser("gerar", help="cria os documentos fictícios e os gabaritos")
    p.add_argument("--saida", type=Path, default=Path("data/conjunto"))
    p.add_argument("--por-layout", type=int, default=24)
    p.add_argument("--semente", type=int, default=2026)
    p.set_defaults(funcao=_gerar)

    p = comandos.add_parser("processar", help="extrai um lote e exporta CSV, Excel e JSON")
    p.add_argument("entradas", type=Path, nargs="+", help="PDFs ou pastas")
    p.add_argument("--saida", type=Path, default=Path("data/saida"))
    p.add_argument(
        "--modo",
        choices=["regras", "llm", "combinado"],
        help="padrão: combinado com chave de API, regras sem chave",
    )
    p.set_defaults(funcao=_processar)

    p = comandos.add_parser("avaliar", help="compara as abordagens com o gabarito")
    p.add_argument("--dados", type=Path, default=Path("data/conjunto"))
    p.add_argument("--saida", type=Path, default=Path("data/avaliacao"))
    p.add_argument("--real", action="store_true", help="usa a API paga da Claude")
    p.set_defaults(funcao=_avaliar)

    for nome, funcao, ajuda in (
        ("api", _api, "inicia a API HTTP"),
        ("tela", _tela, "inicia a tela de revisão (precisa da API)"),
    ):
        p = comandos.add_parser(nome, help=ajuda)
        p.add_argument("--host", default="127.0.0.1")
        p.add_argument("--porta", type=int)
        p.set_defaults(funcao=funcao)

    args = parser.parse_args(argv)
    return args.funcao(args, obter_config())


if __name__ == "__main__":
    sys.exit(main())
