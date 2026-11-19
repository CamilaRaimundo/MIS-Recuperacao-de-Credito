"""Esquemas de validacao de cada camada.

Bronze nao tem esquema de proposito: ela guarda o arquivo como chegou. Validar
na entrada e o que faz um pipeline perder o dado bruto e nao conseguir mais
reprocessar quando a regra muda.

Silver tem a validacao de verdade. E aqui que cada uma das oito falhas
injetadas e detectada, e cada regra abaixo existe por causa de uma delas.

Gold nao revalida o que a silver ja garantiu: ela checa o que so faz sentido
depois da agregacao, como taxa fora do intervalo de zero a um.
"""

from __future__ import annotations

import pandera.pandas as pa

from mis_credito.domain.carteira import CANAIS, PRODUTOS
from mis_credito.domain.indicadores import FAIXAS_DE_ATRASO, ResultadoDoAcionamento

RESULTADOS_VALIDOS = [r.value for r in ResultadoDoAcionamento]
FAIXAS_VALIDAS = [nome for nome, _, _ in FAIXAS_DE_ATRASO]

# Limite superior de duracao de uma ligacao de cobranca.
#
# Duas horas e absurdo e serve de alarme para erro de calculo de diferenca
# entre carimbos de tempo, que e de onde vem duracao negativa tambem.
DURACAO_MAXIMA_EM_SEGUNDOS = 7_200

# A base simula 2025. Data fora dessa janela com folga e defeito, e e assim
# que a falha de data no ano 2099 e pega.
ANO_MINIMO = 2024
ANO_MAXIMO = 2027


ACIONAMENTO_SILVER = pa.DataFrameSchema(
    {
        "id_acionamento": pa.Column(str, nullable=False, unique=True),
        "data_hora": pa.Column(
            "datetime64[ns]",
            # Pega a falha de data no ano 2099.
            pa.Check.in_range(
                min_value=f"{ANO_MINIMO}-01-01",
                max_value=f"{ANO_MAXIMO}-12-31",
                raise_warning=False,
            ),
            nullable=False,
        ),
        "competencia": pa.Column(str, pa.Check.str_matches(r"^\d{4}-\d{2}$")),
        "id_contrato": pa.Column(str, nullable=False),
        "canal": pa.Column(str, pa.Check.isin(list(CANAIS))),
        "id_operador": pa.Column(str, nullable=True),
        # Pega a falha de grafia: "CPC " com espaco nao esta na lista.
        "resultado": pa.Column(str, pa.Check.isin(RESULTADOS_VALIDOS)),
        # Pega a falha de duracao negativa.
        "duracao_segundos": pa.Column(int, pa.Check.in_range(0, DURACAO_MAXIMA_EM_SEGUNDOS)),
        "faixa_de_atraso": pa.Column(str, pa.Check.isin(FAIXAS_VALIDAS)),
    },
    strict=False,
    name="acionamento_silver",
)

ACORDO_SILVER = pa.DataFrameSchema(
    {
        "id_acordo": pa.Column(str, nullable=False, unique=True),
        "id_contrato": pa.Column(str, nullable=False),
        "id_acionamento": pa.Column(str, nullable=False),
        "canal": pa.Column(str, pa.Check.isin(list(CANAIS))),
        "competencia": pa.Column(str, pa.Check.str_matches(r"^\d{4}-\d{2}$")),
        "faixa_de_atraso": pa.Column(str, pa.Check.isin(FAIXAS_VALIDAS)),
        "valor_original": pa.Column(float, pa.Check.gt(0)),
        "desconto": pa.Column(float, pa.Check.ge(0)),
        "valor_acordado": pa.Column(float, pa.Check.gt(0)),
        "parcelas": pa.Column(int, pa.Check.in_range(1, 60)),
        "status": pa.Column(str, pa.Check.isin(["pago", "em dia", "quebrado"])),
    },
    # Pega a falha de valor acordado maior que o original: acordo da
    # desconto, nao acrescimo.
    checks=pa.Check(
        lambda df: df["valor_acordado"] <= df["valor_original"],
        name="acordado_nao_passa_do_original",
        error="valor acordado maior que o valor original",
    ),
    strict=False,
    name="acordo_silver",
)

PAGAMENTO_SILVER = pa.DataFrameSchema(
    {
        "id_pagamento": pa.Column(str, nullable=False, unique=True),
        "id_acordo": pa.Column(str, nullable=False),
        "id_contrato": pa.Column(str, nullable=False),
        "numero_da_parcela": pa.Column(int, pa.Check.in_range(1, 60)),
        "competencia": pa.Column(str, pa.Check.str_matches(r"^\d{4}-\d{2}$")),
        # Pega a falha de pagamento negativo. Estorno existe na vida real,
        # mas entra como registro proprio e nao como valor invertido.
        "valor_pago": pa.Column(float, pa.Check.gt(0)),
    },
    strict=False,
    name="pagamento_silver",
)

CONTRATO_SILVER = pa.DataFrameSchema(
    {
        "id_contrato": pa.Column(str, nullable=False, unique=True),
        "documento_devedor": pa.Column(str, nullable=False),
        "credor": pa.Column(str, nullable=False),
        "produto": pa.Column(str, pa.Check.isin(list(PRODUTOS))),
        "faixa_de_atraso": pa.Column(str, pa.Check.isin(FAIXAS_VALIDAS)),
        "dias_de_atraso": pa.Column(int, pa.Check.in_range(1, 3650)),
        "saldo": pa.Column(float, pa.Check.gt(0)),
    },
    strict=False,
    name="contrato_silver",
)

OPERADOR_SILVER = pa.DataFrameSchema(
    {
        "id_operador": pa.Column(str, nullable=False, unique=True),
        "nome_operador": pa.Column(str, nullable=False),
        "equipe": pa.Column(str, nullable=False),
        "supervisor": pa.Column(str, nullable=False),
        # O e-mail do supervisor e a chave do RLS. Nulo aqui significaria
        # supervisor sem acesso ao proprio time no painel.
        "email_supervisor": pa.Column(str, pa.Check.str_contains("@"), nullable=False),
        "site": pa.Column(str, nullable=False),
    },
    strict=False,
    name="operador_silver",
)

# Gold: o que so da para checar depois de agregar.
FUNIL_GOLD = pa.DataFrameSchema(
    {
        "competencia": pa.Column(str, pa.Check.str_matches(r"^\d{4}-\d{2}$")),
        "acionamentos": pa.Column(int, pa.Check.ge(0)),
        "contatos": pa.Column(int, pa.Check.ge(0)),
        "cpc": pa.Column(int, pa.Check.ge(0)),
        "promessas": pa.Column(int, pa.Check.ge(0)),
        "acordos": pa.Column(int, pa.Check.ge(0)),
        # Taxa fora de zero a um significa denominador errado em algum lugar.
        "taxa_de_contato": pa.Column(float, pa.Check.in_range(0, 1), nullable=True),
        "cpc_sobre_acionamentos": pa.Column(float, pa.Check.in_range(0, 1), nullable=True),
        "taxa_de_promessa": pa.Column(float, pa.Check.in_range(0, 1), nullable=True),
    },
    checks=[
        pa.Check(
            lambda df: df["contatos"] <= df["acionamentos"],
            name="contatos_nao_passam_de_acionamentos",
        ),
        pa.Check(
            lambda df: df["cpc"] <= df["contatos"],
            name="cpc_nao_passa_de_contatos",
        ),
        pa.Check(
            lambda df: df["promessas"] <= df["cpc"],
            name="promessas_nao_passam_de_cpc",
        ),
    ],
    strict=False,
    name="funil_gold",
)
