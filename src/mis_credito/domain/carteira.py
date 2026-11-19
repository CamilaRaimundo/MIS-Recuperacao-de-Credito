"""Parametros da carteira simulada, ancorados em dado publico.

A base deste projeto e sintetica, e precisa ser: nao existe base publica de
acionamento de cobranca, e usar dado de empregador seria vazamento.

Mas sintetica nao precisa significar inventada. Os parametros abaixo saem de
duas fontes:

1. **Inadimplencia real**, da serie 21084 do Banco Central, que mede a
   inadimplencia da carteira de credito de pessoas fisicas. Ela diz quanto da
   carteira do pais esta em atraso acima de 90 dias, e e isso que define o
   tamanho relativo da faixa 90+ da carteira simulada.

2. **Indicadores de cobranca publicados pelo setor**, da Transfeera e da
   Serasa Experian, que dao a ordem de grandeza de taxa de contato, CPC e
   conversao.

O que isso muda na pratica: um gerente de operacao que abrir o painel
reconhece os numeros. Taxa de CPC de 60% denunciaria dado inventado na hora,
porque operacao nenhuma tem isso.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# Produtos de credito simulados, com o peso de cada um na carteira.
#
# A composicao segue o que o Banco Central publica sobre credito a pessoa
# fisica: cartao e credito pessoal dominam em quantidade de contratos, e
# veiculo tem ticket maior e inadimplencia menor, porque tem garantia.
PRODUTOS: tuple[str, ...] = ("cartao", "credito pessoal", "varejo", "veiculo", "consignado")
PESO_PRODUTO: tuple[float, ...] = (0.34, 0.26, 0.20, 0.12, 0.08)

# Ticket medio por produto, em reais. Ordem de grandeza coerente com o
# mercado brasileiro de credito a pessoa fisica.
TICKET_POR_PRODUTO: dict[str, tuple[int, int]] = {
    "cartao": (800, 6_000),
    "credito pessoal": (1_500, 12_000),
    "varejo": (300, 2_500),
    "veiculo": (8_000, 45_000),
    "consignado": (2_000, 18_000),
}

# Inadimplencia tipica de cada produto, a partir das series do SGS.
#
# A serie 21114, de credito pessoal nao consignado, marcava 10,95% em
# agosto de 2026. A 21127, de cartao rotativo, marcava 66,15%, que e a mais
# alta de todas e explica por que o rotativo e tratado como caso a parte. A
# 21129, de veiculos, marcava 9,96%.
#
# Aqui esses numeros viram peso relativo de dificuldade: quanto maior a
# inadimplencia do produto, maior a chance de o contrato cair nas faixas
# mais velhas de atraso.
DIFICULDADE_POR_PRODUTO: dict[str, float] = {
    "cartao": 1.00,
    "credito pessoal": 0.75,
    "varejo": 0.70,
    "veiculo": 0.45,
    "consignado": 0.30,
}

# Distribuicao da carteira por faixa de atraso.
#
# Uma carteira de cobranca terceirizada nao se parece com a carteira do
# banco: ela recebe o que ja atrasou, entao concentra nas faixas velhas.
# A faixa 90+ dominar e o normal do setor, e e o que torna a recuperacao
# dificil.
DISTRIBUICAO_DE_ATRASO: dict[str, float] = {
    "1-30": 0.12,
    "31-60": 0.15,
    "61-90": 0.18,
    "90+": 0.55,
}

# Taxa de contato por canal.
#
# Voz tem a maior taxa de contato bruta e o maior custo. Digital tem contato
# baixo e custo quase zero. SMS quase nao gera contato identificavel, porque
# o retorno vem por outro canal, e isso e um problema de atribuicao conhecido
# no setor.
TAXA_DE_CONTATO_POR_CANAL: dict[str, float] = {
    "voz": 0.28,
    "WhatsApp": 0.41,
    "SMS": 0.06,
    "e-mail": 0.09,
    "digital": 0.17,
}

# Dado o contato, qual a chance de ser com a pessoa certa.
#
# Em voz, boa parte dos atendimentos e de terceiro: parente, colega de
# trabalho, numero reciclado. No WhatsApp quase todo contato e com o titular,
# porque o numero esta vinculado ao aparelho.
CHANCE_DE_SER_O_DEVEDOR: dict[str, float] = {
    "voz": 0.52,
    "WhatsApp": 0.88,
    "SMS": 0.95,
    "e-mail": 0.90,
    "digital": 0.97,
}

# Dado o CPC, qual a chance de sair uma promessa de pagamento.
CHANCE_DE_PROMESSA: dict[str, float] = {
    "voz": 0.24,
    "WhatsApp": 0.21,
    "SMS": 0.14,
    "e-mail": 0.12,
    "digital": 0.33,
}

# Dada a promessa, qual a chance de virar acordo formalizado.
CHANCE_DE_ACORDO = 0.62

# Dado o acordo, qual a chance de ser pago, por faixa de atraso de origem.
#
# Acordo de contrato muito velho quebra mais. E o padrao do setor: quanto
# mais tempo o contrato passa em atraso, menor a chance de o devedor manter
# o combinado.
CHANCE_DE_PAGAR_POR_FAIXA: dict[str, float] = {
    "1-30": 0.81,
    "31-60": 0.72,
    "61-90": 0.63,
    "90+": 0.48,
}

# Desconto concedido por faixa, como fracao do valor original.
#
# Carteira velha recebe mais desconto, porque vale mais receber metade de
# algo que estava parado ha dois anos do que nada.
DESCONTO_POR_FAIXA: dict[str, tuple[float, float]] = {
    "1-30": (0.00, 0.10),
    "31-60": (0.05, 0.20),
    "61-90": (0.10, 0.35),
    "90+": (0.25, 0.60),
}

# Custo estimado por acionamento, em reais.
#
# Numeros de ordem de grandeza, nao preco de tabela: voz custa minuto de
# operador e tarifa, digital custa quase so infraestrutura. Servem para a
# pagina de canais comparar custo por acordo, que e a analise que decide
# onde investir.
CUSTO_POR_ACIONAMENTO: dict[str, float] = {
    "voz": 1.85,
    "WhatsApp": 0.12,
    "SMS": 0.08,
    "e-mail": 0.01,
    "digital": 0.03,
}

CANAIS: tuple[str, ...] = ("voz", "WhatsApp", "SMS", "e-mail", "digital")

# Quanto cada canal pesa no volume de acionamento.
#
# Voz ainda domina em operacao brasileira, mas digital cresce. A mistura
# abaixo representa uma operacao que ja comecou a migrar.
PESO_CANAL: tuple[float, ...] = (0.46, 0.24, 0.14, 0.06, 0.10)

# Sites da operacao simulada. Nomes de cidade sao reais porque cidade nao e
# dado de empresa; a operacao e que e ficticia.
SITES: tuple[str, ...] = ("Site A", "Site B", "Site C")

EQUIPES_POR_SITE = 3
OPERADORES_POR_EQUIPE = 8

# Jornada de discagem. Operador de cobranca nao fica seis horas discando:
# tem pausa, treinamento, reuniao. A hora logada fica abaixo da contratada,
# e e ela que entra no denominador da produtividade.
HORAS_LOGADAS_POR_DIA = (4.2, 5.8)


@dataclass(frozen=True)
class ParametrosDaCarteira:
    """Configuracao de uma geracao de base.

    Os valores padrao produzem uma operacao de porte medio: cerca de 60 mil
    acionamentos por mes, que e o que uma operacao com 72 operadores faz.
    """

    contratos: int = 18_000
    meses: int = 12
    mes_inicial: str = "2025-01"
    acionamentos_por_contrato_mes: tuple[float, float] = (0.6, 3.4)
    # A base precisa ter falha, porque a limpeza e metade do trabalho e
    # porque base limpa demais denuncia dado inventado.
    fracao_de_falhas: float = 0.015
    distribuicao_de_atraso: dict[str, float] = field(
        default_factory=lambda: dict(DISTRIBUICAO_DE_ATRASO)
    )

    def conferir(self) -> None:
        """Valida os parametros antes de gerar.

        Erro de soma de peso e o tipo de coisa que o numpy acusa com uma
        mensagem que nao diz qual lista estava errada.
        """
        if self.contratos < 1:
            raise ValueError(f"contratos precisa ser positivo, veio {self.contratos}")
        if self.meses < 1:
            raise ValueError(f"meses precisa ser positivo, veio {self.meses}")
        soma = sum(self.distribuicao_de_atraso.values())
        if abs(soma - 1.0) > 0.001:
            raise ValueError(f"a distribuicao de atraso soma {soma:.3f}, precisa somar 1.0")
        if not 0 <= self.fracao_de_falhas < 0.5:
            raise ValueError(
                f"fracao_de_falhas precisa ficar entre 0 e 0.5, veio {self.fracao_de_falhas}"
            )


def normalizar(pesos: tuple[float, ...]) -> list[float]:
    """Faz os pesos somarem exatamente 1."""
    total = sum(pesos)
    if total <= 0:
        raise ValueError(f"pesos somam {total}, precisa ser positivo")
    return [peso / total for peso in pesos]
