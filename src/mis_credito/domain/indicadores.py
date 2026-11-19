"""Os indicadores de uma operacao de cobranca.

Este modulo e a referencia do projeto. Cada KPI aqui tem tres implementacoes
que precisam dar o mesmo numero: esta, uma em SQL e uma em DAX. O teste de
paridade compara as tres, e e isso que permite afirmar que o painel do Power
BI esta certo.

Nenhuma funcao daqui le arquivo ou toca em banco. Entra DataFrame, sai numero,
e por isso da para testar cada formula com uma fixture de dez linhas calculada
a mao.

## Sobre os denominadores

A parte dificil de KPI de cobranca nao e a divisao: e saber o que vai embaixo
dela. Taxa de contato sobre acionamentos e uma coisa; sobre contratos e outra
bem diferente, e as duas se chamam "taxa de contato" por ai.

Cada funcao abaixo declara o denominador no nome ou na documentacao, e o
dicionario de metricas em docs/ repete a definicao. Quando um numero nao bate
entre duas areas, a causa quase sempre e essa.

## Fontes dos indicadores

As definicoes seguem o que o setor publica:

- CPC, contato com a pessoa certa, e os indicadores de produtividade:
  Transfeera, "Indicadores de cobranca".
- Recuperacao por safra e roll rate: Serasa Experian, material publico sobre
  KPIs de cobranca.
- Aging por faixa de atraso: pratica comum do setor, nas faixas de 1 a 30,
  31 a 60, 61 a 90 e acima de 90 dias, que e como o Banco Central tambem
  classifica a carteira em atraso.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

import pandas as pd

from shared.indicadores import dividir, dividir_series


class ResultadoDoAcionamento(StrEnum):
    """O que aconteceu numa tentativa de contato.

    A ordem importa: cada resultado contem o anterior. Quem chegou em
    promessa necessariamente teve CPC; quem teve CPC necessariamente teve
    contato. Essa hierarquia e o que faz o funil fechar.
    """

    SEM_CONTATO = "sem contato"
    CONTATO_COM_TERCEIRO = "contato com terceiro"
    CPC = "CPC"
    PROMESSA = "promessa"

    @property
    def houve_contato(self) -> bool:
        """Alguem atendeu, nem que fosse outra pessoa."""
        return self is not ResultadoDoAcionamento.SEM_CONTATO

    @property
    def falou_com_o_devedor(self) -> bool:
        """Falou com quem pode negociar. E a definicao de CPC."""
        return self in (ResultadoDoAcionamento.CPC, ResultadoDoAcionamento.PROMESSA)


class StatusDoAcordo(StrEnum):
    PAGO = "pago"
    EM_DIA = "em dia"
    QUEBRADO = "quebrado"


class Canal(StrEnum):
    VOZ = "voz"
    WHATSAPP = "WhatsApp"
    SMS = "SMS"
    EMAIL = "e-mail"
    DIGITAL = "digital"


# Faixas de atraso. O limite superior da ultima e aberto.
FAIXAS_DE_ATRASO: tuple[tuple[str, int, int], ...] = (
    ("1-30", 1, 30),
    ("31-60", 31, 60),
    ("61-90", 61, 90),
    ("90+", 91, 10_000),
)


def classificar_atraso(dias: int) -> str:
    """Devolve a faixa de aging de um contrato.

    Dias zero ou negativo significa contrato em dia, que nao entra em nenhuma
    faixa de atraso. Devolver "1-30" nesse caso seria classificar como
    inadimplente quem nao e.
    """
    if dias <= 0:
        return "em dia"
    for nome, piso, teto in FAIXAS_DE_ATRASO:
        if piso <= dias <= teto:
            return nome
    return "90+"


@dataclass(frozen=True)
class Funil:
    """As etapas do funil de cobranca, em contagem absoluta.

    Guardar os absolutos, e nao so as taxas, permite recalcular qualquer
    razao depois sem voltar na base, e deixa visivel quando a amostra e
    pequena demais para a taxa significar alguma coisa.
    """

    acionamentos: int
    contatos: int
    cpc: int
    promessas: int
    acordos: int
    pagamentos: int

    @property
    def taxa_de_contato(self) -> float | None:
        """Contatos sobre acionamentos.

        Mede a qualidade da base e do discador: telefone errado e numero fora
        de area aparecem aqui antes de aparecer em qualquer outro lugar.
        """
        return dividir(self.contatos, self.acionamentos)

    @property
    def cpc_sobre_acionamentos(self) -> float | None:
        """CPC sobre o total de acionamentos.

        Esta e a definicao que a Transfeera usa, com o total de chamadas no
        denominador. Existe tambem CPC sobre contatos, que da numero bem
        maior. As duas aparecem no mercado com o mesmo nome, e por isso o
        denominador esta no nome da funcao.
        """
        return dividir(self.cpc, self.acionamentos)

    @property
    def cpc_sobre_contatos(self) -> float | None:
        """CPC sobre contatos realizados. A outra definicao, para comparar."""
        return dividir(self.cpc, self.contatos)

    @property
    def taxa_de_promessa(self) -> float | None:
        """Promessas sobre CPC.

        Mede a eficacia da negociacao, e nao a da discagem: so entra quem
        chegou a falar com o devedor.
        """
        return dividir(self.promessas, self.cpc)

    @property
    def conversao_em_acordo(self) -> float | None:
        """Acordos sobre CPC."""
        return dividir(self.acordos, self.cpc)

    @property
    def conversao_de_promessa_em_acordo(self) -> float | None:
        """Acordos sobre promessas. Quanto da intencao vira contrato."""
        return dividir(self.acordos, self.promessas)

    @property
    def taxa_de_pagamento(self) -> float | None:
        """Pagamentos sobre acordos."""
        return dividir(self.pagamentos, self.acordos)

    def conferir_hierarquia(self) -> None:
        """Garante que o funil nao tem etapa maior que a anterior.

        Um funil com mais CPC que contato significa que a classificacao do
        resultado esta errada em algum lugar, e todas as taxas abaixo dele
        passam a mentir. Melhor estourar aqui.
        """
        etapas = [
            ("contatos", self.contatos, "acionamentos", self.acionamentos),
            ("cpc", self.cpc, "contatos", self.contatos),
            ("promessas", self.promessas, "cpc", self.cpc),
        ]
        for nome, valor, nome_anterior, anterior in etapas:
            if valor > anterior:
                raise ValueError(
                    f"funil inconsistente: {nome} ({valor}) maior que {nome_anterior} ({anterior})"
                )


def montar_funil(
    acionamentos: pd.DataFrame, acordos: pd.DataFrame, pagamentos: pd.DataFrame
) -> Funil:
    """Conta as etapas a partir das tabelas de fato.

    Acordo e pagamento sao contados por identificador distinto porque a
    mesma linha pode aparecer duas vezes depois de um join, e contar linha
    em vez de chave e como a inflacao entra sem ninguem ver.
    """
    resultados = acionamentos["resultado"]
    return Funil(
        acionamentos=len(acionamentos),
        contatos=int(resultados.map(lambda r: ResultadoDoAcionamento(r).houve_contato).sum()),
        cpc=int(resultados.map(lambda r: ResultadoDoAcionamento(r).falou_com_o_devedor).sum()),
        promessas=int((resultados == ResultadoDoAcionamento.PROMESSA).sum()),
        acordos=int(acordos["id_acordo"].nunique()) if len(acordos) else 0,
        pagamentos=int(pagamentos["id_acordo"].nunique()) if len(pagamentos) else 0,
    )


def taxa_de_quebra(acordos: pd.DataFrame) -> float | None:
    """Acordos quebrados sobre acordos do periodo.

    O denominador e o acordo FECHADO no periodo, nao o acordo que quebrou no
    periodo. Misturar os dois e o erro de safra: um acordo fechado em marco
    que quebra em maio pertence a safra de marco, e contar ele em maio
    esconde que a safra de marco foi ruim.
    """
    if acordos.empty:
        return None
    quebrados = (acordos["status"] == StatusDoAcordo.QUEBRADO).sum()
    return dividir(int(quebrados), len(acordos))


def recuperacao_por_safra(acordos: pd.DataFrame, pagamentos: pd.DataFrame) -> pd.DataFrame:
    """Quanto foi pago de cada safra de acordo.

    Safra e o mes em que o acordo foi FECHADO. O pagamento pode cair em
    qualquer mes seguinte, e e exatamente isso que a analise quer ver: uma
    safra de janeiro que so paga 40% em seis meses e um problema de janeiro,
    nao de julho.

    Este e o indicador de resultado da operacao. Os outros medem atividade;
    este mede dinheiro que entrou.
    """
    if acordos.empty:
        return pd.DataFrame(
            columns=["safra", "acordos", "valor_acordado", "valor_pago", "recuperacao"]
        )

    base = acordos.copy()
    base["safra"] = pd.to_datetime(base["data_acordo"]).dt.strftime("%Y-%m")

    pago_por_acordo = (
        pagamentos.groupby("id_acordo")["valor_pago"].sum()
        if len(pagamentos)
        else pd.Series(dtype="float64")
    )
    base["valor_pago"] = base["id_acordo"].map(pago_por_acordo).fillna(0.0)

    agrupado = base.groupby("safra", as_index=False).agg(
        acordos=("id_acordo", "nunique"),
        valor_acordado=("valor_acordado", "sum"),
        valor_pago=("valor_pago", "sum"),
    )
    agrupado["recuperacao"] = dividir_series(agrupado["valor_pago"], agrupado["valor_acordado"])
    return agrupado.sort_values("safra").reset_index(drop=True)


def recuperacao_em_janela(
    acordos: pd.DataFrame,
    pagamentos: pd.DataFrame,
    dias: int = 90,
    *,
    data_de_corte: pd.Timestamp | None = None,
) -> pd.DataFrame:
    """Recuperacao de cada safra contando so os primeiros ``dias``.

    Esta funcao existe por causa de um erro de leitura que a tabela de
    recuperacao por safra provoca, e que aparece sempre que alguem monta esse
    indicador pela primeira vez.

    Olhando a recuperacao acumulada, a safra de janeiro recupera 46% e a de
    dezembro recupera 0%. A conclusao obvia e que a operacao piorou ao longo
    do ano. Esta errada: a safra de dezembro foi fechada ha poucos dias e
    quase nenhuma parcela venceu ainda. Ela nao recuperou menos, ela teve
    menos tempo.

    Isso chama maturidade de safra. Comparar safras de idades diferentes e
    comparar coisas diferentes, e e um caso concreto de vies de sobrevivencia
    invertido: a safra antiga nao e melhor, ela so teve mais chance.

    A forma certa de comparar e fixar a janela: quanto cada safra recuperou
    nos primeiros 90 dias de vida dela. Af as safras ficam comparaveis.

    Safra que ainda nao completou a janela e marcada como imatura e nao entra
    na comparacao, em vez de entrar com um numero que parece ruim.
    """
    colunas = [
        "safra",
        "acordos",
        "valor_acordado",
        "valor_pago_na_janela",
        "recuperacao_na_janela",
        "madura",
        "dias_de_vida",
    ]
    if acordos.empty:
        return pd.DataFrame(columns=colunas)

    base = acordos.copy()
    base["data_acordo"] = pd.to_datetime(base["data_acordo"])
    base["safra"] = base["data_acordo"].dt.strftime("%Y-%m")

    corte = data_de_corte
    if corte is None:
        # O fim da janela observada e o ultimo pagamento conhecido, nao a
        # data de hoje: a base e historica e usar hoje marcaria tudo como
        # maduro mesmo sem haver dado.
        corte = (
            pd.to_datetime(pagamentos["data_pagamento"]).max()
            if len(pagamentos)
            else base["data_acordo"].max()
        )

    if pagamentos.empty:
        base["valor_pago_na_janela"] = 0.0
    else:
        pgto = pagamentos.copy()
        pgto["data_pagamento"] = pd.to_datetime(pgto["data_pagamento"])
        com_acordo = pgto.merge(base[["id_acordo", "data_acordo"]], on="id_acordo", how="inner")
        com_acordo["dias_desde_o_acordo"] = (
            com_acordo["data_pagamento"] - com_acordo["data_acordo"]
        ).dt.days
        dentro = com_acordo[com_acordo["dias_desde_o_acordo"] <= dias]
        pago_na_janela = dentro.groupby("id_acordo")["valor_pago"].sum()
        base["valor_pago_na_janela"] = base["id_acordo"].map(pago_na_janela).fillna(0.0)

    base["dias_de_vida"] = (corte - base["data_acordo"]).dt.days

    agrupado = base.groupby("safra", as_index=False).agg(
        acordos=("id_acordo", "nunique"),
        valor_acordado=("valor_acordado", "sum"),
        valor_pago_na_janela=("valor_pago_na_janela", "sum"),
        dias_de_vida=("dias_de_vida", "min"),
    )
    agrupado["recuperacao_na_janela"] = dividir_series(
        agrupado["valor_pago_na_janela"], agrupado["valor_acordado"]
    )
    agrupado["madura"] = agrupado["dias_de_vida"] >= dias
    return agrupado[colunas].sort_values("safra").reset_index(drop=True)


def aging(contratos: pd.DataFrame) -> pd.DataFrame:
    """Saldo por faixa de atraso.

    Mostra a distribuicao de risco da carteira. Saldo concentrado em 90+
    significa carteira velha, que recupera menos e precisa de outra
    estrategia de abordagem.
    """
    if contratos.empty:
        return pd.DataFrame(columns=["faixa_de_atraso", "contratos", "saldo", "participacao"])

    base = contratos.copy()
    if "faixa_de_atraso" not in base.columns:
        base["faixa_de_atraso"] = base["dias_de_atraso"].map(classificar_atraso)

    agrupado = base.groupby("faixa_de_atraso", as_index=False).agg(
        contratos=("id_contrato", "nunique"),
        saldo=("saldo", "sum"),
    )
    total = agrupado["saldo"].sum()
    agrupado["participacao"] = dividir_series(agrupado["saldo"], pd.Series([total] * len(agrupado)))

    # Ordena pela faixa e nao pelo saldo: a leitura da carteira depende da
    # sequencia 1-30, 31-60, 61-90, 90+, nao de qual faixa tem mais dinheiro.
    ordem = {nome: i for i, (nome, _, _) in enumerate(FAIXAS_DE_ATRASO)}
    ordem["em dia"] = -1
    agrupado["_ordem"] = agrupado["faixa_de_atraso"].map(ordem)
    return agrupado.sort_values("_ordem").drop(columns="_ordem").reset_index(drop=True)


def roll_rate(contratos_inicio: pd.DataFrame, contratos_fim: pd.DataFrame) -> pd.DataFrame:
    """Quanto da carteira piorou de faixa entre dois momentos.

    Roll rate e o indicador que antecipa problema: ele mostra a carteira
    envelhecendo antes de o prejuizo aparecer no resultado.

    Compara o mesmo contrato em dois momentos. Contrato que nao existe nos
    dois fica de fora, porque entrada e saida de carteira nao sao migracao
    de faixa e misturar as duas coisas infla o indicador.
    """
    if contratos_inicio.empty or contratos_fim.empty:
        return pd.DataFrame(columns=["faixa_origem", "contratos", "migraram", "roll_rate"])

    inicio = contratos_inicio.set_index("id_contrato")["faixa_de_atraso"]
    fim = contratos_fim.set_index("id_contrato")["faixa_de_atraso"]
    comuns = inicio.index.intersection(fim.index)

    if len(comuns) == 0:
        return pd.DataFrame(columns=["faixa_origem", "contratos", "migraram", "roll_rate"])

    ordem = {nome: i for i, (nome, _, _) in enumerate(FAIXAS_DE_ATRASO)}
    ordem["em dia"] = -1

    comparacao = pd.DataFrame(
        {
            "faixa_origem": inicio.loc[comuns],
            "faixa_destino": fim.loc[comuns],
        }
    )
    comparacao["piorou"] = comparacao.apply(
        lambda linha: ordem.get(linha["faixa_destino"], 0) > ordem.get(linha["faixa_origem"], 0),
        axis=1,
    )

    agrupado = comparacao.groupby("faixa_origem", as_index=False).agg(
        contratos=("piorou", "size"),
        migraram=("piorou", "sum"),
    )
    agrupado["roll_rate"] = dividir_series(agrupado["migraram"], agrupado["contratos"])
    agrupado["_ordem"] = agrupado["faixa_origem"].map(ordem)
    return agrupado.sort_values("_ordem").drop(columns="_ordem").reset_index(drop=True)


def produtividade(
    acionamentos: pd.DataFrame,
    acordos: pd.DataFrame,
    pagamentos: pd.DataFrame,
    horas_por_operador: pd.Series,
) -> pd.DataFrame:
    """Acordos e valor recuperado por operador por hora logada.

    Hora logada, e nao hora contratada: operador em treinamento ou em
    reuniao nao esta discando, e dividir pela jornada inteira penaliza quem
    teve menos tempo de discagem sem ter culpa.

    Este indicador e o mais sensivel politicamente de todo painel de
    cobranca, porque entra em avaliacao de pessoas. Por isso ele vem com a
    contagem absoluta ao lado: uma taxa sobre quatro acionamentos nao diz
    nada, e a coluna de acionamentos deixa isso visivel.
    """
    if acionamentos.empty:
        return pd.DataFrame(
            columns=[
                "id_operador",
                "acionamentos",
                "cpc",
                "acordos",
                "valor_recuperado",
                "horas",
                "acordos_por_hora",
                "valor_por_hora",
                "cpc_por_hora",
            ]
        )

    por_operador = acionamentos.groupby("id_operador", as_index=False).agg(
        acionamentos=("id_acionamento", "count"),
    )
    cpc = (
        acionamentos[
            acionamentos["resultado"].map(lambda r: ResultadoDoAcionamento(r).falou_com_o_devedor)
        ]
        .groupby("id_operador")
        .size()
    )
    por_operador["cpc"] = por_operador["id_operador"].map(cpc).fillna(0).astype(int)

    if not acordos.empty and "id_operador" in acordos.columns:
        acordos_por_operador = acordos.groupby("id_operador")["id_acordo"].nunique()
        por_operador["acordos"] = (
            por_operador["id_operador"].map(acordos_por_operador).fillna(0).astype(int)
        )

        pago_por_acordo = (
            pagamentos.groupby("id_acordo")["valor_pago"].sum()
            if len(pagamentos)
            else pd.Series(dtype="float64")
        )
        acordos_com_pago = acordos.copy()
        acordos_com_pago["valor_pago"] = (
            acordos_com_pago["id_acordo"].map(pago_por_acordo).fillna(0.0)
        )
        valor_por_operador = acordos_com_pago.groupby("id_operador")["valor_pago"].sum()
        por_operador["valor_recuperado"] = (
            por_operador["id_operador"].map(valor_por_operador).fillna(0.0)
        )
    else:
        por_operador["acordos"] = 0
        por_operador["valor_recuperado"] = 0.0

    por_operador["horas"] = por_operador["id_operador"].map(horas_por_operador).fillna(0.0)
    por_operador["acordos_por_hora"] = dividir_series(
        por_operador["acordos"], por_operador["horas"]
    )
    por_operador["valor_por_hora"] = dividir_series(
        por_operador["valor_recuperado"], por_operador["horas"]
    )
    por_operador["cpc_por_hora"] = dividir_series(por_operador["cpc"], por_operador["horas"])
    return por_operador.sort_values("valor_recuperado", ascending=False).reset_index(drop=True)


def ticket_e_desconto(acordos: pd.DataFrame) -> dict[str, float | None]:
    """Ticket medio e desconto medio dos acordos.

    O desconto e a razao entre a soma dos descontos e a soma dos valores
    originais, e nao a media dos percentuais de desconto. Os dois parecem a
    mesma coisa e nao sao: a media dos percentuais da peso igual a um acordo
    de 200 reais e a um de 50 mil, e numa carteira com muitos contratos
    pequenos isso distorce a politica comercial inteira.
    """
    if acordos.empty:
        return {"ticket_medio": None, "desconto_medio": None, "parcelas_medias": None}

    return {
        "ticket_medio": dividir(float(acordos["valor_acordado"].sum()), len(acordos)),
        "desconto_medio": dividir(
            float(acordos["desconto"].sum()), float(acordos["valor_original"].sum())
        ),
        "parcelas_medias": dividir(float(acordos["parcelas"].sum()), len(acordos)),
    }


def desempenho_por_canal(acionamentos: pd.DataFrame, acordos: pd.DataFrame) -> pd.DataFrame:
    """Compara voz, WhatsApp, SMS, e-mail e digital.

    A comparacao entre canais e a analise que mais gera decisao de
    investimento numa operacao de cobranca, e tambem a que mais engana.

    O canal com maior conversao costuma ser o que recebe a carteira mais
    facil: quem responde WhatsApp ja estava disposto a negociar. Comparar
    conversao por canal sem olhar o perfil da carteira e um caso de vies de
    selecao, e o memo executivo registra isso.
    """
    if acionamentos.empty:
        return pd.DataFrame(
            columns=[
                "canal",
                "acionamentos",
                "contatos",
                "cpc",
                "acordos",
                "taxa_de_contato",
                "cpc_sobre_acionamentos",
                "conversao",
            ]
        )

    base = acionamentos.copy()
    base["houve_contato"] = base["resultado"].map(lambda r: ResultadoDoAcionamento(r).houve_contato)
    base["foi_cpc"] = base["resultado"].map(lambda r: ResultadoDoAcionamento(r).falou_com_o_devedor)

    agrupado = base.groupby("canal", as_index=False).agg(
        acionamentos=("id_acionamento", "count"),
        contatos=("houve_contato", "sum"),
        cpc=("foi_cpc", "sum"),
    )

    if not acordos.empty and "canal" in acordos.columns:
        por_canal = acordos.groupby("canal")["id_acordo"].nunique()
        agrupado["acordos"] = agrupado["canal"].map(por_canal).fillna(0).astype(int)
    else:
        agrupado["acordos"] = 0

    agrupado["taxa_de_contato"] = dividir_series(agrupado["contatos"], agrupado["acionamentos"])
    agrupado["cpc_sobre_acionamentos"] = dividir_series(agrupado["cpc"], agrupado["acionamentos"])
    agrupado["conversao"] = dividir_series(agrupado["acordos"], agrupado["cpc"])
    return agrupado.sort_values("acionamentos", ascending=False).reset_index(drop=True)
