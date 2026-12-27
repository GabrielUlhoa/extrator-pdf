"""Fluxo completo: leitura, regras, LLM quando preciso, validação e decisão."""

import logging
import re
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from pydantic import ValidationError

from .config import Config
from .isolamento import ErroLeitura
from .leitura import ler_pdf
from .llm import ClienteLLM, FalhaComUso, FalhaLLM, para_documento
from .modelos import (
    CAMPOS,
    Documento,
    ItemLLM,
    Leitura,
    Modo,
    Motivo,
    Palavra,
    RespostaLLM,
    Resultado,
    Uso,
)
from .normalizacao import RE_VALOR, chave, ler_valor
from .regras import PAGAMENTOS, ROTULO_PAGAMENTO, TIPOS, extrair, papeis_do_trecho
from .texto import Linha, montar_linhas, texto_simples
from .validacao import NOMES, validar, validar_confianca

registro = logging.getLogger(__name__)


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


def _quantidade_impressa(item: ItemLLM, linhas: list[Linha]) -> bool:
    """A quantidade precisa estar, como número isolado, junto ao valor total do item."""
    alvo = ler_valor(item.quantidade)
    for i, linha in enumerate(linhas):
        if not item.valor_total or _localizar(item.valor_total, linha.palavras) is None:
            continue
        for perto in linhas[max(0, i - 1) : i + 1]:
            sem_valores = RE_VALOR.sub(" ", perto.texto)
            if item.descricao:
                sem_valores = sem_valores.replace(item.descricao, " ")
            for numero in re.findall(r"(?<![\w.,])\d+(?:[.,]\d+)?(?=[xX×]?(?:\s|$))", sem_valores):
                if ler_valor(numero) == alvo:
                    return True
    return False


def _pagamento_impresso(resposta: RespostaLLM, linhas: list[Linha]) -> bool:
    """A forma de pagamento só vale perto do próprio rótulo, não em qualquer frase."""
    padrao = dict(PAGAMENTOS)[resposta.forma_pagamento]
    return any(
        re.search(ROTULO_PAGAMENTO, linha.busca)
        and any(re.search(padrao, perto.busca) for perto in linhas[i : i + 3])
        for i, linha in enumerate(linhas)
    )


def _conferir_origem(
    resposta: RespostaLLM, campos: list[str], linhas: list[Linha]
) -> tuple[dict[str, float], list[Motivo]]:
    """Todo valor do LLM precisa estar impresso no lugar certo; senão, uma pessoa confere."""
    palavras = [p for linha in linhas for p in linha.palavras]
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

    def duvida(codigo: str, campo: str, texto: str) -> None:
        motivos.append(Motivo(codigo=codigo, campo=campo, mensagem=f"{NOMES[campo]}: {texto}"))

    for campo in campos:
        if campo == "forma_pagamento":
            achados = [100.0 if _pagamento_impresso(resposta, linhas) else None]
        elif campo == "tipo":
            impresso = any(re.search(dict(TIPOS)[resposta.tipo], li.busca) for li in linhas)
            achados = [100.0 if impresso else None]
        else:
            achados = [_localizar(t, palavras) for t in trechos[campo]]
        if campo == "itens" and not all(_quantidade_impressa(i, linhas) for i in resposta.itens):
            achados.append(None)
        if campo in ("emissor_nome", "emissor_cnpj") and papeis_do_trecho(
            linhas, trechos[campo][0]
        ) == {"cliente"}:
            duvida("dado_do_cliente", campo, "o valor do LLM parece ser do cliente.")
        if None in achados:
            duvida("nao_localizado", campo, "o valor do LLM não foi confirmado no texto lido.")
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
    inicio, inicio_cpu = time.perf_counter(), time.thread_time()
    linhas = montar_linhas(leitura)
    documento, confianca, fontes = Documento(), {}, {}
    avisos: list[Motivo] = []
    if modo is not Modo.LLM:
        try:
            extracao = extrair(linhas)
        except ValidationError:
            texto = "O documento tem textos ou números fora dos limites aceitos."
            avisos = [Motivo(codigo="fora_dos_limites", mensagem=texto)]
        else:
            documento, confianca = extracao.documento, extracao.confianca
            fontes = {c: "regras" for c in CAMPOS if getattr(documento, c)}
            avisos = [
                Motivo(codigo="ambiguo", campo=c, mensagem=f"{NOMES[c]}: {texto}")
                for c, texto in extracao.avisos
            ]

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
            novas, extras = _conferir_origem(resposta, trocados, linhas)
            confianca = {c: v for c, v in confianca.items() if c not in trocados} | novas
        except FalhaLLM as erro:
            if isinstance(erro, FalhaComUso):
                uso = erro.uso
            extras = [Motivo(codigo="llm_indisponivel", mensagem=str(erro))]

    motivos = validar(documento) + avisos + extras
    motivos += validar_confianca(confianca, config.confianca_minima)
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
        segundos_cpu=leitura.segundos_cpu + time.thread_time() - inicio_cpu,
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
    try:
        return analisar(nome, leitura, modo, config, cliente)
    except Exception:
        # Um documento inesperado não pode interromper o restante do lote.
        registro.exception("Falha ao analisar um documento")
        motivo = Motivo(codigo="falha_interna", mensagem="Falha inesperada ao analisar o texto.")
        return Resultado(arquivo=nome, modo=modo, situacao="erro", motivos=[motivo])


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
