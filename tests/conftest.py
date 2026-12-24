"""Fixtures do MIS de Recuperação de Crédito.

A base completa tem 430 mil acionamentos e leva dez segundos para gerar. Uma
vez por sessão resolve, e a base pequena existe para os testes que precisam
conferir número no papel.
"""

from __future__ import annotations

import pandas as pd
import pytest
from hypothesis import HealthCheck, settings

from mis_credito.domain.carteira import ParametrosDaCarteira
from mis_credito.infrastructure.gerador import BaseGerada, gerar
from shared.semente import Semente

settings.register_profile(
    "portfolio",
    deadline=None,
    max_examples=100,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.function_scoped_fixture],
    print_blob=True,
)
settings.load_profile("portfolio")

SEMENTE = Semente(20261016)

# Base pequena para os testes rápidos: 1.200 contratos em 3 meses dá cerca de
# 9 mil acionamentos, suficiente para as proporções se formarem e rápido o
# bastante para rodar muitas vezes.
PARAMETROS_PEQUENOS = ParametrosDaCarteira(contratos=1_200, meses=3)


@pytest.fixture(scope="session")
def base_limpa() -> BaseGerada:
    """Base sem falhas injetadas.

    Usada pelos testes que conferem KPI: falha na base mudaria os números e o
    teste passaria a medir a falha, não o indicador.
    """
    return gerar(PARAMETROS_PEQUENOS, SEMENTE, com_falhas=False)


@pytest.fixture(scope="session")
def base_suja() -> BaseGerada:
    """Base com as oito falhas, para os testes de qualidade."""
    return gerar(PARAMETROS_PEQUENOS, SEMENTE, com_falhas=True)


@pytest.fixture(scope="session")
def base_grande() -> BaseGerada:
    """Base de porte real, para os testes de plausibilidade.

    Proporção só se estabiliza com volume: numa base de mil linhas, a taxa de
    contato por canal oscila demais para ser comparada com o setor.
    """
    return gerar(ParametrosDaCarteira(contratos=8_000, meses=12), SEMENTE, com_falhas=False)


@pytest.fixture
def acionamentos_na_mao() -> pd.DataFrame:
    """Dez acionamentos com resultado escolhido, para conferir o funil no papel.

    Composição: 10 acionamentos, 6 com contato, 4 com CPC, 2 com promessa.
    Taxa de contato = 60%. CPC sobre acionamentos = 40%. CPC sobre contatos
    = 66,67%. Taxa de promessa = 50%.
    """
    return pd.DataFrame(
        {
            "id_acionamento": [f"AC{i:03d}" for i in range(1, 11)],
            "id_contrato": ["CT001"] * 5 + ["CT002"] * 5,
            "id_operador": ["OP001"] * 6 + ["OP002"] * 4,
            "canal": ["voz"] * 6 + ["WhatsApp"] * 4,
            "resultado": [
                "promessa",  # contato, CPC, promessa
                "promessa",  # contato, CPC, promessa
                "CPC",  # contato, CPC
                "CPC",  # contato, CPC
                "contato com terceiro",  # contato
                "contato com terceiro",  # contato
                "sem contato",
                "sem contato",
                "sem contato",
                "sem contato",
            ],
            "duracao_segundos": [120, 95, 60, 45, 30, 25, 0, 0, 0, 0],
            "faixa_de_atraso": ["90+"] * 10,
            "data_hora": pd.to_datetime(["2025-01-15 10:00"] * 10),
            "competencia": ["2025-01"] * 10,
        }
    )


@pytest.fixture
def acordos_na_mao() -> pd.DataFrame:
    """Dois acordos, um pago e um quebrado. Taxa de quebra = 50%.

    Valores redondos: original 1.000 e 2.000, desconto 200 e 800, acordado
    800 e 1.200. Desconto médio = 1.000 / 3.000 = 33,33%.
    Ticket médio = 2.000 / 2 = 1.000.
    """
    return pd.DataFrame(
        {
            "id_acordo": ["AD001", "AD002"],
            "id_contrato": ["CT001", "CT002"],
            "id_acionamento": ["AC001", "AC002"],
            "id_operador": ["OP001", "OP002"],
            "canal": ["voz", "WhatsApp"],
            "data_acordo": pd.to_datetime(["2025-01-20", "2025-01-25"]).date,
            "competencia": ["2025-01", "2025-01"],
            "faixa_de_atraso": ["90+", "61-90"],
            "valor_original": [1000.0, 2000.0],
            "desconto": [200.0, 800.0],
            "valor_acordado": [800.0, 1200.0],
            "parcelas": [2, 4],
            "status": ["pago", "quebrado"],
        }
    )


@pytest.fixture
def pagamentos_na_mao() -> pd.DataFrame:
    """Três pagamentos: o AD001 pago inteiro (800), o AD002 só a primeira (300).

    Recuperação da safra 2025-01 = 1.100 / 2.000 = 55%.
    """
    return pd.DataFrame(
        {
            "id_pagamento": ["PG001", "PG002", "PG003"],
            "id_acordo": ["AD001", "AD001", "AD002"],
            "id_contrato": ["CT001", "CT001", "CT002"],
            "numero_da_parcela": [1, 2, 1],
            "data_pagamento": pd.to_datetime(["2025-01-20", "2025-02-20", "2025-01-25"]).date,
            "competencia": ["2025-01", "2025-02", "2025-01"],
            "valor_pago": [400.0, 400.0, 300.0],
        }
    )


@pytest.fixture
def contratos_na_mao() -> pd.DataFrame:
    """Oito contratos, dois por faixa. Saldo total 10.000.

    1-30: 500 + 500 = 1.000 (10%)
    31-60: 1.000 + 1.000 = 2.000 (20%)
    61-90: 1.500 + 1.500 = 3.000 (30%)
    90+: 2.000 + 2.000 = 4.000 (40%)
    """
    return pd.DataFrame(
        {
            "id_contrato": [f"CT{i:03d}" for i in range(1, 9)],
            "produto": ["cartao"] * 8,
            "faixa_de_atraso": ["1-30", "1-30", "31-60", "31-60", "61-90", "61-90", "90+", "90+"],
            "dias_de_atraso": [10, 20, 40, 50, 70, 80, 150, 300],
            "saldo": [500.0, 500.0, 1000.0, 1000.0, 1500.0, 1500.0, 2000.0, 2000.0],
        }
    )
