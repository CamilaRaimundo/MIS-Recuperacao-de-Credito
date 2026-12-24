"""Pipeline em camadas: bronze, silver e gold.

A arquitetura medalhao aparece em vaga pleno como "ingestao e transformacao
em camadas Bronze, Silver e Gold". A ideia e simples e vale repetir, porque
muita gente usa o nome sem a disciplina:

**Bronze** guarda o arquivo como chegou. Sem validacao, sem conversao de
tipo, sem correcao. Se a regra de negocio mudar daqui a seis meses, e daqui
que se reprocessa. Pipeline que limpa na entrada perde essa possibilidade
para sempre.

**Silver** limpa, tipa e valida. Cada linha que nao passa vai para um arquivo
de rejeitados COM O MOTIVO ESCRITO, e nao e simplesmente descartada. Esta e a
diferenca entre "limpei os dados" e "sei exatamente o que saiu e por que".

**Gold** agrega para o consumo. E o que o Power BI le.

## A regra que o pipeline inteiro respeita

Entrada = aprovados + rejeitados, em toda etapa. Nenhuma linha desaparece em
silencio. A funcao conferir_sem_perda roda depois de cada passo e estoura se
a conta nao fechar.

Isso parece obvio e e justamente o que um merge mal feito quebra sem avisar:
o pipeline devolve menos linhas, o total continua plausivel, e ninguem percebe
por semanas.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

import pandas as pd

from mis_credito.domain.esquemas import (
    ACIONAMENTO_SILVER,
    ACORDO_SILVER,
    CONTRATO_SILVER,
    OPERADOR_SILVER,
    PAGAMENTO_SILVER,
)
from shared.arquivos import gravar_parquet, ler_parquet
from shared.qualidade import conferir_sem_perda, validar_separando
from shared.registro import obter

if TYPE_CHECKING:
    from mis_credito.infrastructure.gerador import BaseGerada

_log = obter("mis_credito.pipeline")

# Qual esquema valida cada tabela na silver.
ESQUEMAS = {
    "fato_acionamento": ACIONAMENTO_SILVER,
    "fato_acordo": ACORDO_SILVER,
    "fato_pagamento": PAGAMENTO_SILVER,
    "dim_contrato": CONTRATO_SILVER,
    "dim_operador": OPERADOR_SILVER,
}

# Chave de cada tabela, usada na deduplicacao.
CHAVES = {
    "fato_acionamento": ["id_acionamento"],
    "fato_acordo": ["id_acordo"],
    "fato_pagamento": ["id_pagamento"],
    "dim_contrato": ["id_contrato"],
    "dim_operador": ["id_operador"],
}


@dataclass
class RelatorioDaCamada:
    """O que aconteceu numa camada, por tabela."""

    camada: str
    linhas_por_tabela: dict[str, int] = field(default_factory=dict)
    rejeitadas_por_tabela: dict[str, int] = field(default_factory=dict)
    duplicadas_removidas: dict[str, int] = field(default_factory=dict)
    orfas_removidas: dict[str, int] = field(default_factory=dict)
    motivos: dict[str, dict[str, int]] = field(default_factory=dict)

    @property
    def total_de_linhas(self) -> int:
        return sum(self.linhas_por_tabela.values())

    @property
    def total_rejeitado(self) -> int:
        return (
            sum(self.rejeitadas_por_tabela.values())
            + sum(self.duplicadas_removidas.values())
            + sum(self.orfas_removidas.values())
        )

    def resumir(self) -> str:
        return f"{self.camada}: {self.total_de_linhas} linhas, {self.total_rejeitado} rejeitadas"


@dataclass
class ResultadoDoPipeline:
    """O que as tres camadas produziram."""

    bronze: dict[str, pd.DataFrame]
    silver: dict[str, pd.DataFrame]
    gold: dict[str, pd.DataFrame]
    rejeitados: dict[str, pd.DataFrame]
    relatorio_bronze: RelatorioDaCamada
    relatorio_silver: RelatorioDaCamada

    @property
    def total_rejeitado(self) -> int:
        return sum(len(df) for df in self.rejeitados.values())

    def motivos_de_rejeicao(self) -> dict[str, int]:
        """Conta os rejeitados por motivo, somando todas as tabelas."""
        contagem: dict[str, int] = {}
        for df in self.rejeitados.values():
            if "motivo_rejeicao" not in df.columns:
                continue
            for motivo in df["motivo_rejeicao"]:
                chave = str(motivo).split(":")[0].strip()
                contagem[chave] = contagem.get(chave, 0) + 1
        return contagem


def gravar_bronze(base: BaseGerada, pasta: Path) -> RelatorioDaCamada:
    """Grava o dado como veio, sem tocar em nada.

    Sem validacao e sem conversao de proposito. A bronze e o ponto de
    partida de qualquer reprocessamento, e se ela ja vier limpa nao da para
    voltar atras quando a regra muda.
    """
    pasta.mkdir(parents=True, exist_ok=True)
    relatorio = RelatorioDaCamada("bronze")

    for nome, df in base.como_dicionario().items():
        # Indice limpo porque o gravador do Parquet recusa indice que carrega
        # dado, e aqui ele nunca carrega.
        gravar_parquet(df.reset_index(drop=True), pasta / f"{nome}.parquet")
        relatorio.linhas_por_tabela[nome] = len(df)

    _log.info(relatorio.resumir(), extra={"pasta": str(pasta)})
    return relatorio


def ler_bronze(pasta: Path) -> dict[str, pd.DataFrame]:
    arquivos = sorted(pasta.glob("*.parquet"))
    if not arquivos:
        raise FileNotFoundError(f"nenhum parquet em {pasta}. Rode a geracao da base antes.")
    return {caminho.stem: ler_parquet(caminho) for caminho in arquivos}


def _deduplicar(
    df: pd.DataFrame, chaves: list[str], relatorio: RelatorioDaCamada, nome: str
) -> pd.DataFrame:
    """Tira linha repetida pela chave.

    Esta e a correcao da falha mais perigosa da base: a carga que rodou duas
    vezes. Ela nao parece erro, parece volume, e infla todo indicador de
    atividade sem levantar nenhum alarme.

    Mantem a primeira ocorrencia. Qual delas fica nao importa quando a linha
    e identica, e quando nao for identica a diferenca aparece na validacao.
    """
    # Lista vazia de chaves significa tabela sem chave declarada, e nesse
    # caso nao ha o que deduplicar. Passar subset=[] para o drop_duplicates
    # nao e o mesmo que nao chamar: ele quebra com "not enough values to
    # unpack", que e uma mensagem que nao ajuda ninguem a entender o que
    # houve.
    if not chaves or not all(chave in df.columns for chave in chaves):
        return df
    antes = len(df)
    limpo = df.drop_duplicates(subset=chaves, keep="first")
    removidas = antes - len(limpo)
    if removidas:
        relatorio.duplicadas_removidas[nome] = removidas
        _log.warning(
            "linhas duplicadas removidas",
            extra={"tabela": nome, "quantidade": removidas},
        )
    return limpo.reset_index(drop=True)


def _normalizar_texto(df: pd.DataFrame, colunas: list[str]) -> pd.DataFrame:
    """Tira espaco das pontas das colunas de texto.

    Corrige a falha de grafia do resultado, em que "CPC " com espaco no fim
    nao casava com nenhum valor conhecido. Fazer isso antes da validacao
    evita rejeitar linha boa por um espaco.
    """
    limpo = df.copy()
    for coluna in colunas:
        if coluna in limpo.columns and limpo[coluna].dtype == object:
            limpo[coluna] = limpo[coluna].astype(str).str.strip()
    return limpo


def _tipar(df: pd.DataFrame, nome: str) -> pd.DataFrame:
    """Converte as colunas para o tipo que a validacao espera.

    A bronze guarda o que veio, entao a conversao e aqui. Erro de conversao
    vira nulo e a validacao rejeita a linha com motivo, em vez de o pipeline
    estourar no meio.
    """
    tipado = df.copy()
    if "data_hora" in tipado.columns:
        tipado["data_hora"] = pd.to_datetime(tipado["data_hora"], errors="coerce")
    for coluna in ("data_acordo", "data_pagamento", "data_admissao"):
        if coluna in tipado.columns:
            tipado[coluna] = pd.to_datetime(tipado[coluna], errors="coerce")
    for coluna in ("valor_original", "desconto", "valor_acordado", "valor_pago", "saldo"):
        if coluna in tipado.columns:
            tipado[coluna] = pd.to_numeric(tipado[coluna], errors="coerce").astype("float64")
    for coluna in ("parcelas", "numero_da_parcela", "duracao_segundos", "dias_de_atraso"):
        if coluna in tipado.columns:
            tipado[coluna] = (
                pd.to_numeric(tipado[coluna], errors="coerce").fillna(-1).astype("int64")
            )
    if "id_operador" in tipado.columns:
        tipado["id_operador"] = tipado["id_operador"].fillna("").astype(str)
    _ = nome
    return tipado


def _remover_orfas(
    tabelas: dict[str, pd.DataFrame], relatorio: RelatorioDaCamada
) -> dict[str, pd.DataFrame]:
    """Tira linha de fato que aponta para dimensao inexistente.

    Corrige duas falhas injetadas: o acionamento com operador OP9999 e o
    acordo com contrato CT9999999.

    Esta e a razao de a chave estrangeira existir no banco. Como a carga vem
    de arquivo, a checagem precisa acontecer aqui antes, senao o banco recusa
    a carga inteira por causa de meia duzia de linhas.
    """
    resultado = dict(tabelas)

    contratos = set(resultado["dim_contrato"]["id_contrato"])
    operadores = set(resultado["dim_operador"]["id_operador"]) | {""}

    acionamentos = resultado["fato_acionamento"]
    antes = len(acionamentos)
    valido = acionamentos["id_contrato"].isin(contratos) & acionamentos["id_operador"].isin(
        operadores
    )
    resultado["fato_acionamento"] = acionamentos[valido].reset_index(drop=True)
    if antes - len(resultado["fato_acionamento"]):
        relatorio.orfas_removidas["fato_acionamento"] = antes - len(resultado["fato_acionamento"])

    acordos = resultado["fato_acordo"]
    if not acordos.empty:
        antes = len(acordos)
        resultado["fato_acordo"] = acordos[acordos["id_contrato"].isin(contratos)].reset_index(
            drop=True
        )
        if antes - len(resultado["fato_acordo"]):
            relatorio.orfas_removidas["fato_acordo"] = antes - len(resultado["fato_acordo"])

    pagamentos = resultado["fato_pagamento"]
    if not pagamentos.empty:
        acordos_validos = set(resultado["fato_acordo"]["id_acordo"])
        antes = len(pagamentos)
        resultado["fato_pagamento"] = pagamentos[
            pagamentos["id_acordo"].isin(acordos_validos)
        ].reset_index(drop=True)
        if antes - len(resultado["fato_pagamento"]):
            relatorio.orfas_removidas["fato_pagamento"] = antes - len(resultado["fato_pagamento"])

    return resultado


def processar_silver(
    bronze: dict[str, pd.DataFrame], pasta: Path | None = None
) -> tuple[dict[str, pd.DataFrame], dict[str, pd.DataFrame], RelatorioDaCamada]:
    """Limpa, tipa e valida. Devolve aprovados, rejeitados e o relatorio.

    A ordem das etapas importa:

    1. normalizar texto, senao "CPC " seria rejeitado por um espaco;
    2. tipar, para a validacao ter com o que trabalhar;
    3. deduplicar, antes de validar, para nao contar o mesmo erro duas vezes;
    4. validar contra o esquema, separando o que nao passa;
    5. remover orfas, que depende das dimensoes ja estarem limpas.
    """
    relatorio = RelatorioDaCamada("silver")
    aprovados: dict[str, pd.DataFrame] = {}
    rejeitados: dict[str, pd.DataFrame] = {}

    for nome, df in bronze.items():
        if nome == "dim_calendario":
            # O calendario e gerado, nao extraido: nao tem o que validar.
            aprovados[nome] = df
            relatorio.linhas_por_tabela[nome] = len(df)
            continue

        entrada = len(df)
        limpo = _normalizar_texto(
            df, ["resultado", "canal", "status", "produto", "faixa_de_atraso"]
        )
        limpo = _tipar(limpo, nome)
        limpo = _deduplicar(limpo, CHAVES.get(nome, []), relatorio, nome)

        esquema = ESQUEMAS.get(nome)
        if esquema is None:
            aprovados[nome] = limpo
            relatorio.linhas_por_tabela[nome] = len(limpo)
            continue

        resultado = validar_separando(limpo, esquema, nome=nome)
        # A conta precisa fechar contra o que entrou na validacao, e nao
        # contra a entrada original: a deduplicacao ja tirou linha antes, e
        # ela esta contabilizada em duplicadas_removidas.
        conferir_sem_perda(limpo, resultado)

        aprovados[nome] = resultado.aprovados.reset_index(drop=True)
        if len(resultado.rejeitados):
            rejeitados[nome] = resultado.rejeitados.reset_index(drop=True)

        relatorio.linhas_por_tabela[nome] = len(resultado.aprovados)
        relatorio.rejeitadas_por_tabela[nome] = len(resultado.rejeitados)
        relatorio.motivos[nome] = resultado.detalhes

        _log.info(
            "tabela validada",
            extra={
                "tabela": nome,
                "entrada": entrada,
                "aprovadas": len(resultado.aprovados),
                "rejeitadas": len(resultado.rejeitados),
            },
        )

    aprovados = _remover_orfas(aprovados, relatorio)
    for nome in aprovados:
        relatorio.linhas_por_tabela[nome] = len(aprovados[nome])

    if pasta is not None:
        pasta.mkdir(parents=True, exist_ok=True)
        for nome, df in aprovados.items():
            gravar_parquet(df.reset_index(drop=True), pasta / f"{nome}.parquet")
        if rejeitados:
            todos = pd.concat(
                [df.assign(tabela_origem=nome) for nome, df in rejeitados.items()],
                ignore_index=True,
            )
            # Tudo como texto: o arquivo de rejeitados guarda linha que nao
            # passou na tipagem, e forcar tipo nele quebraria de novo.
            gravar_parquet(todos.astype(str).reset_index(drop=True), pasta / "rejeitados.parquet")

    _log.info(relatorio.resumir())
    return aprovados, rejeitados, relatorio


def processar_gold(
    silver: dict[str, pd.DataFrame], pasta: Path | None = None
) -> dict[str, pd.DataFrame]:
    """Agrega para o consumo do Power BI.

    As tabelas aqui sao as que o modelo estrela precisa: as fatos limpas, as
    dimensoes, e as agregacoes que o painel usa direto.
    """
    from mis_credito.domain.indicadores import (
        aging,
        desempenho_por_canal,
        montar_funil,
        produtividade,
        recuperacao_em_janela,
        recuperacao_por_safra,
        ticket_e_desconto,
    )
    from mis_credito.infrastructure.gerador import horas_logadas
    from shared.semente import Semente

    acionamentos = silver["fato_acionamento"]
    acordos = silver["fato_acordo"]
    pagamentos = silver["fato_pagamento"]
    contratos = silver["dim_contrato"]
    operadores = silver["dim_operador"]

    # A fato ganha a data sem hora porque o relacionamento com o calendario
    # e por dia. Ligar data_hora direto no calendario nao casa nenhuma linha,
    # e a inteligencia de tempo do DAX devolve vazio sem avisar.
    acionamentos_gold = acionamentos.copy()
    acionamentos_gold.insert(
        list(acionamentos_gold.columns).index("data_hora") + 1,
        "data",
        pd.to_datetime(acionamentos_gold["data_hora"]).dt.normalize(),
    )

    # Acionamento de canal automático (SMS, e-mail, digital) não tem operador.
    # Nas camadas de baixo isso é texto vazio; na gold, que vai para o banco e
    # para o Power BI, vira nulo. Texto vazio numa chave estrangeira é um
    # operador que não existe, e o PostgreSQL recusa a carga inteira.
    acionamentos_gold["id_operador"] = acionamentos_gold["id_operador"].replace("", None)
    acordos_gold = acordos.copy()
    if "id_operador" in acordos_gold.columns:
        acordos_gold["id_operador"] = acordos_gold["id_operador"].replace("", None)

    gold: dict[str, pd.DataFrame] = {
        "fato_acionamento": acionamentos_gold,
        "fato_acordo": acordos_gold,
        "fato_pagamento": pagamentos,
        "dim_contrato": contratos,
        "dim_operador": operadores,
        "dim_calendario": silver["dim_calendario"],
    }

    # Funil por competencia: a tabela que a pagina de funil consome.
    linhas_de_funil = []
    for competencia in sorted(acionamentos["competencia"].unique()):
        do_mes = acionamentos[acionamentos["competencia"] == competencia]
        acordos_do_mes = (
            acordos[acordos["competencia"] == competencia] if not acordos.empty else acordos
        )
        pagamentos_do_mes = (
            pagamentos[pagamentos["competencia"] == competencia]
            if not pagamentos.empty
            else pagamentos
        )
        funil = montar_funil(do_mes, acordos_do_mes, pagamentos_do_mes)
        funil.conferir_hierarquia()
        linhas_de_funil.append(
            {
                "competencia": competencia,
                "acionamentos": funil.acionamentos,
                "contatos": funil.contatos,
                "cpc": funil.cpc,
                "promessas": funil.promessas,
                "acordos": funil.acordos,
                "pagamentos": funil.pagamentos,
                "taxa_de_contato": funil.taxa_de_contato,
                "cpc_sobre_acionamentos": funil.cpc_sobre_acionamentos,
                "cpc_sobre_contatos": funil.cpc_sobre_contatos,
                "taxa_de_promessa": funil.taxa_de_promessa,
                "conversao_em_acordo": funil.conversao_em_acordo,
            }
        )
    gold["gold_funil_mensal"] = pd.DataFrame(linhas_de_funil)

    gold["gold_recuperacao_safra"] = recuperacao_por_safra(acordos, pagamentos)
    gold["gold_recuperacao_janela"] = recuperacao_em_janela(acordos, pagamentos, 90)
    gold["gold_aging"] = aging(contratos)
    gold["gold_canal"] = desempenho_por_canal(acionamentos, acordos)

    horas = horas_logadas(acionamentos, operadores, Semente())
    gold["gold_produtividade"] = produtividade(acionamentos, acordos, pagamentos, horas)

    resumo = ticket_e_desconto(acordos)
    gold["gold_resumo"] = pd.DataFrame([resumo])

    if pasta is not None:
        pasta.mkdir(parents=True, exist_ok=True)
        for nome, df in gold.items():
            gravar_parquet(df.reset_index(drop=True), pasta / f"{nome}.parquet")

    _log.info("gold gerada", extra={"tabelas": len(gold)})
    return gold


def executar(base: BaseGerada, pasta_raiz: Path, *, gravar: bool = True) -> ResultadoDoPipeline:
    """Roda as tres camadas de ponta a ponta."""
    bronze_pasta = pasta_raiz / "bronze" if gravar else None
    silver_pasta = pasta_raiz / "silver" if gravar else None
    gold_pasta = pasta_raiz / "gold" if gravar else None

    if bronze_pasta is not None:
        relatorio_bronze = gravar_bronze(base, bronze_pasta)
        bronze = ler_bronze(bronze_pasta)
    else:
        relatorio_bronze = RelatorioDaCamada("bronze")
        bronze = base.como_dicionario()
        for nome, df in bronze.items():
            relatorio_bronze.linhas_por_tabela[nome] = len(df)

    silver, rejeitados, relatorio_silver = processar_silver(bronze, silver_pasta)
    gold = processar_gold(silver, gold_pasta)

    return ResultadoDoPipeline(
        bronze=bronze,
        silver=silver,
        gold=gold,
        rejeitados=rejeitados,
        relatorio_bronze=relatorio_bronze,
        relatorio_silver=relatorio_silver,
    )


def conferir_sem_perda_entre_camadas(resultado: ResultadoDoPipeline) -> None:
    """Garante que a conta fecha entre bronze e silver.

    bronze = silver + rejeitados + duplicadas + orfas, por tabela.

    Esta e a checagem que impede o pipeline de perder linha em silencio, que
    e o defeito mais caro desse tipo de codigo: o total continua plausivel e
    ninguem percebe.
    """
    relatorio = resultado.relatorio_silver
    for nome, df_bronze in resultado.bronze.items():
        if nome == "dim_calendario":
            continue
        na_silver = len(resultado.silver.get(nome, []))
        rejeitadas = relatorio.rejeitadas_por_tabela.get(nome, 0)
        duplicadas = relatorio.duplicadas_removidas.get(nome, 0)
        orfas = relatorio.orfas_removidas.get(nome, 0)
        total = na_silver + rejeitadas + duplicadas + orfas
        if total != len(df_bronze):
            raise ValueError(
                f"{nome}: bronze tem {len(df_bronze)} linhas, mas silver "
                f"({na_silver}) + rejeitadas ({rejeitadas}) + duplicadas "
                f"({duplicadas}) + orfas ({orfas}) somam {total}. "
                "Alguma etapa descartou linha em silencio."
            )
