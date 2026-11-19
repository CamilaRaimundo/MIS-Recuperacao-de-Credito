"""Carrega a gold no PostgreSQL de verdade e roda as consultas do painel.

Os testes de `tests/sql` usam o DuckDB. Aqui o arquivo SQL roda sem tradução
no banco para o qual foi escrito, com as chaves estrangeiras e os CHECK do
DDL ligados. Se a gold tiver uma linha que viola o modelo, a carga quebra.

Precisa de PostgreSQL na porta 55432 (`docker compose up -d`). No CI, o
serviço sobe sozinho.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pandas as pd
import pytest
from sqlalchemy import Engine, text

from mis_credito.application.pipeline import executar
from shared.conexoes import banco_respondendo, motor_postgres

pytestmark = pytest.mark.integration

RAIZ = Path(__file__).resolve().parents[2]
ORDEM_DE_CARGA = (
    "dim_calendario",
    "dim_operador",
    "dim_contrato",
    "fato_acionamento",
    "fato_acordo",
    "fato_pagamento",
)


@pytest.fixture(scope="module")
def motor(base_limpa, tmp_path_factory) -> Iterator[Engine]:
    motor = motor_postgres()
    if not banco_respondendo(motor):
        pytest.fail("PostgreSQL fora do ar. Rode `docker compose up -d` na raiz do repositório.")

    gold = executar(base_limpa, tmp_path_factory.mktemp("gold"), gravar=False).gold
    ddl = (RAIZ / "sql" / "ddl" / "01_modelo_estrela.sql").read_text(encoding="utf-8")
    with motor.begin() as conexao:
        conexao.exec_driver_sql(ddl)
        for nome in ORDEM_DE_CARGA:
            gold[nome].to_sql(nome, conexao, if_exists="append", index=False)
        operadores = gold["dim_operador"]
        permissoes = pd.DataFrame(
            [
                {
                    "email": "diretoria@exemplo.test",
                    "nivel_de_acesso": "diretoria",
                    "equipe": None,
                    "site": None,
                },
                {
                    "email": operadores.iloc[0]["email_supervisor"],
                    "nivel_de_acesso": "supervisor",
                    "equipe": operadores.iloc[0]["equipe"],
                    "site": None,
                },
            ]
        )
        permissoes.to_sql("dim_permissao", conexao, if_exists="append", index=False)
    yield motor
    motor.dispose()


@pytest.mark.parametrize(
    "arquivo",
    sorted(p.name for p in (RAIZ / "sql" / "consultas").glob("*.sql") if "rls" not in p.name),
)
def test_consulta_roda_no_postgres(motor, arquivo):
    sql = (RAIZ / "sql" / "consultas" / arquivo).read_text(encoding="utf-8")
    with motor.connect() as conexao:
        linhas = conexao.execute(text(sql)).fetchall()
    assert linhas


def test_rls_nega_quem_nao_tem_cadastro(motor):
    sql = (RAIZ / "sql" / "consultas" / "08_rls_simulado.sql").read_text(encoding="utf-8")
    with motor.connect() as conexao:
        assert conexao.execute(text(sql), {"email": "intruso@exemplo.test"}).fetchall() == []
        assert conexao.execute(text(sql), {"email": "diretoria@exemplo.test"}).fetchall()
