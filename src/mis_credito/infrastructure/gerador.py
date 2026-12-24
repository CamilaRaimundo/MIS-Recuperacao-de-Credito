"""Gera a base sintetica da operacao de cobranca.

Tres fatos fazem a base se parecer com uma operacao de verdade:

1. **A carteira e ancorada na inadimplencia real.** A faixa 90+ domina porque
   e assim numa carteira terceirizada, e o peso de cada produto segue a
   inadimplencia que o Banco Central publica para ele.

2. **O funil e encadeado, nao sorteado.** Um acionamento so vira CPC se
   houve contato, so vira promessa se houve CPC. Sortear cada etapa de forma
   independente produziria mais promessas que contatos, e qualquer pessoa da
   area veria o absurdo.

3. **Tem falha de proposito.** Base limpa demais denuncia dado inventado, e
   limpar dado e metade do trabalho de um analista.

Nada aqui se parece com empresa nenhuma. Credor, operador e site sao
ficticios, e o CPF e propositalmente invalido.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd

from mis_credito.domain.carteira import (
    CANAIS,
    CHANCE_DE_ACORDO,
    CHANCE_DE_PAGAR_POR_FAIXA,
    CHANCE_DE_PROMESSA,
    CHANCE_DE_SER_O_DEVEDOR,
    DESCONTO_POR_FAIXA,
    DIFICULDADE_POR_PRODUTO,
    EQUIPES_POR_SITE,
    HORAS_LOGADAS_POR_DIA,
    OPERADORES_POR_EQUIPE,
    PESO_CANAL,
    PESO_PRODUTO,
    PRODUTOS,
    SITES,
    TAXA_DE_CONTATO_POR_CANAL,
    TICKET_POR_PRODUTO,
    ParametrosDaCarteira,
    normalizar,
)
from mis_credito.domain.indicadores import (
    FAIXAS_DE_ATRASO,
    ResultadoDoAcionamento,
    StatusDoAcordo,
)
from shared.ficticio import GeradorDePessoas, cnpj_ficticio, cpf_ficticio
from shared.registro import obter
from shared.semente import Semente

if TYPE_CHECKING:
    from collections.abc import Sequence

_log = obter("mis_credito.gerador")

MARCA = "DADOS SIMULADOS"


@dataclass(frozen=True)
class FalhaInjetada:
    """Registro do que foi sujado, para o teste conferir.

    Sem isto, "a base tem falhas" seria afirmacao sem prova, e a contagem de
    linhas rejeitadas no pipeline nao teria com o que ser comparada.
    """

    tipo: str
    tabela: str
    quantidade: int
    descricao: str


@dataclass
class BaseGerada:
    """As seis tabelas, mais o registro das falhas."""

    fato_acionamento: pd.DataFrame
    fato_acordo: pd.DataFrame
    fato_pagamento: pd.DataFrame
    dim_contrato: pd.DataFrame
    dim_operador: pd.DataFrame
    dim_calendario: pd.DataFrame
    falhas: list[FalhaInjetada] = field(default_factory=list)

    def como_dicionario(self) -> dict[str, pd.DataFrame]:
        return {
            "fato_acionamento": self.fato_acionamento,
            "fato_acordo": self.fato_acordo,
            "fato_pagamento": self.fato_pagamento,
            "dim_contrato": self.dim_contrato,
            "dim_operador": self.dim_operador,
            "dim_calendario": self.dim_calendario,
        }

    @property
    def total_de_falhas(self) -> int:
        return sum(falha.quantidade for falha in self.falhas)

    def falhas_por_tipo(self) -> dict[str, int]:
        contagem: dict[str, int] = {}
        for falha in self.falhas:
            contagem[falha.tipo] = contagem.get(falha.tipo, 0) + falha.quantidade
        return contagem


def _meses(mes_inicial: str, quantidade: int) -> list[str]:
    ano, mes = (int(p) for p in mes_inicial.split("-"))
    saida = []
    for i in range(quantidade):
        total = (mes - 1) + i
        saida.append(f"{ano + total // 12}-{total % 12 + 1:02d}")
    return saida


def _email_unico(email: str, usados: set[str]) -> str:
    """Acrescenta numero ao usuario quando o e-mail ja existe.

    Nome e ultimo sobrenome colidem com facilidade: Maria Eduarda Sampaio e
    Maria Clara Sampaio viram as duas maria.sampaio. Como o e-mail e a chave
    do RLS, a colisao faria uma supervisora enxergar a equipe da outra. E o
    mesmo motivo pelo qual empresa real numera o segundo usuario homonimo.
    """
    usuario, dominio = email.split("@", 1)
    candidato, sufixo = email, 2
    while candidato in usados:
        candidato = f"{usuario}{sufixo}@{dominio}"
        sufixo += 1
    usados.add(candidato)
    return candidato


def gerar_operadores(semente: Semente) -> pd.DataFrame:
    """Monta a estrutura de equipes, com supervisor e e-mail para o RLS.

    O e-mail do supervisor e a chave da seguranca em nivel de linha: o Power
    BI compara o usuario logado com esta coluna para decidir o que ele ve.
    Por isso ele precisa estar na dimensao, e nao numa tabela separada que
    alguem esqueceria de atualizar.
    """
    rng = semente.derivar("operadores").numpy()
    fake = semente.derivar("operadores").faker()
    pessoas = GeradorDePessoas(fake)

    linhas = []
    numero = 0
    emails_usados: set[str] = set()
    for site in SITES:
        for equipe_no_site in range(1, EQUIPES_POR_SITE + 1):
            nome_da_equipe = f"{site} - Equipe {equipe_no_site}"
            nome_do_supervisor = pessoas.nome()
            email_do_supervisor = _email_unico(
                pessoas.email_corporativo(nome_do_supervisor), emails_usados
            )

            for _ in range(OPERADORES_POR_EQUIPE):
                numero += 1
                nome = pessoas.nome()
                # Admissao espalhada nos ultimos tres anos: operacao de
                # cobranca tem rotatividade alta, e tempo de casa curto e o
                # normal, nao a excecao.
                dias = int(rng.integers(30, 1095))
                linhas.append(
                    {
                        "id_operador": f"OP{numero:04d}",
                        "nome_operador": nome,
                        "equipe": nome_da_equipe,
                        "supervisor": nome_do_supervisor,
                        "email_supervisor": email_do_supervisor,
                        "site": site,
                        "data_admissao": (datetime(2025, 1, 1) - timedelta(days=dias)).date(),
                    }
                )
    return pd.DataFrame(linhas)


def gerar_contratos(parametros: ParametrosDaCarteira, semente: Semente) -> pd.DataFrame:
    """Monta a carteira, com produto, saldo e faixa de atraso.

    A faixa de atraso sai da distribuicao declarada em carteira.py, que por
    sua vez reflete o que uma carteira terceirizada recebe: ja atrasada e
    concentrada em 90+.
    """
    rng = semente.derivar("contratos").numpy()
    quantidade = parametros.contratos

    produtos = rng.choice(PRODUTOS, size=quantidade, p=normalizar(PESO_PRODUTO))

    faixas_possiveis = list(parametros.distribuicao_de_atraso)
    pesos_de_faixa = normalizar(tuple(parametros.distribuicao_de_atraso.values()))
    faixas = rng.choice(faixas_possiveis, size=quantidade, p=pesos_de_faixa)

    # Dias de atraso dentro da faixa sorteada. Gerar o dia e depois
    # classificar, em vez do contrario, garante que os dois sempre batem.
    limites = {nome: (piso, teto) for nome, piso, teto in FAIXAS_DE_ATRASO}
    dias = []
    for faixa in faixas:
        piso, teto = limites[faixa]
        # A faixa 90+ nao tem teto real; 900 dias cobre dois anos e meio,
        # que e ate onde uma carteira terceirizada costuma ir.
        teto_real = min(teto, 900)
        dias.append(int(rng.integers(piso, teto_real + 1)))

    saldos = []
    for produto in produtos:
        piso, teto = TICKET_POR_PRODUTO[produto]
        # Lognormal e nao uniforme: valor de divida tem cauda longa, com
        # muitos contratos pequenos e poucos muito grandes. Uniforme daria
        # um histograma plano que ninguem reconheceria.
        media = np.log((piso + teto) / 2)
        saldo = float(np.exp(rng.normal(media, 0.55)))
        saldos.append(round(min(max(saldo, piso * 0.5), teto * 2.2), 2))

    credores = [f"Credor {chr(65 + i)}" for i in range(6)]
    return pd.DataFrame(
        {
            "id_contrato": [f"CT{i:07d}" for i in range(1, quantidade + 1)],
            "documento_devedor": [cpf_ficticio(i) for i in range(1, quantidade + 1)],
            "credor": rng.choice(credores, size=quantidade),
            "cnpj_credor": [cnpj_ficticio(i % 6) for i in range(quantidade)],
            "produto": produtos,
            "faixa_de_atraso": faixas,
            "dias_de_atraso": dias,
            "saldo": saldos,
        }
    )


def gerar_acionamentos(
    contratos: pd.DataFrame,
    operadores: pd.DataFrame,
    parametros: ParametrosDaCarteira,
    semente: Semente,
) -> pd.DataFrame:
    """Gera a tabela de acionamentos com o funil encadeado.

    O encadeamento e o que separa base plausivel de base sorteada. Cada
    etapa so acontece se a anterior aconteceu, e a chance de cada uma
    depende do canal, como na operacao real: WhatsApp contata mais, voz
    converte mais quando contata.
    """
    rng = semente.derivar("acionamentos").numpy()
    meses = _meses(parametros.mes_inicial, parametros.meses)

    ids_de_contrato = contratos["id_contrato"].to_numpy()
    faixa_por_contrato = dict(
        zip(contratos["id_contrato"], contratos["faixa_de_atraso"], strict=True)
    )
    produto_por_contrato = dict(zip(contratos["id_contrato"], contratos["produto"], strict=True))
    ids_de_operador = operadores["id_operador"].to_numpy()

    piso, teto = parametros.acionamentos_por_contrato_mes
    blocos: list[pd.DataFrame] = []
    numero = 0

    for mes in meses:
        ano_mes = [int(p) for p in mes.split("-")]
        dias_no_mes = (
            datetime(ano_mes[0] + (ano_mes[1] == 12), (ano_mes[1] % 12) + 1, 1) - timedelta(days=1)
        ).day

        por_contrato = rng.uniform(piso, teto, size=len(ids_de_contrato))
        quantidades = rng.poisson(por_contrato)
        total = int(quantidades.sum())
        if total == 0:
            continue

        contratos_do_mes = np.repeat(ids_de_contrato, quantidades)
        canais = rng.choice(CANAIS, size=total, p=normalizar(PESO_CANAL))

        # Funil encadeado, etapa por etapa.
        sorteio_contato = rng.random(total)
        chance_contato = np.array([TAXA_DE_CONTATO_POR_CANAL[c] for c in canais])
        # Contrato mais dificil contata menos: telefone velho, devedor que
        # evita. A dificuldade vem do produto.
        ajuste = np.array(
            [DIFICULDADE_POR_PRODUTO[produto_por_contrato[c]] for c in contratos_do_mes]
        )
        houve_contato = sorteio_contato < chance_contato * (1.15 - 0.3 * ajuste)

        sorteio_devedor = rng.random(total)
        chance_devedor = np.array([CHANCE_DE_SER_O_DEVEDOR[c] for c in canais])
        foi_cpc = houve_contato & (sorteio_devedor < chance_devedor)

        sorteio_promessa = rng.random(total)
        chance_promessa = np.array([CHANCE_DE_PROMESSA[c] for c in canais])
        houve_promessa = foi_cpc & (sorteio_promessa < chance_promessa)

        resultado = np.where(
            houve_promessa,
            ResultadoDoAcionamento.PROMESSA.value,
            np.where(
                foi_cpc,
                ResultadoDoAcionamento.CPC.value,
                np.where(
                    houve_contato,
                    ResultadoDoAcionamento.CONTATO_COM_TERCEIRO.value,
                    ResultadoDoAcionamento.SEM_CONTATO.value,
                ),
            ),
        )

        dias = rng.integers(1, dias_no_mes + 1, size=total)
        # Horario comercial, com pico no meio da tarde. Cobranca liga quando
        # a pessoa atende, e de madrugada e proibido.
        horas = np.clip(rng.normal(15, 3, size=total).astype(int), 8, 20)
        minutos = rng.integers(0, 60, size=total)

        # Duracao so faz sentido em voz. Nos outros canais e zero, e isso
        # precisa estar explicito: media de duracao sobre todos os canais
        # seria um numero sem significado.
        duracao = np.where(
            canais == "voz",
            np.where(houve_contato, rng.gamma(2.0, 45, size=total).astype(int), 0),
            0,
        )

        bloco = pd.DataFrame(
            {
                "id_acionamento": [f"AC{numero + i:09d}" for i in range(1, total + 1)],
                "data_hora": [
                    datetime(ano_mes[0], ano_mes[1], int(d), int(h), int(m))
                    for d, h, m in zip(dias, horas, minutos, strict=True)
                ],
                "competencia": mes,
                "id_contrato": contratos_do_mes,
                "canal": canais,
                "id_operador": np.where(
                    # Canal digital nao tem operador: e disparo automatico.
                    # Deixar um operador ali inflaria a produtividade dele.
                    np.isin(canais, ["digital", "SMS", "e-mail"]),
                    "",
                    rng.choice(ids_de_operador, size=total),
                ),
                "resultado": resultado,
                "duracao_segundos": duracao,
                "faixa_de_atraso": [faixa_por_contrato[c] for c in contratos_do_mes],
            }
        )
        numero += total
        blocos.append(bloco)

    return pd.concat(blocos, ignore_index=True)


def gerar_acordos(
    acionamentos: pd.DataFrame, contratos: pd.DataFrame, semente: Semente
) -> pd.DataFrame:
    """Gera acordos a partir das promessas.

    So vira acordo quem prometeu. Gerar acordo sem promessa quebraria o
    funil e faria a conversao passar de 100%.
    """
    rng = semente.derivar("acordos").numpy()
    promessas = acionamentos[
        acionamentos["resultado"] == ResultadoDoAcionamento.PROMESSA.value
    ].copy()
    if promessas.empty:
        return pd.DataFrame()

    virou_acordo = rng.random(len(promessas)) < CHANCE_DE_ACORDO
    fechados = promessas[virou_acordo].copy()
    if fechados.empty:
        return pd.DataFrame()

    saldo_por_contrato = dict(zip(contratos["id_contrato"], contratos["saldo"], strict=True))
    valores_originais = np.array([saldo_por_contrato[c] for c in fechados["id_contrato"]])

    descontos = []
    for faixa in fechados["faixa_de_atraso"]:
        piso, teto = DESCONTO_POR_FAIXA[faixa]
        descontos.append(float(rng.uniform(piso, teto)))
    descontos_em_reais = np.round(valores_originais * np.array(descontos), 2)
    valores_acordados = np.round(valores_originais - descontos_em_reais, 2)

    # Parcelamento: quanto maior a divida, mais parcelas. Dividir 300 reais
    # em 12 vezes nao acontece na pratica.
    parcelas = np.clip(
        (valores_acordados / 400).astype(int) + rng.integers(1, 4, size=len(fechados)),
        1,
        24,
    )

    # Acordo fechado alguns dias depois da promessa. Promessa que vira
    # acordo no mesmo instante nao existe: tem conferencia de dado e
    # emissao de boleto no meio.
    atraso_de_formalizacao = rng.integers(0, 4, size=len(fechados))
    data_do_acordo = pd.to_datetime(fechados["data_hora"]) + pd.to_timedelta(
        atraso_de_formalizacao, unit="D"
    )

    return pd.DataFrame(
        {
            "id_acordo": [f"AD{i:08d}" for i in range(1, len(fechados) + 1)],
            "id_contrato": fechados["id_contrato"].to_numpy(),
            "id_acionamento": fechados["id_acionamento"].to_numpy(),
            "id_operador": fechados["id_operador"].to_numpy(),
            "canal": fechados["canal"].to_numpy(),
            "data_acordo": data_do_acordo.dt.date.to_numpy(),
            "competencia": data_do_acordo.dt.strftime("%Y-%m").to_numpy(),
            "faixa_de_atraso": fechados["faixa_de_atraso"].to_numpy(),
            "valor_original": valores_originais,
            "desconto": descontos_em_reais,
            "valor_acordado": valores_acordados,
            "parcelas": parcelas,
            "status": StatusDoAcordo.EM_DIA.value,
        }
    )


def gerar_pagamentos(
    acordos: pd.DataFrame, semente: Semente, ultimo_mes: str
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Gera os pagamentos e atualiza o status dos acordos.

    Devolve os pagamentos e os acordos com o status corrigido: quem pagou
    tudo fica como pago, quem parou no meio fica quebrado, e quem ainda esta
    em dia continua em dia.

    A chance de pagar depende da faixa de origem, como no setor: acordo de
    contrato muito velho quebra mais.
    """
    if acordos.empty:
        return pd.DataFrame(), acordos

    rng = semente.derivar("pagamentos").numpy()
    acordos = acordos.copy()

    chance = np.array([CHANCE_DE_PAGAR_POR_FAIXA[f] for f in acordos["faixa_de_atraso"]])
    vai_honrar = rng.random(len(acordos)) < chance

    fim = datetime.strptime(ultimo_mes + "-01", "%Y-%m-%d")
    fim = datetime(fim.year + (fim.month == 12), (fim.month % 12) + 1, 1)

    linhas: list[dict[str, object]] = []
    status_final: list[str] = []
    numero = 0

    # Colunas lidas uma vez como lista: o itertuples devolve tupla sem tipo, e
    # o mypy nao consegue garantir que parcelas e numero.
    colunas = zip(
        acordos["id_acordo"].tolist(),
        acordos["id_contrato"].tolist(),
        acordos["parcelas"].astype(int).tolist(),
        acordos["valor_acordado"].astype(float).tolist(),
        pd.to_datetime(acordos["data_acordo"]).tolist(),
        strict=True,
    )
    for indice, (id_acordo, id_contrato, parcelas, valor_acordado, inicio) in enumerate(colunas):
        valor_da_parcela = round(valor_acordado / parcelas, 2)

        # Quem quebra costuma pagar a primeira e sumir. Essa e a forma
        # tipica: a entrada entra e o resto nao.
        pagas = parcelas if vai_honrar[indice] else int(rng.integers(0, max(parcelas // 2, 1) + 1))

        pagas_de_fato = 0
        for parcela in range(1, pagas + 1):
            vencimento = inicio + pd.DateOffset(months=parcela - 1)
            if vencimento >= fim:
                # Parcela que vence depois do fim da janela ainda nao
                # aconteceu. Gerar ela seria inventar o futuro.
                break
            # Pagamento cai perto do vencimento, as vezes antes, as vezes uns
            # dias depois.
            #
            # O max() com a data do acordo nao e detalhe. Sem ele, a primeira
            # parcela podia ser antecipada em dois dias e cair ANTES da
            # assinatura do acordo, o que nao existe. O teste de integridade
            # pegou isso: pagamento em 28/03 para acordo fechado em 30/03.
            atraso = int(rng.integers(-2, 6))
            data = max(vencimento + pd.Timedelta(days=atraso), inicio)
            if data >= fim:
                break
            numero += 1
            pagas_de_fato += 1
            linhas.append(
                {
                    "id_pagamento": f"PG{numero:09d}",
                    "id_acordo": id_acordo,
                    "id_contrato": id_contrato,
                    "numero_da_parcela": parcela,
                    "data_pagamento": data.date(),
                    "competencia": data.strftime("%Y-%m"),
                    "valor_pago": valor_da_parcela,
                }
            )

        if pagas_de_fato >= parcelas:
            status_final.append(StatusDoAcordo.PAGO.value)
        elif not vai_honrar[indice] and pagas_de_fato < parcelas:
            # Quebrado so depois de passar do vencimento da proxima parcela.
            # Antes disso o acordo ainda esta em dia, so nao venceu.
            proximo = inicio + pd.DateOffset(months=pagas_de_fato)
            status_final.append(
                StatusDoAcordo.QUEBRADO.value if proximo < fim else StatusDoAcordo.EM_DIA.value
            )
        else:
            status_final.append(StatusDoAcordo.EM_DIA.value)

    acordos["status"] = status_final
    return pd.DataFrame(linhas), acordos


def injetar_falhas(
    base: dict[str, pd.DataFrame], parametros: ParametrosDaCarteira, semente: Semente
) -> tuple[dict[str, pd.DataFrame], list[FalhaInjetada]]:
    """Suja a base de proposito, e registra o que sujou.

    Cada falha abaixo acontece de verdade em extracao de sistema de
    cobranca, e cada uma tem um teste provando que a camada silver detecta e
    separa a linha com o motivo escrito.
    """
    rng = semente.derivar("falhas").numpy()
    falhas: list[FalhaInjetada] = []
    fracao = parametros.fracao_de_falhas

    acionamentos = base["fato_acionamento"].copy()
    total = len(acionamentos)

    # 1. Data no futuro. Acontece quando o relogio do servidor esta errado
    # ou quando alguem digita o ano errado num ajuste manual.
    quantidade = max(int(total * fracao * 0.3), 1)
    alvos = rng.choice(total, size=quantidade, replace=False)
    acionamentos.loc[acionamentos.index[alvos], "data_hora"] = datetime(2099, 1, 1, 12)
    falhas.append(
        FalhaInjetada("data_invalida", "fato_acionamento", quantidade, "data no ano de 2099")
    )

    # 2. Duracao negativa. Vem de calculo de diferenca entre carimbos de
    # tempo quando a chamada atravessa a virada do dia.
    quantidade = max(int(total * fracao * 0.2), 1)
    alvos = rng.choice(total, size=quantidade, replace=False)
    acionamentos.loc[acionamentos.index[alvos], "duracao_segundos"] = -1
    falhas.append(
        FalhaInjetada("duracao_negativa", "fato_acionamento", quantidade, "duracao de -1 segundo")
    )

    # 3. Operador que nao existe na dimensao. Classico de extracao feita em
    # momentos diferentes: o operador foi desligado e sumiu do cadastro,
    # mas os acionamentos dele continuam na fato.
    quantidade = max(int(total * fracao * 0.15), 1)
    alvos = rng.choice(total, size=quantidade, replace=False)
    acionamentos.loc[acionamentos.index[alvos], "id_operador"] = "OP9999"
    falhas.append(
        FalhaInjetada(
            "operador_inexistente",
            "fato_acionamento",
            quantidade,
            "id_operador OP9999, fora da dimensao",
        )
    )

    # 4. Resultado com grafia diferente. Vem de sistema que mudou de versao
    # e passou a gravar o texto de outro jeito.
    quantidade = max(int(total * fracao * 0.2), 1)
    alvos = rng.choice(total, size=quantidade, replace=False)
    acionamentos.loc[acionamentos.index[alvos], "resultado"] = "CPC "
    falhas.append(
        FalhaInjetada(
            "grafia_do_resultado", "fato_acionamento", quantidade, "resultado com espaco no fim"
        )
    )

    # 5. Linha duplicada inteira. Reprocessamento de carga que rodou duas
    # vezes. Esta e a falha mais perigosa: ela nao parece erro, parece
    # volume, e infla todo indicador de atividade.
    quantidade = max(int(total * fracao * 0.15), 1)
    alvos = rng.choice(total, size=quantidade, replace=False)
    duplicadas = acionamentos.iloc[alvos].copy()
    acionamentos = pd.concat([acionamentos, duplicadas], ignore_index=True)
    falhas.append(
        FalhaInjetada("linha_duplicada", "fato_acionamento", quantidade, "id_acionamento repetido")
    )

    base["fato_acionamento"] = acionamentos

    # 6. Acordo sem contrato correspondente.
    acordos = base["fato_acordo"].copy()
    if not acordos.empty:
        quantidade = max(int(len(acordos) * fracao * 0.5), 1)
        alvos = rng.choice(len(acordos), size=quantidade, replace=False)
        acordos.loc[acordos.index[alvos], "id_contrato"] = "CT9999999"
        falhas.append(
            FalhaInjetada(
                "contrato_inexistente",
                "fato_acordo",
                quantidade,
                "id_contrato CT9999999, fora da dimensao",
            )
        )

        # 7. Valor acordado maior que o original, o que nao faz sentido:
        # acordo da desconto, nao acrescimo. Vem de erro de sinal.
        quantidade = max(int(len(acordos) * fracao * 0.3), 1)
        alvos = rng.choice(len(acordos), size=quantidade, replace=False)
        acordos.loc[acordos.index[alvos], "valor_acordado"] = (
            acordos.loc[acordos.index[alvos], "valor_original"] * 1.5
        )
        falhas.append(
            FalhaInjetada(
                "valor_maior_que_original",
                "fato_acordo",
                quantidade,
                "valor acordado 50% acima do original",
            )
        )
        base["fato_acordo"] = acordos

    # 8. Pagamento negativo, que seria estorno gravado errado.
    pagamentos = base["fato_pagamento"].copy()
    if not pagamentos.empty:
        quantidade = max(int(len(pagamentos) * fracao * 0.4), 1)
        alvos = rng.choice(len(pagamentos), size=quantidade, replace=False)
        pagamentos.loc[pagamentos.index[alvos], "valor_pago"] *= -1
        falhas.append(
            FalhaInjetada("pagamento_negativo", "fato_pagamento", quantidade, "valor_pago negativo")
        )
        base["fato_pagamento"] = pagamentos

    return base, falhas


def gerar(
    parametros: ParametrosDaCarteira | None = None,
    semente: Semente | None = None,
    *,
    com_falhas: bool = True,
) -> BaseGerada:
    """Gera a base inteira.

    ``com_falhas=False`` produz a base limpa, usada pelo teste que confere
    que a camada silver nao rejeita linha boa.
    """
    parametros = parametros or ParametrosDaCarteira()
    parametros.conferir()
    semente = semente or Semente()

    from shared.calendario import montar as montar_calendario

    operadores = gerar_operadores(semente)
    contratos = gerar_contratos(parametros, semente)
    acionamentos = gerar_acionamentos(contratos, operadores, parametros, semente)
    acordos = gerar_acordos(acionamentos, contratos, semente)

    meses = _meses(parametros.mes_inicial, parametros.meses)
    pagamentos, acordos = gerar_pagamentos(acordos, semente, meses[-1])

    inicio = datetime.strptime(meses[0] + "-01", "%Y-%m-%d").date()
    fim_mes = datetime.strptime(meses[-1] + "-01", "%Y-%m-%d")
    fim = (
        datetime(fim_mes.year + (fim_mes.month == 12), (fim_mes.month % 12) + 1, 1)
        - timedelta(days=1)
    ).date()
    # O acordo é fechado dias depois do contato, então o último acordo pode
    # cair no mês seguinte ao período. A tabela de datas precisa cobrir toda
    # data que aparece numa fato: senão a chave estrangeira do banco recusa a
    # carga e o DAX perde o acordo na inteligência de tempo.
    datas_das_fatos = [
        pd.to_datetime(acionamentos["data_hora"]).max(),
        pd.to_datetime(acordos["data_acordo"]).max(),
        pd.to_datetime(pagamentos["data_pagamento"]).max(),
    ]
    ultima = max(d.date() for d in datas_das_fatos if pd.notna(d))
    calendario = montar_calendario(inicio, max(fim, ultima))

    tabelas = {
        "fato_acionamento": acionamentos,
        "fato_acordo": acordos,
        "fato_pagamento": pagamentos,
        "dim_contrato": contratos,
        "dim_operador": operadores,
        "dim_calendario": calendario,
    }

    falhas: list[FalhaInjetada] = []
    if com_falhas:
        tabelas, falhas = injetar_falhas(tabelas, parametros, semente)

    _log.info(
        "base gerada",
        extra={
            "acionamentos": len(tabelas["fato_acionamento"]),
            "acordos": len(tabelas["fato_acordo"]),
            "pagamentos": len(tabelas["fato_pagamento"]),
            "falhas": sum(f.quantidade for f in falhas),
        },
    )

    return BaseGerada(
        fato_acionamento=tabelas["fato_acionamento"],
        fato_acordo=tabelas["fato_acordo"],
        fato_pagamento=tabelas["fato_pagamento"],
        dim_contrato=tabelas["dim_contrato"],
        dim_operador=tabelas["dim_operador"],
        dim_calendario=tabelas["dim_calendario"],
        falhas=falhas,
    )


def horas_logadas(
    acionamentos: pd.DataFrame, operadores: pd.DataFrame, semente: Semente
) -> pd.Series:
    """Horas logadas por operador no periodo.

    Gerada a partir dos dias em que o operador de fato acionou, e nao da
    jornada contratada: quem entrou em agosto nao tem hora de janeiro, e
    dividir a producao dele pelo ano inteiro o faria parecer improdutivo.
    """
    _ = semente
    if acionamentos.empty:
        return pd.Series(dtype="float64")

    com_operador = acionamentos[acionamentos["id_operador"].astype(str) != ""]
    dias_por_operador = (
        com_operador.assign(dia=pd.to_datetime(com_operador["data_hora"]).dt.date)
        .groupby("id_operador")["dia"]
        .nunique()
    )
    rng = Semente(semente.valor).derivar("horas").numpy()
    piso, teto = HORAS_LOGADAS_POR_DIA
    horas_por_dia = rng.uniform(piso, teto, size=len(dias_por_operador))
    resultado = pd.Series(
        (dias_por_operador.to_numpy() * horas_por_dia).round(1),
        index=dias_por_operador.index,
    )
    _ = operadores
    return resultado


def listar_canais() -> Sequence[str]:
    return CANAIS


def gerar_permissoes(operadores: pd.DataFrame) -> pd.DataFrame:
    """Cadastro de acesso de exemplo para o RLS: um supervisor por equipe,
    um gerente por site e uma conta de diretoria.

    Os e-mails sao os dos supervisores ficticios, mais dois enderecos no
    dominio reservado `.test`, que nao entrega mensagem para ninguem.
    """
    supervisores = (
        operadores[["email_supervisor", "equipe"]]
        .drop_duplicates()
        .rename(columns={"email_supervisor": "email"})
        .assign(nivel_de_acesso="supervisor", site=None)
    )
    gerentes = pd.DataFrame(
        {
            "email": [
                f"gerente.{site.lower().replace(' ', '')}@exemplo.test"
                for site in sorted(operadores["site"].unique())
            ],
            "nivel_de_acesso": "gerente",
            "equipe": None,
            "site": sorted(operadores["site"].unique()),
        }
    )
    diretoria = pd.DataFrame(
        [
            {
                "email": "diretoria@exemplo.test",
                "nivel_de_acesso": "diretoria",
                "equipe": None,
                "site": None,
            }
        ]
    )
    colunas = ["email", "nivel_de_acesso", "equipe", "site"]
    return pd.concat(
        [supervisores[colunas], gerentes[colunas], diretoria[colunas]], ignore_index=True
    )
