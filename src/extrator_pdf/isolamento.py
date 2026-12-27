"""Executa a leitura de PDFs em um processo filho descartável.

Um PDF malicioso ou corrompido pode travar, derrubar ou esgotar a memória do interpretador
nativo. O filho tem limite de memória, tempo e diretório temporário próprio, apagado ao fim
mesmo quando o processo precisa ser encerrado à força.
"""

import contextlib
import multiprocessing as mp
import os
import resource
import signal
import tempfile
import threading
from collections.abc import Callable
from typing import Any

# Teto de leituras simultâneas no processo todo, somando requisições diferentes da API.
_VAGAS = threading.BoundedSemaphore(4)


class ErroLeitura(Exception):
    """Falha esperada ao ler um arquivo, com mensagem segura para mostrar ao usuário."""


def _contexto():
    ctx = mp.get_context("forkserver")
    ctx.set_forkserver_preload(["extrator_pdf.leitura"])
    return ctx


def _filho(canal, funcao, args, memoria_mb: int, tmp: str) -> None:
    os.setsid()  # permite encerrar também o Tesseract, que roda como neto
    os.environ["TMPDIR"] = tempfile.tempdir = tmp
    os.environ["OMP_THREAD_LIMIT"] = "1"
    limite = memoria_mb * 1024 * 1024
    resource.setrlimit(resource.RLIMIT_AS, (limite, limite))
    try:
        resposta = (True, funcao(*args))
    except ErroLeitura as erro:
        resposta = (False, str(erro))
    except MemoryError:
        resposta = (False, "O arquivo exige memória demais para ser processado.")
    except Exception as erro:
        resposta = (False, f"Falha inesperada na leitura ({type(erro).__name__}).")
    # O pai pode ter desistido por tempo; não há mais a quem responder.
    with contextlib.suppress(BrokenPipeError):
        canal.send(resposta)


def executar_isolado(funcao: Callable, *args: Any, tempo_s: float, memoria_mb: int) -> Any:
    ctx = _contexto()
    recebe, envia = ctx.Pipe(duplex=False)
    pasta = tempfile.TemporaryDirectory(prefix="extrator-", ignore_cleanup_errors=True)
    with _VAGAS, pasta as tmp:
        processo = ctx.Process(target=_filho, args=(envia, funcao, args, memoria_mb, tmp))
        processo.start()
        envia.close()
        try:
            if not recebe.poll(tempo_s):
                raise ErroLeitura(f"A leitura passou do limite de {tempo_s:g} segundos.")
            ok, valor = recebe.recv()
        except EOFError:
            raise ErroLeitura("O leitor de PDF foi interrompido por este arquivo.") from None
        finally:
            if processo.is_alive():
                processo.join(0.2)
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(processo.pid, signal.SIGKILL)
            processo.join(5)
            recebe.close()
    if not ok:
        raise ErroLeitura(valor)
    return valor
