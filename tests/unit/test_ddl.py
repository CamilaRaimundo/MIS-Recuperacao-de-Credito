"""O DDL do banco e a camada gold precisam ter as mesmas colunas.

Foi assim que se descobriu que a fato de acionamento não tinha a coluna
`data`: o DDL tinha, a gold não, e o relacionamento com o calendário no Power
BI ficava sem casar nenhuma linha. Este teste impede que os dois voltem a
divergir.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from mis_credito.application.pipeline import executar

DDL = Path(__file__).resolve().parents[2] / "sql" / "ddl" / "01_modelo_estrela.sql"
RESTRICOES = ("PRIMARY", "CONSTRAINT", "UNIQUE", "CHECK", "FOREIGN")


def colunas_do_ddl() -> dict[str, list[str]]:
    texto = DDL.read_text(encoding="utf-8")
    tabelas: dict[str, list[str]] = {}
    for achado in re.finditer(r"CREATE TABLE (\w+) \((.*?)\n\);", texto, re.S):
        linhas = [linha.strip() for linha in achado.group(2).splitlines()]
        tabelas[achado.group(1)] = [
            linha.split()[0]
            for linha in linhas
            if linha and not linha.startswith("--") and not linha.upper().startswith(RESTRICOES)
        ]
    return tabelas


@pytest.fixture(scope="module")
def gold(base_limpa, tmp_path_factory):
    return executar(base_limpa, tmp_path_factory.mktemp("gold"), gravar=False).gold


def test_ddl_declara_as_seis_tabelas_da_gold():
    assert {
        "fato_acionamento",
        "fato_acordo",
        "fato_pagamento",
        "dim_contrato",
        "dim_operador",
        "dim_calendario",
    } <= set(colunas_do_ddl())


@pytest.mark.parametrize(
    "tabela",
    [
        "fato_acionamento",
        "fato_acordo",
        "fato_pagamento",
        "dim_contrato",
        "dim_operador",
        "dim_calendario",
    ],
)
def test_colunas_do_ddl_e_da_gold_sao_as_mesmas(gold, tabela):
    assert set(colunas_do_ddl()[tabela]) == set(gold[tabela].columns)
