import time

import pytest
from reportlab.lib.pdfencrypt import StandardEncryption
from reportlab.pdfgen.canvas import Canvas

from extrator_pdf.isolamento import ErroLeitura, executar_isolado
from extrator_pdf.leitura import ler_pdf
from extrator_pdf.modelos import Modo
from extrator_pdf.pipeline import processar


def _pdf(caminho, paginas=1, **opcoes):
    c = Canvas(str(caminho), **opcoes)
    for _ in range(paginas):
        c.drawString(50, 700, "Texto suficiente para ser tratado como uma página digital comum.")
        c.showPage()
    c.save()
    return caminho


@pytest.mark.parametrize(
    ("conteudo", "trecho"),
    [
        (b"", "vazio"),
        (b"PK\x03\x04 isto e um zip", "não é um PDF"),
        (b"%PDF-1.7\nlixo sem estrutura", "corrompido"),
    ],
)
def test_arquivo_invalido_gera_erro_claro(tmp_path, config, conteudo, trecho):
    caminho = tmp_path / "x.pdf"
    caminho.write_bytes(conteudo)
    r = processar(caminho, Modo.REGRAS, config)
    assert r.situacao == "erro"
    assert trecho in r.motivos[0].mensagem
    assert r.documento.model_dump(exclude_defaults=True) == {}


def test_pdf_truncado_nao_e_aprovado(tmp_path, config, amostra):
    original = amostra("a_01_digital")[0].read_bytes()
    caminho = tmp_path / "cortado.pdf"
    caminho.write_bytes(original[: len(original) // 2])
    assert processar(caminho, Modo.REGRAS, config).situacao != "aprovado"


def test_pdf_com_senha(tmp_path, config):
    caminho = _pdf(tmp_path / "s.pdf", encrypt=StandardEncryption("segredo"))
    with pytest.raises(ErroLeitura, match="senha"):
        ler_pdf(caminho, config)


def test_limite_de_paginas(tmp_path, config):
    config.max_paginas = 2
    assert len(ler_pdf(_pdf(tmp_path / "2.pdf", 2), config).paginas) == 2
    with pytest.raises(ErroLeitura, match="2 páginas"):
        ler_pdf(_pdf(tmp_path / "3.pdf", 3), config)


def test_limite_de_tamanho(tmp_path, config):
    config.max_mb = 0.001
    caminho = tmp_path / "g.pdf"
    caminho.write_bytes(b"%PDF-1.7\n" + b"0" * 2000)
    with pytest.raises(ErroLeitura, match="limite"):
        ler_pdf(caminho, config)


def test_arquivo_inexistente(tmp_path, config):
    assert processar(tmp_path / "nada.pdf", Modo.REGRAS, config).situacao == "erro"


def test_leitura_travada_e_encerrada_sem_deixar_temporarios(tmp_path, monkeypatch):
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    inicio = time.monotonic()
    with pytest.raises(ErroLeitura, match="limite de 1 segundos"):
        executar_isolado(time.sleep, 30, tempo_s=1, memoria_mb=1024)
    assert time.monotonic() - inicio < 10
    assert list(tmp_path.glob("extrator-*")) == []


def test_queda_do_leitor_vira_erro_tratado():
    import os

    with pytest.raises(ErroLeitura, match="interrompido"):
        executar_isolado(os._exit, 1, tempo_s=10, memoria_mb=1024)


def test_estouro_de_memoria_vira_erro_tratado():
    with pytest.raises(ErroLeitura, match="memória"):
        executar_isolado(bytearray, 4 * 1024**3, tempo_s=10, memoria_mb=1024)
