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


def test_toda_tabela_que_o_power_bi_le_existe_na_gold(tmp_path):
    """Cada partição do TMDL lê um Parquet pelo parâmetro CaminhoGold. Se o
    arquivo não existe, a atualização no Power BI quebra; aqui o teste quebra
    antes."""
    import re
    from pathlib import Path

    runner.invoke(app, ["executar", "--contratos", "300", "--meses", "2", "--pasta", str(tmp_path)])
    definicao = (
        Path(__file__).resolve().parents[2]
        / "powerbi"
        / "MIS-Recuperacao.SemanticModel"
        / "definition"
    )
    assert "expression CaminhoGold" in (definicao / "expressions.tmdl").read_text(encoding="utf-8")
    lidos = {
        nome
        for arquivo in (definicao / "tables").glob("*.tmdl")
        for nome in re.findall(
            r'CaminhoGold & "(\w+)\.parquet"', arquivo.read_text(encoding="utf-8")
        )
    }
    assert lidos
    faltando = sorted(n for n in lidos if not (tmp_path / "gold" / f"{n}.parquet").exists())
    assert not faltando, faltando


def test_permissoes_cobrem_todas_as_equipes_e_sites():
    from mis_credito.infrastructure.gerador import gerar_operadores, gerar_permissoes
    from shared.semente import Semente

    operadores = gerar_operadores(Semente())
    permissoes = gerar_permissoes(operadores)
    supervisores = permissoes[permissoes["nivel_de_acesso"] == "supervisor"]
    assert set(supervisores["equipe"]) == set(operadores["equipe"])
    assert set(permissoes.loc[permissoes["nivel_de_acesso"] == "gerente", "site"]) == set(
        operadores["site"]
    )
    assert not permissoes["email"].str.contains(" ").any()
    assert permissoes[["email", "nivel_de_acesso"]].duplicated().sum() == 0


def test_supervisores_homonimos_nao_dividem_o_mesmo_email():
    """Regressão de segurança: com a semente padrão, duas supervisoras
    (Maria Eduarda Sampaio e Maria Clara Sampaio) recebiam maria.sampaio, e
    pelo RLS uma veria a equipe da outra."""
    from mis_credito.infrastructure.gerador import gerar_operadores
    from shared.semente import Semente

    operadores = gerar_operadores(Semente())
    por_supervisor = operadores[["supervisor", "equipe", "email_supervisor"]].drop_duplicates()
    assert por_supervisor["email_supervisor"].is_unique


def test_executar_grava_metricas_da_execucao(tmp_path, monkeypatch):
    """Observabilidade do pipeline: duração, linhas e rejeitadas por motivo,
    no formato que o textfile collector do Prometheus lê."""
    metricas = tmp_path / "metricas"
    monkeypatch.setenv("PIPELINE_METRICAS_DIR", str(metricas))
    saida = runner.invoke(
        app, ["executar", "--contratos", "300", "--meses", "2", "--pasta", str(tmp_path / "dados")]
    )
    assert saida.exit_code == 0, saida.output
    texto = (metricas / "mis_credito_executar.prom").read_text(encoding="utf-8")
    assert 'tipo="lidas"' in texto
    assert "pipeline_linhas_rejeitadas" in texto
    assert (metricas / "mis_credito_executar_sucesso.prom").exists()
