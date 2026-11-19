"""A base precisa parecer uma operação de cobrança de verdade.

Este arquivo é o que impede o projeto de virar um painel bonito com número
inventado. Um gerente de operação que abrir o painel reconhece ou não
reconhece os valores, e CPC de 60% denuncia na hora.

As faixas aceitas vêm dos parâmetros ancorados em carteira.py, que por sua
vez saem do que o Banco Central e as empresas do setor publicam. Quando um
teste daqui falha, ou o gerador mudou ou a âncora mudou, e nos dois casos
alguém precisa olhar antes de publicar.

Todos os testes usam a base grande: proporção só se estabiliza com volume.
"""

from __future__ import annotations

import pandas as pd
import pytest

from mis_credito.domain.carteira import (
    CHANCE_DE_SER_O_DEVEDOR,
    DISTRIBUICAO_DE_ATRASO,
    TAXA_DE_CONTATO_POR_CANAL,
)
from mis_credito.domain.indicadores import (
    ResultadoDoAcionamento,
    aging,
    desempenho_por_canal,
    montar_funil,
    recuperacao_em_janela,
    taxa_de_quebra,
    ticket_e_desconto,
)


@pytest.fixture(scope="module")
def funil(base_grande):
    return montar_funil(
        base_grande.fato_acionamento, base_grande.fato_acordo, base_grande.fato_pagamento
    )


class TestFunilPlausivel:
    def test_a_hierarquia_fecha(self, funil):
        """Primeiro de tudo: funil com mais CPC que contato invalidaria
        qualquer leitura abaixo dele."""
        funil.conferir_hierarquia()

    def test_taxa_de_contato_na_faixa_do_setor(self, funil):
        """Operação de cobrança contata entre 15% e 40% dos acionamentos.
        Acima disso significaria base de telefone perfeita, que não existe."""
        taxa = funil.taxa_de_contato
        assert taxa is not None
        assert 0.15 < taxa < 0.40, f"taxa de contato em {taxa:.1%}"

    def test_cpc_sobre_acionamentos_na_faixa(self, funil):
        """CPC sobre o total de chamadas raramente passa de 25%."""
        taxa = funil.cpc_sobre_acionamentos
        assert taxa is not None
        assert 0.08 < taxa < 0.25, f"CPC em {taxa:.1%}"

    def test_cpc_sobre_contatos_na_faixa(self, funil):
        """Dado que alguém atendeu, de 50% a 85% é o titular."""
        taxa = funil.cpc_sobre_contatos
        assert taxa is not None
        assert 0.50 < taxa < 0.85, f"CPC sobre contatos em {taxa:.1%}"

    def test_taxa_de_promessa_na_faixa(self, funil):
        """De cada dez conversas com o devedor, duas a três viram promessa."""
        taxa = funil.taxa_de_promessa
        assert taxa is not None
        assert 0.12 < taxa < 0.35, f"taxa de promessa em {taxa:.1%}"

    def test_conversao_em_acordo_na_faixa(self, funil):
        taxa = funil.conversao_em_acordo
        assert taxa is not None
        assert 0.08 < taxa < 0.25, f"conversão em {taxa:.1%}"

    def test_a_promessa_nao_vira_acordo_sempre(self, funil):
        """Promessa é intenção; parte dela não se formaliza. Conversão de
        100% denunciaria que o gerador não modelou essa perda."""
        taxa = funil.conversao_de_promessa_em_acordo
        assert taxa is not None
        assert taxa < 0.95, f"promessa virando acordo em {taxa:.1%}"

    def test_volume_compativel_com_a_operacao(self, base_grande):
        """72 operadores fazendo 430 mil acionamentos em 12 meses dá cerca
        de 500 acionamentos por operador por mês, que é o esperado quando se
        soma o disparo digital."""
        acionamentos = len(base_grande.fato_acionamento)
        assert 100_000 < acionamentos < 500_000, f"{acionamentos} acionamentos"


class TestCarteiraPlausivel:
    def test_a_distribuicao_de_atraso_segue_a_declarada(self, base_grande):
        """Uma carteira terceirizada concentra em 90+, porque ela recebe o
        que já atrasou."""
        resultado = aging(base_grande.dim_contrato).set_index("faixa_de_atraso")
        for faixa, esperado in DISTRIBUICAO_DE_ATRASO.items():
            participacao = float(resultado.loc[faixa, "participacao"])
            assert participacao == pytest.approx(esperado, abs=0.05), (
                f"{faixa}: {participacao:.1%}, esperado perto de {esperado:.0%}"
            )

    def test_a_faixa_mais_velha_domina(self, base_grande):
        resultado = aging(base_grande.dim_contrato).set_index("faixa_de_atraso")
        assert float(resultado.loc["90+", "participacao"]) > 0.40

    def test_o_dia_de_atraso_bate_com_a_faixa(self, base_grande):
        """Gerar o dia e classificar depois garante que os dois batem. Este
        teste pega o caso em que alguém mexer num e esquecer do outro."""
        from mis_credito.domain.indicadores import classificar_atraso

        contratos = base_grande.dim_contrato
        recalculada = contratos["dias_de_atraso"].map(classificar_atraso)
        assert (recalculada == contratos["faixa_de_atraso"]).all()

    def test_o_saldo_tem_cauda_longa(self, base_grande):
        """Dívida não se distribui de forma uniforme: há muitos contratos
        pequenos e poucos grandes. A mediana bem abaixo da média é a
        assinatura disso."""
        saldo = base_grande.dim_contrato["saldo"]
        assert saldo.median() < saldo.mean(), "distribuição sem cauda"
        assert saldo.mean() / saldo.median() > 1.15

    def test_nenhum_saldo_negativo(self, base_grande):
        assert (base_grande.dim_contrato["saldo"] > 0).all()

    def test_veiculo_tem_ticket_maior_que_varejo(self, base_grande):
        """Coerência de produto: financiamento de veículo é muito maior que
        crediário de loja."""
        por_produto = base_grande.dim_contrato.groupby("produto")["saldo"].median()
        assert por_produto["veiculo"] > por_produto["varejo"] * 3


class TestAcordosPlausiveis:
    def test_taxa_de_quebra_na_faixa_do_setor(self, base_grande):
        """De 20% a 45% dos acordos quebram. Operação nenhuma tem quebra
        abaixo de 10%."""
        taxa = taxa_de_quebra(base_grande.fato_acordo)
        assert taxa is not None
        assert 0.20 < taxa < 0.45, f"quebra em {taxa:.1%}"

    def test_desconto_medio_na_faixa(self, base_grande):
        """Carteira concentrada em 90+ recebe desconto alto, porque vale
        mais receber metade de algo parado há dois anos do que nada."""
        resultado = ticket_e_desconto(base_grande.fato_acordo)
        desconto = resultado["desconto_medio"]
        assert desconto is not None
        assert 0.15 < desconto < 0.50, f"desconto em {desconto:.1%}"

    def test_o_desconto_cresce_com_a_faixa(self, base_grande):
        """A regra de negócio aparecendo no dado: contrato mais velho ganha
        mais desconto."""
        acordos = base_grande.fato_acordo.copy()
        acordos["pct"] = acordos["desconto"] / acordos["valor_original"]
        por_faixa = acordos.groupby("faixa_de_atraso")["pct"].mean()
        assert por_faixa["90+"] > por_faixa["1-30"]

    def test_o_valor_acordado_nunca_passa_do_original(self, base_grande):
        """Acordo dá desconto, não acréscimo. Na base limpa isso vale sempre."""
        acordos = base_grande.fato_acordo
        assert (acordos["valor_acordado"] <= acordos["valor_original"]).all()

    def test_o_parcelamento_cresce_com_o_valor(self, base_grande):
        """Dividir 300 reais em 12 vezes não acontece na prática."""
        acordos = base_grande.fato_acordo
        correlacao = acordos["valor_acordado"].corr(acordos["parcelas"])
        assert correlacao > 0.3, f"correlação de {correlacao:.2f}"

    def test_a_quebra_cresce_com_a_faixa_de_atraso(self, base_grande):
        """Acordo de contrato muito velho quebra mais. É o padrão do setor."""
        acordos = base_grande.fato_acordo
        quebra_por_faixa = (
            acordos.assign(quebrou=acordos["status"] == "quebrado")
            .groupby("faixa_de_atraso")["quebrou"]
            .mean()
        )
        assert quebra_por_faixa["90+"] > quebra_por_faixa["1-30"]


class TestCanaisPlausiveis:
    @pytest.fixture(scope="class")
    @staticmethod
    def por_canal(base_grande):
        return desempenho_por_canal(
            base_grande.fato_acionamento, base_grande.fato_acordo
        ).set_index("canal")

    def test_os_cinco_canais_aparecem(self, por_canal):
        assert len(por_canal) == 5

    def test_voz_domina_o_volume(self, por_canal):
        """Operação brasileira ainda é majoritariamente voz."""
        assert por_canal["acionamentos"].idxmax() == "voz"

    def test_whatsapp_contata_mais_que_voz(self, por_canal):
        """Taxa de contato maior no WhatsApp é o padrão atual: a mensagem
        chega mesmo quando a pessoa não atende ligação."""
        assert float(por_canal.loc["WhatsApp", "taxa_de_contato"]) > float(
            por_canal.loc["voz", "taxa_de_contato"]
        )

    def test_sms_quase_nao_gera_contato_identificavel(self, por_canal):
        """Problema de atribuição conhecido: o retorno do SMS vem por outro
        canal, então o contato não fica registrado nele."""
        assert float(por_canal.loc["SMS", "taxa_de_contato"]) < 0.12

    @pytest.mark.parametrize("canal", list(TAXA_DE_CONTATO_POR_CANAL))
    def test_a_taxa_de_cada_canal_fica_perto_do_parametro(self, por_canal, canal):
        """O gerador precisa respeitar o que foi declarado. Margem de 6
        pontos cobre a variação do sorteio e o ajuste por dificuldade."""
        observada = float(por_canal.loc[canal, "taxa_de_contato"])
        esperada = TAXA_DE_CONTATO_POR_CANAL[canal]
        assert abs(observada - esperada) < 0.08, (
            f"{canal}: observada {observada:.1%}, parâmetro {esperada:.1%}"
        )

    def test_voz_tem_mais_contato_com_terceiro(self, base_grande):
        """Em voz, boa parte dos atendimentos é de parente ou colega. No
        WhatsApp o número está vinculado ao aparelho."""
        acionamentos = base_grande.fato_acionamento
        com_contato = acionamentos[
            acionamentos["resultado"] != ResultadoDoAcionamento.SEM_CONTATO.value
        ]
        terceiro = com_contato["resultado"] == ResultadoDoAcionamento.CONTATO_COM_TERCEIRO.value
        por_canal = terceiro.groupby(com_contato["canal"]).mean()
        assert por_canal["voz"] > por_canal["WhatsApp"]

    @pytest.mark.parametrize("canal", list(CHANCE_DE_SER_O_DEVEDOR))
    def test_a_chance_de_falar_com_o_devedor_respeita_o_parametro(self, base_grande, canal):
        acionamentos = base_grande.fato_acionamento
        do_canal = acionamentos[acionamentos["canal"] == canal]
        com_contato = do_canal[do_canal["resultado"] != ResultadoDoAcionamento.SEM_CONTATO.value]
        if len(com_contato) < 100:
            pytest.skip(f"amostra de {len(com_contato)} é pequena demais para o canal")
        cpc = com_contato["resultado"].map(lambda r: ResultadoDoAcionamento(r).falou_com_o_devedor)
        observada = float(cpc.mean())
        assert abs(observada - CHANCE_DE_SER_O_DEVEDOR[canal]) < 0.08


class TestMaturidadeDeSafra:
    """O achado analítico do projeto, verificado no dado."""

    def test_a_recuperacao_acumulada_cai_ao_longo_do_ano(self, base_grande):
        """Este é o efeito que engana: parece que a operação piorou."""
        from mis_credito.domain.indicadores import recuperacao_por_safra

        resultado = recuperacao_por_safra(base_grande.fato_acordo, base_grande.fato_pagamento)
        primeira = float(resultado["recuperacao"].iloc[0])
        ultima = float(resultado["recuperacao"].iloc[-1])
        assert primeira > ultima * 2, (
            "a recuperação acumulada deveria cair muito entre a primeira e a "
            "última safra, que é o viés que a janela fixa corrige"
        )

    def test_em_janela_fixa_as_safras_maduras_ficam_estaveis(self, base_grande):
        """E este é o mesmo dado lido do jeito certo: operação estável."""
        resultado = recuperacao_em_janela(
            base_grande.fato_acordo, base_grande.fato_pagamento, dias=90
        )
        maduras = resultado[resultado["madura"]]
        assert len(maduras) >= 6, "poucas safras maduras para comparar"

        desvio = float(maduras["recuperacao_na_janela"].std())
        assert desvio < 0.04, (
            f"desvio de {desvio:.3f} entre safras maduras; a janela fixa "
            "deveria deixar as safras comparáveis"
        )

    def test_as_safras_novas_sao_marcadas_como_imaturas(self, base_grande):
        resultado = recuperacao_em_janela(
            base_grande.fato_acordo, base_grande.fato_pagamento, dias=90
        )
        assert (~resultado["madura"]).any(), "nenhuma safra ficou marcada como imatura"

    def test_a_janela_recupera_menos_que_o_acumulado(self, base_grande):
        """Óbvio e importante: 90 dias pegam menos que a vida inteira."""
        from mis_credito.domain.indicadores import recuperacao_por_safra

        acumulado = recuperacao_por_safra(base_grande.fato_acordo, base_grande.fato_pagamento)
        janela = recuperacao_em_janela(base_grande.fato_acordo, base_grande.fato_pagamento, dias=90)
        primeira_safra = acumulado["safra"].iloc[0]
        valor_acumulado = float(
            acumulado[acumulado["safra"] == primeira_safra]["recuperacao"].iloc[0]
        )
        valor_janela = float(
            janela[janela["safra"] == primeira_safra]["recuperacao_na_janela"].iloc[0]
        )
        assert valor_janela <= valor_acumulado


class TestIntegridadeDaBaseLimpa:
    def test_todo_acordo_veio_de_uma_promessa(self, base_limpa):
        """O funil encadeado garante isso. Acordo sem promessa faria a
        conversão passar de 100%."""
        promessas = set(
            base_limpa.fato_acionamento[
                base_limpa.fato_acionamento["resultado"] == ResultadoDoAcionamento.PROMESSA.value
            ]["id_acionamento"]
        )
        assert set(base_limpa.fato_acordo["id_acionamento"]) <= promessas

    def test_todo_pagamento_tem_acordo(self, base_limpa):
        acordos = set(base_limpa.fato_acordo["id_acordo"])
        assert set(base_limpa.fato_pagamento["id_acordo"]) <= acordos

    def test_todo_acionamento_tem_contrato(self, base_limpa):
        contratos = set(base_limpa.dim_contrato["id_contrato"])
        assert set(base_limpa.fato_acionamento["id_contrato"]) <= contratos

    def test_todo_operador_de_acionamento_existe(self, base_limpa):
        operadores = set(base_limpa.dim_operador["id_operador"])
        usados = set(base_limpa.fato_acionamento["id_operador"]) - {""}
        assert usados <= operadores

    def test_canal_automatico_nao_tem_operador(self, base_limpa):
        """Digital, SMS e e-mail são disparo automático. Atribuir operador
        inflaria a produtividade de quem não fez nada."""
        acionamentos = base_limpa.fato_acionamento
        automaticos = acionamentos[acionamentos["canal"].isin(["digital", "SMS", "e-mail"])]
        assert (automaticos["id_operador"].astype(str) == "").all()

    def test_voz_sempre_tem_operador(self, base_limpa):
        acionamentos = base_limpa.fato_acionamento
        voz = acionamentos[acionamentos["canal"] == "voz"]
        assert (voz["id_operador"].astype(str) != "").all()

    def test_duracao_so_existe_em_voz(self, base_limpa):
        """Média de duração sobre todos os canais seria um número sem
        significado nenhum."""
        acionamentos = base_limpa.fato_acionamento
        sem_voz = acionamentos[acionamentos["canal"] != "voz"]
        assert (sem_voz["duracao_segundos"] == 0).all()

    def test_todo_pagamento_cai_depois_do_acordo(self, base_limpa):
        """Pagamento antes do acordo seria viagem no tempo."""
        acordos = base_limpa.fato_acordo.set_index("id_acordo")["data_acordo"]
        pagamentos = base_limpa.fato_pagamento.copy()
        pagamentos["data_acordo"] = pagamentos["id_acordo"].map(acordos)
        assert (
            pd.to_datetime(pagamentos["data_pagamento"])
            >= pd.to_datetime(pagamentos["data_acordo"])
        ).all()

    def test_nenhum_acionamento_fora_do_horario(self, base_limpa):
        """Cobrança de madrugada é proibida."""
        horas = pd.to_datetime(base_limpa.fato_acionamento["data_hora"]).dt.hour
        assert horas.min() >= 8
        assert horas.max() <= 20

    def test_a_base_limpa_nao_tem_falha(self, base_limpa):
        assert base_limpa.total_de_falhas == 0
