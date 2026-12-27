"""Fluxo completo: leitura, regras, LLM quando preciso, validação e decisão."""

import re
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .config import Config
from .isolamento import ErroLeitura
from .leitura import ler_pdf
from .llm import ClienteLLM, FalhaComUso, FalhaLLM, para_documento
from .modelos import CAMPOS, Documento, Leitura, Modo, Motivo, Palavra, RespostaLLM, Resultado, Uso
from .normalizacao import chave
from .regras import PAGAMENTOS, extrair
from .texto import montar_linhas, texto_simples
from .validacao import NOMES, validar, validar_confianca


def _compacto(texto: str) -> str:
    return re.sub(r"[^0-9a-z]", "", chave(texto))


def _localizar(trecho: str | None, palavras: list[Palavra]) -> float | None:
    """Confiança das palavras que contêm o trecho, ou None se ele não está no documento."""
    alvo = _compacto(trecho or "")
    if not alvo:
        return None
    partes = [_compacto(p.texto) for p in palavras]
    texto, limites = "", []
    for parte in partes:
        limites.append((len(texto), len(texto) + len(parte)))
        texto += parte
    inicios = {a for a, b in limites if b > a}
    fins = {b for a, b in limites if b > a}
    posicao = texto.find(alvo)
    while posicao >= 0:
        fim = posicao + len(alvo)
        # Exige começo ou fim de palavra: "10,00" não pode ser achado dentro de "110,00".
        if posicao in inicios or (fim in fins and not texto[posicao - 1].isdigit()):
            tocadas = [
                p.confianca
                for p, (a, b) in zip(palavras, limites, strict=True)
                if a < fim and b > posicao
            ]
            return min(tocadas)
        posicao = texto.find(alvo, posicao + 1)
    return None


def _conferir_origem(
    resposta: RespostaLLM, campos: list[str], palavras: list[Palavra]
) -> tuple[dict[str, float], list[Motivo]]:
    """Todo valor do LLM precisa existir no texto lido; senão, uma pessoa confere."""
    trechos = {
        "numero": [resposta.numero],
        "data_emissao": [resposta.data_emissao],
        "emissor_nome": [resposta.emissor_nome],
        "emissor_cnpj": [resposta.emissor_cnpj],
        "valor_total": [resposta.valor_total],
        "itens": [
            t for i in resposta.itens for t in (i.descricao, i.valor_unitario, i.valor_total) if t
        ],
    }
    confianca, motivos = {}, []
    texto = chave(" ".join(p.texto for p in palavras))
    for campo in campos:
        if campo == "forma_pagamento":
            padrao = dict(PAGAMENTOS)[resposta.forma_pagamento]
            achados = [100.0] if re.search(padrao, texto) else [None]
        elif campo in trechos:
            achados = [_localizar(t, palavras) for t in trechos[campo]]
        else:
            continue
        if None in achados:
            motivos.append(
                Motivo(
                    codigo="nao_localizado",
                    campo=campo,
                    mensagem=f"{NOMES[campo]}: o valor do LLM não aparece no texto lido.",
                )
            )
        else:
            confianca[campo] = min(achados)
    return confianca, motivos


def analisar(
    arquivo: str,
    leitura: Leitura,
    modo: Modo,
    config: Config,
    cliente: ClienteLLM | None = None,
) -> Resultado:
    """Transforma uma leitura em resultado. Não acessa o arquivo original."""
    inicio = time.perf_counter()
    linhas = montar_linhas(leitura)
    palavras = [p for linha in linhas for p in linha.palavras]
    documento, confianca, fontes = Documento(), {}, {}
    if modo is not Modo.LLM:
        extracao = extrair(linhas)
        documento, confianca = extracao.documento, extracao.confianca
        fontes = {c: "regras" for c in CAMPOS if getattr(documento, c)}

    extras: list[Motivo] = []
    uso = Uso()
    pendentes = {m.campo for m in validar(documento) if m.aciona_llm}
    if pendentes and modo is not Modo.REGRAS:
        try:
            if cliente is None:
                raise FalhaLLM("Defina ANTHROPIC_API_KEY para usar o LLM.")
            resposta, uso = cliente.extrair(arquivo, texto_simples(linhas), leitura.imagens)
            do_llm = para_documento(resposta)
            # O que as regras leram e validaram é mantido; o LLM só cobre os pendentes.
            trocados = [c for c in CAMPOS if c in pendentes and getattr(do_llm, c)]
            documento = documento.model_copy(update={c: getattr(do_llm, c) for c in trocados})
            fontes |= dict.fromkeys(trocados, "llm")
            novas, extras = _conferir_origem(resposta, trocados, palavras)
            confianca = {c: v for c, v in confianca.items() if c not in trocados} | novas
        except FalhaLLM as erro:
            if isinstance(erro, FalhaComUso):
                uso = erro.uso
            extras = [Motivo(codigo="llm_indisponivel", mensagem=str(erro))]

    motivos = validar(documento) + extras + validar_confianca(confianca, config.confianca_minima)
    return Resultado(
        arquivo=arquivo,
        modo=modo,
        situacao="revisao" if motivos else "aprovado",
        origem=leitura.origem,
        documento=documento,
        motivos=motivos,
        fontes=fontes,
        uso=uso,
        paginas=len(leitura.paginas),
        segundos=leitura.segundos + time.perf_counter() - inicio,
    )


def processar(
    caminho: Path,
    modo: Modo,
    config: Config,
    cliente: ClienteLLM | None = None,
    nome: str | None = None,
) -> Resultado:
    nome = nome or caminho.name
    try:
        leitura = ler_pdf(caminho, config)
    except ErroLeitura as erro:
        motivo = Motivo(codigo="arquivo_invalido", mensagem=str(erro))
        return Resultado(arquivo=nome, modo=modo, situacao="erro", motivos=[motivo])
    return analisar(nome, leitura, modo, config, cliente)


def processar_lote(
    caminhos: list[Path],
    modo: Modo,
    config: Config,
    cliente: ClienteLLM | None = None,
    ao_terminar: Callable[[Resultado], None] | None = None,
) -> Iterator[Resultado]:
    """Processa em paralelo e devolve na ordem recebida."""
    with ThreadPoolExecutor(config.trabalhadores) as grupo:
        tarefas = [grupo.submit(processar, c, modo, config, cliente) for c in caminhos]
        for tarefa in tarefas:
            resultado = tarefa.result()
            if ao_terminar:
                ao_terminar(resultado)
            yield resultado
