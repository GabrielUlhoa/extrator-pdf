import os
import time

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from extrator_pdf.api import criar_app, nome_seguro


@pytest.fixture
def api(config):
    with TestClient(criar_app(config), base_url="http://127.0.0.1") as cliente:
        yield cliente


def enviar(api, *arquivos, **opcoes):
    partes = [("arquivos", (nome, dados, "application/pdf")) for nome, dados in arquivos]
    return api.post("/documentos", files=partes, **opcoes)


def test_fluxo_de_revisao(api, amostra, config):
    pdf, gabarito = amostra("d_01_digital")
    resposta = enviar(api, ("nota.pdf", pdf.read_bytes()), ("ruim.pdf", b"lixo"))
    assert resposta.status_code == 201
    nota, ruim = resposta.json()
    assert (nota["resultado"]["situacao"], ruim["resultado"]["situacao"]) == ("revisao", "erro")
    url = f"/documentos/{nota['id']}"
    assert api.get(f"{url}/paginas/1").content.startswith(b"\x89PNG")
    assert api.get(f"{url}/paginas/2").status_code == 404
    assert api.get("/exportar?formato=json").json() == []

    corpo = gabarito.model_dump(mode="json")
    errado = corpo | {"valor_total": "1.00"}
    recusa = api.put(f"{url}/revisao", json={"documento": errado}).json()
    assert not recusa["salvo"]
    assert {m["codigo"] for m in recusa["motivos"]} == {"soma_diverge"}
    assert api.get(url).json()["resultado"]["situacao"] == "revisao"

    assert api.put(f"{url}/revisao", json={"documento": corpo}).json()["salvo"]
    revisado = api.get(url).json()
    assert revisado["resultado"]["situacao"] == "revisado"
    assert "pessoa" in revisado["resultado"]["fontes"].values()
    assert revisado["original"] == nota["resultado"]["documento"]
    assert len(api.get("/exportar?formato=json").json()) == 1

    assert api.delete(url).status_code == 204
    assert api.get(url).status_code == 404
    assert list((config.dir_dados / "pdfs").iterdir()) == []
    assert list(config.dir_dados.glob("envio-*")) == []


def test_revisao_com_pendencia_exige_confirmacao(api, amostra):
    id_ = enviar(api, ("n.pdf", amostra("a_01_digital")[0].read_bytes())).json()[0]["id"]
    corpo = {"documento": {"numero": "1"}, "confirmar_pendencias": True}
    resposta = api.put(f"/documentos/{id_}/revisao", json=corpo).json()
    assert resposta["salvo"] and resposta["motivos"]


def test_exportacoes(api, amostra):
    enviar(api, ("n.pdf", amostra("a_01_digital")[0].read_bytes()))
    for formato in ("csv", "xlsx", "json"):
        resposta = api.get("/exportar", params={"formato": formato})
        assert resposta.status_code == 200
        assert "attachment" in resposta.headers["content-disposition"]
    assert api.get("/exportar?formato=exe").status_code == 422


def test_recusas(api, config, amostra):
    pdf = amostra("a_01_digital")[0].read_bytes()
    assert enviar(api, ("a.pdf", pdf), params={"modo": "llm"}).status_code == 400
    assert enviar(api, *[("a.pdf", b"x")] * (config.max_arquivos + 1)).status_code == 413
    assert enviar(api, ("a.pdf", pdf), headers={"origin": "http://mau.invalid"}).status_code == 403
    assert api.get("/documentos", headers={"host": "mau.invalid"}).status_code == 400
    assert api.get("/documentos/..%2f..%2fetc").status_code == 404
    assert api.get("/documentos").json() == []


def test_corpo_grande_e_recusado(config):
    config.max_mb, config.max_arquivos = 0.1, 1
    with TestClient(criar_app(config), base_url="http://127.0.0.1") as api:
        assert enviar(api, ("a.pdf", b"%PDF-" + b"0" * 2_000_000)).status_code == 413

        def pedacos():
            for _ in range(40):
                yield b"0" * 100_000

        tipo = {"content-type": "multipart/form-data; boundary=x"}
        assert api.post("/documentos", content=pedacos(), headers=tipo).status_code in (400, 413)
        arquivo = enviar(api, ("a.pdf", b"%PDF-" + b"0" * 200_000)).json()[0]
        assert "limite" in arquivo["resultado"]["motivos"][0]["mensagem"]


def test_token_quando_configurado(config):
    config.token_api = SecretStr("abc")
    with TestClient(criar_app(config), base_url="http://127.0.0.1") as api:
        assert api.get("/documentos").status_code == 401
        assert api.get("/documentos", headers={"authorization": "Bearer abc"}).status_code == 200
        assert api.get("/saude").status_code == 200


def test_expurgo_apaga_vencidos_e_orfaos(api, amostra, config):
    from extrator_pdf.armazenamento import Armazenamento

    enviar(api, ("n.pdf", amostra("a_01_digital")[0].read_bytes()))
    orfao = config.dir_dados / "pdfs" / f"{'0' * 32}.pdf"
    orfao.write_bytes(b"x")
    os.utime(orfao, (0, 0))
    dados = Armazenamento(config.dir_dados)
    assert dados.expurgar(1) == 0
    assert not orfao.exists()
    time.sleep(0.01)
    assert dados.expurgar(0) == 1
    assert dados.listar() == []


def test_nome_seguro():
    assert nome_seguro("../../etc/passwd") == "passwd"
    assert nome_seguro("C:\\x\\nota.pdf") == "nota.pdf"
    assert nome_seguro(None) == "documento.pdf"
