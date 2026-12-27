import json

import pytest

from extrator_pdf.avaliacao import _resumir
from extrator_pdf.cli import main
from extrator_pdf.gerador.conjunto import gerar_conjunto
from extrator_pdf.modelos import CAMPOS, Documento, Modo, Resultado
from extrator_pdf.validacao import validar


def test_conjunto_e_reproduzivel_e_coerente(tmp_path):
    fichas = gerar_conjunto(tmp_path / "um", por_layout=4)
    gerar_conjunto(tmp_path / "dois", por_layout=4)
    assert {f["layout"] for f in fichas} == {"a", "b", "c", "d"}
    assert {f["versao"] for f in fichas} >= {"digital", "leve", "medio"}
    assert all((f["conjunto"] == "teste") == (f["layout"] == "d") for f in fichas)
    for ficha in fichas:
        assert validar(Documento(**ficha["documento"])) == []
        pdf = f"pdf/{ficha['arquivo']}"
        assert (tmp_path / "um" / pdf).read_bytes() == (tmp_path / "dois" / pdf).read_bytes()


def test_cli_processa_lote(tmp_path, amostra, capsys, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    ruim = tmp_path / "ruim.pdf"
    ruim.write_bytes(b"x")
    bom = amostra("a_01_digital")[0]
    codigo = main(["processar", str(bom), str(ruim), "--saida", str(tmp_path / "s"),
                   "--modo", "regras"])  # fmt: skip
    assert codigo == 1
    assert "1 aprovados, 0 para revisão, 1 com erro" in capsys.readouterr().out
    nomes = {p.name for p in (tmp_path / "s").iterdir()}
    assert nomes == {"documentos.csv", "itens.csv", "extracao.xlsx", "extracao.json"}
    assert len(json.loads((tmp_path / "s" / "extracao.json").read_text())) == 2


def test_cli_recusa_entrada_inexistente(tmp_path):
    with pytest.raises(SystemExit, match="Não encontrei"):
        main(["processar", str(tmp_path / "nada")])


def test_metricas_contam_erro_silencioso(documento):
    ficha = {"documento": documento.model_dump(mode="json")}
    errado = documento.model_copy(update={"numero": "9"})
    pares = [
        (ficha, Resultado(arquivo=a, modo=Modo.REGRAS, situacao=s, documento=d))
        for a, s, d in (("1", "aprovado", documento), ("2", "aprovado", errado),
                        ("3", "revisao", errado))
    ]  # fmt: skip
    m = _resumir(pares)
    assert (m["documentos_corretos"], m["aprovados_sem_revisao"], m["erros_silenciosos"]) == (
        1,
        2,
        1,
    )
    assert m["acerto_por_campo"]["numero"] == pytest.approx(1 / 3)
    assert all(m["acerto_por_campo"][c] == 1 for c in CAMPOS if c != "numero")
