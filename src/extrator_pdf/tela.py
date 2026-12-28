"""Tela de revisão em Streamlit. Conversa somente com a API."""

from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

import httpx
import pandas as pd
import streamlit as st

from extrator_pdf.config import obter_config
from extrator_pdf.modelos import FormaPagamento, TipoDocumento
from extrator_pdf.normalizacao import ler_cnpj, ler_data, ler_valor

TIPOS = {
    TipoDocumento.NOTA_FISCAL: "Nota fiscal",
    TipoDocumento.NOTA_SERVICO: "Nota de serviço",
    TipoDocumento.RECIBO: "Recibo",
    TipoDocumento.COMPROVANTE: "Comprovante de pagamento",
}
PAGAMENTOS = {
    FormaPagamento.PIX: "PIX",
    FormaPagamento.BOLETO: "Boleto",
    FormaPagamento.CREDITO: "Cartão de crédito",
    FormaPagamento.DEBITO: "Cartão de débito",
    FormaPagamento.DINHEIRO: "Dinheiro",
    FormaPagamento.TRANSFERENCIA: "Transferência",
}
SITUACOES = {
    "revisao": "Para revisar",
    "aprovado": "Aprovados",
    "revisado": "Revisados",
    "erro": "Com erro",
}
ESTILO = Path(__file__).with_name("estilo.css").read_text(encoding="utf-8")
CABECALHO = """
<div class="bu-topo">
  <span class="bu-logo" aria-hidden="true">E</span>
  <h1>Revisão de documentos</h1>
  <span class="bu-regua" aria-hidden="true"></span>
</div>
"""
FONTES = {"regras": "regras", "llm": "LLM", "pessoa": "revisão humana"}


def api(metodo: str, caminho: str, **opcoes) -> httpx.Response:
    config = obter_config()
    cabecalhos = {}
    if config.token_api:
        cabecalhos["Authorization"] = f"Bearer {config.token_api.get_secret_value()}"
    try:
        resposta = httpx.request(
            metodo, config.url_api + caminho, headers=cabecalhos, timeout=1800, **opcoes
        )
    except httpx.HTTPError:
        st.error("A API não respondeu. Inicie com `extrator api` e recarregue a página.")
        st.stop()
    if resposta.is_error:
        try:
            detalhe = resposta.json()["detail"]
        except (ValueError, KeyError, TypeError):
            detalhe = f"erro HTTP {resposta.status_code}"
        st.error(detalhe if isinstance(detalhe, str) else "A API recusou os dados enviados.")
        st.stop()
    return resposta


@st.cache_data(max_entries=50, show_spinner=False)
def imagem(id_: str, numero: int) -> bytes:
    return api("GET", f"/documentos/{id_}/paginas/{numero}").content


def formatar(valor) -> str:
    if valor in (None, ""):
        return ""
    numero = Decimal(str(valor))
    # Mostra ao menos duas casas, sem esconder as demais: salvar não pode arredondar.
    casas = max(2, -numero.normalize().as_tuple().exponent)
    return f"{numero:,.{casas}f}".replace(",", "_").replace(".", ",").replace("_", ".")


def numero_ou_erro(texto, rotulo: str, erros: list[str]) -> str | None:
    texto = str(texto).strip() if texto is not None and not pd.isna(texto) else ""
    if not texto:
        return None
    valor = ler_valor(texto)
    if valor is None:
        try:
            valor = Decimal(texto)
        except InvalidOperation:
            erros.append(f"{rotulo}: “{texto}” não é um valor. Use o formato 1.234,56.")
            return None
    return str(valor)


def barra_lateral() -> None:
    saude = api("GET", "/saude").json()
    with st.sidebar:
        st.header("Enviar PDFs")
        enviados = st.file_uploader(
            "Notas e comprovantes",
            type="pdf",
            accept_multiple_files=True,
            key=f"envio-{st.session_state.setdefault('envio', 0)}",
        )
        usar_llm = st.toggle(
            "Usar LLM nos casos que as regras não resolvem",
            value=saude["llm_disponivel"],
            disabled=not saude["llm_disponivel"],
            help=None if saude["llm_disponivel"] else "Defina ANTHROPIC_API_KEY na API.",
        )
        if st.button("Processar", type="primary", disabled=not enviados, width="stretch"):
            with st.spinner(f"Processando {len(enviados)} arquivo(s)..."):
                arquivos = [
                    ("arquivos", (a.name, a.getvalue(), "application/pdf")) for a in enviados
                ]
                api(
                    "POST",
                    "/documentos",
                    files=arquivos,
                    params={"modo": "combinado" if usar_llm else "regras"},
                )
            st.session_state.envio += 1
            st.rerun()

        st.header("Exportar")
        todos = st.checkbox("Incluir documentos ainda não revisados")
        for rotulo, formato, tabela, nome in (
            ("Excel", "xlsx", "documentos", "extracao.xlsx"),
            ("CSV de documentos", "csv", "documentos", "documentos.csv"),
            ("CSV de itens", "csv", "itens", "itens.csv"),
            ("JSON", "json", "documentos", "extracao.json"),
        ):
            parametros = {"formato": formato, "tabela": tabela, "somente_prontos": not todos}
            st.download_button(
                rotulo, api("GET", "/exportar", params=parametros).content, nome, width="stretch"
            )


def formulario(registro: dict) -> None:
    resultado, id_ = registro["resultado"], registro["id"]
    doc = resultado["documento"]
    pendentes = {m["campo"] for m in resultado["motivos"]}

    def rotulo(texto: str, campo: str) -> str:
        return f"**{texto} — conferir**" if campo in pendentes else texto

    with st.form(f"form-{id_}"):
        a, b = st.columns(2)
        tipos, formas = [None, *TIPOS], [None, *PAGAMENTOS]
        tipo = a.selectbox(
            rotulo("Tipo", "tipo"),
            tipos,
            tipos.index(doc["tipo"]),
            format_func=lambda t: TIPOS.get(t, "Não informado"),
        )
        numero = b.text_input(rotulo("Número", "numero"), doc["numero"] or "")
        emissao = date.fromisoformat(doc["data_emissao"]) if doc["data_emissao"] else None
        data = a.text_input(
            rotulo("Data de emissão", "data_emissao"),
            f"{emissao:%d/%m/%Y}" if emissao else "",
            placeholder="dd/mm/aaaa",
        )
        cnpj = b.text_input(rotulo("CNPJ do emissor", "emissor_cnpj"), doc["emissor_cnpj"] or "")
        nome = st.text_input(rotulo("Nome do emissor", "emissor_nome"), doc["emissor_nome"] or "")
        st.markdown(rotulo("Itens", "itens"))
        tabela = pd.DataFrame(
            [
                [
                    i["descricao"] or "",
                    f"{Decimal(i['quantidade']).normalize():f}".replace(".", ",")
                    if i["quantidade"]
                    else "",
                    formatar(i["valor_unitario"]),
                    formatar(i["valor_total"]),
                ]
                for i in doc["itens"]
            ],
            columns=["Descrição", "Qtd.", "Unitário", "Total"],
            dtype="string",
        )
        largura = {"Descrição": st.column_config.TextColumn(width=180)} | {
            c: st.column_config.TextColumn(width=w)
            for c, w in (("Qtd.", 72), ("Unitário", 100), ("Total", 88))
        }
        tabela = st.data_editor(
            tabela,
            num_rows="dynamic",
            hide_index=True,
            width="stretch",
            column_config=largura,
            key=f"itens-{id_}",
        )
        a, b = st.columns(2)
        total = a.text_input(rotulo("Valor total", "valor_total"), formatar(doc["valor_total"]))
        forma = b.selectbox(
            rotulo("Forma de pagamento", "forma_pagamento"),
            formas,
            formas.index(doc["forma_pagamento"]),
            format_func=lambda f: PAGAMENTOS.get(f, "Não informada"),
        )
        confirmar = st.checkbox("Salvar mesmo que alguma validação falhe")
        salvar = st.form_submit_button("Salvar revisão", type="primary")
    if not salvar:
        return

    erros: list[str] = []
    itens = []
    for n, linha in enumerate(tabela.itertuples(index=False), start=1):
        descricao = "" if pd.isna(linha[0]) else str(linha[0]).strip()
        valores = [numero_ou_erro(v, f"Item {n}", erros) for v in linha[1:]]
        if descricao or any(v is not None for v in valores):
            itens.append(
                dict(
                    zip(
                        ("descricao", "quantidade", "valor_unitario", "valor_total"),
                        (descricao or None, *valores),
                        strict=True,
                    )
                )
            )
    lida = ler_data(data)
    if data.strip() and not lida:
        erros.append("Data de emissão: use o formato dd/mm/aaaa.")
    lido = ler_cnpj(cnpj)
    if cnpj.strip() and not lido:
        erros.append("CNPJ do emissor: são 14 caracteres.")
    novo = {
        "tipo": tipo, "numero": numero.strip() or None,
        "data_emissao": lida.isoformat() if lida else None,
        "emissor_nome": nome.strip() or None, "emissor_cnpj": lido, "itens": itens,
        "valor_total": numero_ou_erro(total, "Valor total", erros), "forma_pagamento": forma,
    }  # fmt: skip
    if erros:
        st.error("\n\n".join(erros))
        return
    corpo = {"documento": novo, "confirmar_pendencias": confirmar}
    resposta = api("PUT", f"/documentos/{id_}/revisao", json=corpo).json()
    if resposta["salvo"]:
        st.session_state.aviso = f"{resultado['arquivo']} revisado."
        st.rerun()
    mensagens = dict.fromkeys(m["mensagem"] for m in resposta["motivos"])
    st.error("Ainda não foi salvo:\n\n" + "\n".join(f"- {m}" for m in mensagens))


def main() -> None:
    st.set_page_config("Revisão de documentos", ":material/fact_check:", layout="wide")
    st.html(f"<style>{ESTILO}</style>")
    st.html(CABECALHO)
    if aviso := st.session_state.pop("aviso", None):
        st.toast(aviso, icon=":material/check_circle:")
    barra_lateral()

    registros = api("GET", "/documentos").json()
    if not registros:
        st.info("Nenhum documento ainda. Envie PDFs pela barra lateral.")
        return
    quantos = {s: sum(r["resultado"]["situacao"] == s for r in registros) for s in SITUACOES}
    situacao = st.segmented_control(
        "Situação",
        list(SITUACOES),
        default="revisao",
        required=True,
        format_func=lambda s: f"{SITUACOES[s]} ({quantos[s]})",
        label_visibility="collapsed",
    )
    visiveis = {r["id"]: r for r in registros if r["resultado"]["situacao"] == situacao}
    if not visiveis:
        st.success("Nada por aqui.")
        return
    id_ = st.selectbox(
        "Documento", list(visiveis), format_func=lambda i: visiveis[i]["resultado"]["arquivo"]
    )
    registro = visiveis[id_]
    resultado = registro["resultado"]
    motivos = "\n".join(
        f"- {m}" for m in dict.fromkeys(m["mensagem"] for m in resultado["motivos"])
    )

    if situacao == "erro":
        st.error(motivos)
    else:
        esquerda, direita = st.columns([10, 11], gap="medium")
        with esquerda:
            pagina = 1
            if registro["paginas"] > 1:
                pagina = st.number_input("Página", 1, registro["paginas"])
            st.image(imagem(id_, pagina), width="stretch")
        with direita:
            if motivos:
                st.warning(f"**Por que revisar**\n\n{motivos}")
            fontes = sorted({FONTES[f] for f in resultado["fontes"].values()})
            origem = {"digital": "texto do PDF", "ocr": "OCR"}.get(
                resultado["origem"], "texto e OCR"
            )
            st.caption(f"Leitura: {origem}. Campos preenchidos por: {', '.join(fontes) or '—'}.")
            formulario(registro)
    if st.button("Apagar documento", icon=":material/delete:"):
        api("DELETE", f"/documentos/{id_}")
        st.rerun()


main()
