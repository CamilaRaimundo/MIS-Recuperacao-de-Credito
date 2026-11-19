from __future__ import annotations

import json

from typer.testing import CliRunner

from mis_credito.cli import app

runner = CliRunner()


def test_executar_grava_as_tres_camadas(tmp_path):
    saida = runner.invoke(
        app, ["executar", "--contratos", "300", "--meses", "2", "--pasta", str(tmp_path)]
    )
    assert saida.exit_code == 0, saida.output
    for camada in ("bronze", "silver", "gold"):
        assert any((tmp_path / camada).glob("*.parquet")), camada
    assert "rejeitadas" in saida.output


def test_resultados_grava_json_estrito(tmp_path):
    destino = tmp_path / "resultados.json"
    saida = runner.invoke(
        app,
        ["resultados", "--contratos", "300", "--meses", "4", "--destino", str(destino)],
    )
    assert saida.exit_code == 0, saida.output
    dados = json.loads(destino.read_text(encoding="utf-8"))
    assert dados["dados"] == "simulados"
    assert 0 < dados["taxa_de_contato"] < 1
    assert dados["linhas_rejeitadas"] > 0


def test_volume_acima_do_teto_e_recusado():
    saida = runner.invoke(app, ["executar", "--contratos", "10000000"])
    assert saida.exit_code != 0
