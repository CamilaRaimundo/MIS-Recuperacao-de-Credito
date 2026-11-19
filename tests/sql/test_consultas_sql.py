"""Roda as consultas SQL do painel no DuckDB, em cima da camada gold.

As consultas são escritas no dialeto do PostgreSQL. O DuckDB aceita esse
dialeto quase inteiro e roda em memória, então o teste confere o SQL em todo
commit sem depender de container. O teste de integração repete no
PostgreSQL de verdade.
"""

from __future__ import annotations

from pathlib import Path

import duckdb
import pandas as pd
import pytest

from mis_credito.application.pipeline import executar

CONSULTAS = Path(__file__).resolve().parents[2] / "sql" / "consultas"
TABELAS = (
    "fato_acionamento",
    "fato_acordo",
    "fato_pagamento",
    "dim_contrato",
    "dim_operador",
)


@pytest.fixture(scope="module")
def gold(base_limpa, tmp_path_factory) -> dict[str, pd.DataFrame]:
    return executar(base_limpa, tmp_path_factory.mktemp("gold"), gravar=False).gold


@pytest.fixture(scope="module")
def permissoes(gold) -> pd.DataFrame:
    operadores = gold["dim_operador"]
    primeira = operadores.iloc[0]
    return pd.DataFrame(
        [
            {
                "email": "diretoria@exemplo.test",
                "nivel_de_acesso": "diretoria",
                "equipe": None,
                "site": None,
            },
            {
                "email": "gerente@exemplo.test",
                "nivel_de_acesso": "gerente",
                "equipe": None,
                "site": primeira["site"],
            },
            {
                "email": primeira["email_supervisor"],
                "nivel_de_acesso": "supervisor",
                "equipe": primeira["equipe"],
                "site": None,
            },
        ]
    )


@pytest.fixture(scope="module")
def conexao(gold, permissoes):
    con = duckdb.connect()
    for nome in TABELAS:
        con.register(nome, gold[nome])
    con.register("dim_permissao", permissoes)
    yield con
    con.close()


def _rodar(conexao, arquivo: str, **parametros: str) -> pd.DataFrame:
    sql = (CONSULTAS / arquivo).read_text(encoding="utf-8")
    # O DuckDB usa $nome para parâmetro; o arquivo usa :nome, que é o que o
    # SQLAlchemy entende. A troca é só de marcador: o valor continua indo
    # como parâmetro, nunca concatenado no texto.
    for nome in parametros:
        sql = sql.replace(f":{nome}", f"${nome}")
    return conexao.execute(sql, parametros or None).df()


@pytest.mark.parametrize(
    "arquivo", sorted(p.name for p in CONSULTAS.glob("*.sql") if "rls" not in p.name)
)
def test_toda_consulta_roda_e_devolve_linha(conexao, arquivo):
    resultado = _rodar(conexao, arquivo)
    assert len(resultado) > 0


def test_funil_em_sql_bate_com_o_python(conexao, gold):
    sql = _rodar(conexao, "01_funil_mensal.sql").set_index("competencia")
    python = gold["gold_funil_mensal"].set_index("competencia")
    for coluna in ("acionamentos", "contatos", "cpc", "promessas", "acordos"):
        pd.testing.assert_series_equal(
            sql[coluna].astype(int), python[coluna].astype(int), check_names=False
        )


class TestRlsSimulado:
    def test_diretoria_ve_todos_os_operadores(self, conexao, gold):
        visto = _rodar(conexao, "08_rls_simulado.sql", email="diretoria@exemplo.test")
        assert len(visto) == len(gold["dim_operador"])

    def test_gerente_ve_so_o_proprio_site(self, conexao, permissoes):
        site = permissoes.loc[1, "site"]
        visto = _rodar(conexao, "08_rls_simulado.sql", email="gerente@exemplo.test")
        assert set(visto["site"]) == {site}

    def test_supervisor_ve_so_a_propria_equipe(self, conexao, permissoes):
        linha = permissoes.loc[2]
        visto = _rodar(conexao, "08_rls_simulado.sql", email=linha["email"])
        assert set(visto["equipe"]) == {linha["equipe"]}

    def test_email_sem_cadastro_nao_ve_nada(self, conexao):
        visto = _rodar(conexao, "08_rls_simulado.sql", email="intruso@exemplo.test")
        assert visto.empty

    def test_tentativa_de_injecao_nao_abre_o_filtro(self, conexao):
        visto = _rodar(conexao, "08_rls_simulado.sql", email="x' OR '1'='1")
        assert visto.empty
