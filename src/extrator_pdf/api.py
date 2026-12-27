"""API HTTP para envio em lote, revisão e exportação."""

import asyncio
import re
import secrets
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, File, HTTPException, Query, Request, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import __version__
from .armazenamento import Armazenamento, Registro
from .config import Config, obter_config
from .exportacao import para_csv, para_excel, para_json
from .isolamento import ErroLeitura
from .leitura import renderizar_pagina
from .llm import ClienteClaude
from .modelos import Documento, Modo, Motivo, Resultado
from .orcamento import Orcamento
from .pipeline import processar_lote
from .validacao import validar

ID = re.compile(r"[0-9a-f]{32}")
FORMATOS = {
    "csv": "text/csv; charset=utf-8",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "json": "application/json",
}


class Revisao(BaseModel):
    documento: Documento
    # Aceita um documento que ainda viola uma regra, por decisão de quem revisou.
    confirmar_pendencias: bool = False


class RespostaRevisao(BaseModel):
    salvo: bool
    motivos: list[Motivo]


class LimiteDeCorpo:
    """Interrompe envios grandes durante a recepção, antes de ocuparem o disco."""

    def __init__(self, app, limite: int):
        self.app, self.limite = app, limite

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        recebido = 0

        async def contar():
            nonlocal recebido
            mensagem = await receive()
            recebido += len(mensagem.get("body", b""))
            if recebido > self.limite:
                raise HTTPException(413, "O envio passa do tamanho total permitido.")
            return mensagem

        declarado = dict(scope["headers"]).get(b"content-length", b"0")
        if declarado.isdigit() and int(declarado) > self.limite:
            resposta = Response("O envio passa do tamanho total permitido.", 413)
            return await resposta(scope, receive, send)
        return await self.app(scope, contar, send)


def nome_seguro(nome: str | None) -> str:
    base = re.split(r"[\\/]", nome or "")[-1]
    return "".join(c for c in base if c.isprintable())[:120] or "documento.pdf"


def criar_app(config: Config | None = None, cliente=None) -> FastAPI:
    config = config or obter_config()
    dados = Armazenamento(config.dir_dados)
    if cliente is None and config.tem_chave:
        orcamento = Orcamento(config.arquivo_gastos, config.limite_usd)
        cliente = ClienteClaude(config, orcamento)

    @asynccontextmanager
    async def ciclo(_: FastAPI):
        async def expurgar_sempre():
            while True:
                await run_in_threadpool(dados.expurgar, config.retencao_horas)
                await asyncio.sleep(3600)

        tarefa = asyncio.create_task(expurgar_sempre())
        yield
        tarefa.cancel()

    def autorizar(request: Request) -> None:
        # Navegadores enviam Origin em POST entre sites: outra página não pode usar esta API.
        origem = request.headers.get("origin")
        if origem and origem.split("://")[-1] != request.headers.get("host"):
            raise HTTPException(403, "Origem não permitida.")
        if config.token_api:
            esperado = f"Bearer {config.token_api.get_secret_value()}"
            enviado = request.headers.get("authorization", "")
            if not secrets.compare_digest(enviado.encode(), esperado.encode()):
                raise HTTPException(401, "Token ausente ou inválido.")

    app = FastAPI(title="extrator-pdf", version=__version__, lifespan=ciclo)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=config.hosts_permitidos)
    limite = int((config.max_mb * config.max_arquivos + 1) * 1024 * 1024)
    app.add_middleware(LimiteDeCorpo, limite=limite)
    protegido = [Depends(autorizar)]

    def buscar(id_: str) -> Registro:
        registro = dados.obter(id_) if ID.fullmatch(id_) else None
        if registro is None:
            raise HTTPException(404, "Documento não encontrado.")
        return registro

    @app.get("/saude")
    def saude() -> dict:
        return {"situacao": "ok", "versao": __version__, "llm_disponivel": cliente is not None}

    @app.post("/documentos", status_code=201, dependencies=protegido)
    def enviar(
        arquivos: Annotated[list[UploadFile], File()],
        modo: Annotated[Modo | None, Query()] = None,
    ) -> list[Registro]:
        if len(arquivos) > config.max_arquivos:
            raise HTTPException(413, f"Envie no máximo {config.max_arquivos} arquivos por vez.")
        modo = modo or (Modo.COMBINADO if cliente else Modo.REGRAS)
        if modo is not Modo.REGRAS and cliente is None:
            raise HTTPException(400, "Defina ANTHROPIC_API_KEY para usar o LLM.")
        dados.expurgar(config.retencao_horas)
        maximo = int(config.max_mb * 1024 * 1024)
        with tempfile.TemporaryDirectory(dir=config.dir_dados, prefix="envio-") as tmp:
            caminhos = []
            for n, arquivo in enumerate(arquivos):
                caminho = Path(tmp) / f"{n}.pdf"
                # Um byte a mais basta para a leitura recusar o arquivo pelo tamanho.
                caminho.write_bytes(arquivo.file.read(maximo + 1))
                caminhos.append(caminho)
            registros = []
            lote = processar_lote(caminhos, modo, config, cliente)
            for arquivo, caminho, resultado in zip(arquivos, caminhos, lote, strict=True):
                resultado.arquivo = nome_seguro(arquivo.filename)
                registros.append(dados.salvar(resultado, caminho, resultado.paginas))
        return registros

    @app.get("/documentos", dependencies=protegido)
    def listar(
        situacao: Literal["aprovado", "revisao", "revisado", "erro"] | None = None,
    ) -> list[Registro]:
        return dados.listar(situacao)

    @app.get("/documentos/{id_}", dependencies=protegido)
    def detalhar(id_: str) -> Registro:
        return buscar(id_)

    @app.get("/documentos/{id_}/paginas/{numero}", dependencies=protegido)
    def pagina(id_: str, numero: int) -> Response:
        registro = buscar(id_)
        if not 1 <= numero <= registro.paginas:
            raise HTTPException(404, "Página não encontrada.")
        try:
            imagem = renderizar_pagina(dados.caminho_pdf(id_), numero, config)
        except ErroLeitura as erro:
            raise HTTPException(422, str(erro)) from None
        return Response(imagem, media_type="image/png", headers={"Cache-Control": "no-store"})

    @app.put("/documentos/{id_}/revisao", dependencies=protegido)
    def revisar(id_: str, revisao: Revisao) -> RespostaRevisao:
        registro = buscar(id_)
        if registro.resultado.situacao == "erro":
            raise HTTPException(409, "Este arquivo não pôde ser lido e não tem o que revisar.")
        motivos = validar(revisao.documento)
        if motivos and not revisao.confirmar_pendencias:
            return RespostaRevisao(salvo=False, motivos=motivos)
        novo: Resultado = registro.resultado.model_copy(
            update={
                "documento": revisao.documento,
                "situacao": "revisado",
                "motivos": motivos,
                "fontes": {
                    campo: fonte
                    if getattr(registro.original, campo) == getattr(revisao.documento, campo)
                    else "pessoa"
                    for campo in Documento.model_fields
                    if (fonte := registro.resultado.fontes.get(campo, "pessoa"))
                    and getattr(revisao.documento, campo)
                },
            }
        )
        dados.atualizar(id_, novo)
        return RespostaRevisao(salvo=True, motivos=motivos)

    @app.delete("/documentos/{id_}", status_code=204, dependencies=protegido)
    def apagar(id_: str) -> None:
        buscar(id_)
        dados.apagar(id_)

    @app.get("/exportar", dependencies=protegido)
    def exportar(
        formato: Literal["csv", "xlsx", "json"] = "csv",
        tabela: Literal["documentos", "itens"] = "documentos",
        somente_prontos: bool = True,
    ) -> Response:
        """Por padrão, exporta só o que foi aprovado pelas regras ou por uma pessoa."""
        prontos = {"aprovado", "revisado"}
        resultados = [
            r.resultado
            for r in dados.listar()
            if not somente_prontos or r.resultado.situacao in prontos
        ]
        if formato == "csv":
            corpo = para_csv(resultados, tabela)
        else:
            corpo = para_excel(resultados) if formato == "xlsx" else para_json(resultados)
        nome = f"{tabela}.csv" if formato == "csv" else f"extracao.{formato}"
        cabecalho = {"Content-Disposition": f'attachment; filename="{nome}"'}
        return Response(corpo, media_type=FORMATOS[formato], headers=cabecalho)

    return app
