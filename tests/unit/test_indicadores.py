"""Testes dos dez indicadores de cobrança.

Todos os valores esperados aqui foram calculados no papel a partir das
fixtures, e a conta está no comentário. Esta é a camada que vai passar por
teste de mutação: se um operador de comparação mudar e nenhum teste quebrar,
o teste não serve.
"""

from __future__ import annotations

import pandas as pd
import pytest
from hypothesis import assume, given
from hypothesis import strategies as st

from mis_credito.domain.indicadores import (
    FAIXAS_DE_ATRASO,
    Canal,
    Funil,
    ResultadoDoAcionamento,
    StatusDoAcordo,
    aging,
    classificar_atraso,
    desempenho_por_canal,
    montar_funil,
    produtividade,
    recuperacao_em_janela,
    recuperacao_por_safra,
    roll_rate,
    taxa_de_quebra,
    ticket_e_desconto,
)


class TestResultadoDoAcionamento:
    """A hierarquia do funil mora nesta enum."""

    def test_sem_contato_nao_e_contato(self):
        assert ResultadoDoAcionamento.SEM_CONTATO.houve_contato is False

    @pytest.mark.parametrize(
        "resultado",
        [
            ResultadoDoAcionamento.CONTATO_COM_TERCEIRO,
            ResultadoDoAcionamento.CPC,
            ResultadoDoAcionamento.PROMESSA,
        ],
    )
    def test_os_outros_tres_sao_contato(self, resultado):
        assert resultado.houve_contato is True

    def test_contato_com_terceiro_nao_e_cpc(self):
        """A distinção que define o indicador: falar com o vizinho não é CPC."""
        assert ResultadoDoAcionamento.CONTATO_COM_TERCEIRO.falou_com_o_devedor is False

    @pytest.mark.parametrize(
        "resultado", [ResultadoDoAcionamento.CPC, ResultadoDoAcionamento.PROMESSA]
    )
    def test_cpc_e_promessa_falaram_com_o_devedor(self, resultado):
        assert resultado.falou_com_o_devedor is True

    def test_promessa_implica_cpc(self):
        """Quem prometeu necessariamente falou com o devedor."""
        assert ResultadoDoAcionamento.PROMESSA.falou_com_o_devedor
        assert ResultadoDoAcionamento.PROMESSA.houve_contato

    def test_o_valor_sobrevive_ao_texto(self):
        assert ResultadoDoAcionamento("CPC") is ResultadoDoAcionamento.CPC
        assert f"{ResultadoDoAcionamento.CPC}" == "CPC"

    def test_sao_quatro_resultados(self):
        assert len(list(ResultadoDoAcionamento)) == 4


class TestClassificarAtraso:
    @pytest.mark.parametrize(
        ("dias", "faixa"),
        [
            (1, "1-30"),
            (15, "1-30"),
            (30, "1-30"),
            (31, "31-60"),
            (45, "31-60"),
            (60, "31-60"),
            (61, "61-90"),
            (75, "61-90"),
            (90, "61-90"),
            (91, "90+"),
            (180, "90+"),
            (900, "90+"),
        ],
    )
    def test_cada_faixa(self, dias, faixa):
        assert classificar_atraso(dias) == faixa

    @pytest.mark.parametrize("dias", [0, -1, -100])
    def test_sem_atraso_nao_entra_em_faixa(self, dias):
        """Devolver "1-30" aqui classificaria como inadimplente quem está em dia."""
        assert classificar_atraso(dias) == "em dia"

    def test_atraso_absurdo_cai_na_ultima(self):
        assert classificar_atraso(99_999) == "90+"

    @given(st.integers(min_value=1, max_value=5000))
    def test_todo_atraso_positivo_cai_em_alguma_faixa(self, dias: int):
        nomes = {nome for nome, _, _ in FAIXAS_DE_ATRASO}
        assert classificar_atraso(dias) in nomes

    @given(st.integers(min_value=1, max_value=5000))
    def test_a_faixa_nunca_diminui_com_mais_atraso(self, dias: int):
        """Monotonicidade: mais dias nunca devolve faixa mais nova."""
        ordem = {nome: i for i, (nome, _, _) in enumerate(FAIXAS_DE_ATRASO)}
        assert ordem[classificar_atraso(dias)] <= ordem[classificar_atraso(dias + 60)]


class TestFunil:
    """Composição da fixture: 10 acionamentos, 6 contatos, 4 CPC, 2 promessas."""

    @pytest.fixture
    def funil(self, acionamentos_na_mao, acordos_na_mao, pagamentos_na_mao):
        return montar_funil(acionamentos_na_mao, acordos_na_mao, pagamentos_na_mao)

    def test_conta_os_acionamentos(self, funil):
        assert funil.acionamentos == 10

    def test_conta_os_contatos(self, funil):
        """6 = 2 promessas + 2 CPC + 2 contatos com terceiro."""
        assert funil.contatos == 6

    def test_conta_o_cpc(self, funil):
        """4 = 2 promessas + 2 CPC. Contato com terceiro não entra."""
        assert funil.cpc == 4

    def test_conta_as_promessas(self, funil):
        assert funil.promessas == 2

    def test_conta_os_acordos_por_chave_distinta(self, funil):
        assert funil.acordos == 2

    def test_conta_os_pagamentos_por_acordo_distinto(self, funil):
        """3 pagamentos, mas de 2 acordos. Contar linha inflaria."""
        assert funil.pagamentos == 2

    def test_taxa_de_contato(self, funil):
        """6 / 10 = 60%."""
        assert funil.taxa_de_contato == pytest.approx(0.60)

    def test_cpc_sobre_acionamentos(self, funil):
        """4 / 10 = 40%."""
        assert funil.cpc_sobre_acionamentos == pytest.approx(0.40)

    def test_cpc_sobre_contatos(self, funil):
        """4 / 6 = 66,67%. Mesmo nome no mercado, número bem diferente."""
        assert funil.cpc_sobre_contatos == pytest.approx(0.6667, abs=0.0001)

    def test_as_duas_definicoes_de_cpc_divergem(self, funil):
        """É por isso que o denominador está no nome da função."""
        assert funil.cpc_sobre_acionamentos != funil.cpc_sobre_contatos

    def test_taxa_de_promessa(self, funil):
        """2 / 4 = 50%. Sobre CPC, não sobre acionamentos."""
        assert funil.taxa_de_promessa == pytest.approx(0.50)

    def test_conversao_em_acordo(self, funil):
        """2 / 4 = 50%."""
        assert funil.conversao_em_acordo == pytest.approx(0.50)

    def test_conversao_de_promessa_em_acordo(self, funil):
        """2 / 2 = 100%."""
        assert funil.conversao_de_promessa_em_acordo == pytest.approx(1.0)

    def test_taxa_de_pagamento(self, funil):
        assert funil.taxa_de_pagamento == pytest.approx(1.0)

    def test_hierarquia_valida_passa(self, funil):
        funil.conferir_hierarquia()


class TestFunilInconsistente:
    """Funil quebrado precisa estourar, não devolver taxa acima de 100%."""

    def test_mais_cpc_que_contato_levanta_erro(self):
        quebrado = Funil(acionamentos=10, contatos=3, cpc=5, promessas=1, acordos=1, pagamentos=1)
        with pytest.raises(ValueError, match="funil inconsistente"):
            quebrado.conferir_hierarquia()

    def test_mais_contato_que_acionamento_levanta_erro(self):
        quebrado = Funil(acionamentos=5, contatos=8, cpc=3, promessas=1, acordos=1, pagamentos=1)
        with pytest.raises(ValueError, match=r"contatos.*acionamentos"):
            quebrado.conferir_hierarquia()

    def test_mais_promessa_que_cpc_levanta_erro(self):
        quebrado = Funil(acionamentos=10, contatos=8, cpc=3, promessas=5, acordos=1, pagamentos=1)
        with pytest.raises(ValueError, match=r"promessas.*cpc"):
            quebrado.conferir_hierarquia()

    def test_a_mensagem_mostra_os_dois_numeros(self):
        quebrado = Funil(acionamentos=10, contatos=3, cpc=7, promessas=1, acordos=1, pagamentos=1)
        with pytest.raises(ValueError, match=r"7.*3"):
            quebrado.conferir_hierarquia()


class TestFunilVazio:
    @pytest.fixture
    def vazio(self):
        return Funil(0, 0, 0, 0, 0, 0)

    @pytest.mark.parametrize(
        "propriedade",
        [
            "taxa_de_contato",
            "cpc_sobre_acionamentos",
            "cpc_sobre_contatos",
            "taxa_de_promessa",
            "conversao_em_acordo",
            "taxa_de_pagamento",
        ],
    )
    def test_toda_taxa_devolve_vazio_e_nao_zero(self, vazio, propriedade):
        """Zero significaria desempenho péssimo; vazio significa sem base."""
        assert getattr(vazio, propriedade) is None

    def test_a_hierarquia_de_um_funil_vazio_e_valida(self, vazio):
        vazio.conferir_hierarquia()


class TestTaxaDeQuebra:
    def test_um_de_dois_da_cinquenta_por_cento(self, acordos_na_mao):
        assert taxa_de_quebra(acordos_na_mao) == pytest.approx(0.50)

    def test_nenhum_quebrado_da_zero(self, acordos_na_mao):
        todos_pagos = acordos_na_mao.copy()
        todos_pagos["status"] = StatusDoAcordo.PAGO.value
        assert taxa_de_quebra(todos_pagos) == pytest.approx(0.0)

    def test_todos_quebrados_da_cem(self, acordos_na_mao):
        todos = acordos_na_mao.copy()
        todos["status"] = StatusDoAcordo.QUEBRADO.value
        assert taxa_de_quebra(todos) == pytest.approx(1.0)

    def test_sem_acordo_devolve_vazio(self):
        assert taxa_de_quebra(pd.DataFrame()) is None

    def test_em_dia_nao_conta_como_quebrado(self, acordos_na_mao):
        em_dia = acordos_na_mao.copy()
        em_dia["status"] = StatusDoAcordo.EM_DIA.value
        assert taxa_de_quebra(em_dia) == pytest.approx(0.0)


class TestRecuperacaoPorSafra:
    def test_uma_linha_por_safra(self, acordos_na_mao, pagamentos_na_mao):
        resultado = recuperacao_por_safra(acordos_na_mao, pagamentos_na_mao)
        assert len(resultado) == 1

    def test_a_safra_e_o_mes_do_acordo(self, acordos_na_mao, pagamentos_na_mao):
        """Não o mês do pagamento. Um acordo de março pago em maio pertence
        à safra de março."""
        resultado = recuperacao_por_safra(acordos_na_mao, pagamentos_na_mao)
        assert resultado["safra"].iloc[0] == "2025-01"

    def test_soma_o_valor_acordado(self, acordos_na_mao, pagamentos_na_mao):
        """800 + 1.200 = 2.000."""
        resultado = recuperacao_por_safra(acordos_na_mao, pagamentos_na_mao)
        assert float(resultado["valor_acordado"].iloc[0]) == pytest.approx(2000.0)

    def test_soma_o_valor_pago(self, acordos_na_mao, pagamentos_na_mao):
        """400 + 400 + 300 = 1.100."""
        resultado = recuperacao_por_safra(acordos_na_mao, pagamentos_na_mao)
        assert float(resultado["valor_pago"].iloc[0]) == pytest.approx(1100.0)

    def test_a_recuperacao(self, acordos_na_mao, pagamentos_na_mao):
        """1.100 / 2.000 = 55%."""
        resultado = recuperacao_por_safra(acordos_na_mao, pagamentos_na_mao)
        assert float(resultado["recuperacao"].iloc[0]) == pytest.approx(0.55)

    def test_o_pagamento_de_fevereiro_conta_na_safra_de_janeiro(
        self, acordos_na_mao, pagamentos_na_mao
    ):
        """A prova do conceito de safra: PG002 caiu em fevereiro e entra em
        janeiro, porque o acordo é de janeiro."""
        resultado = recuperacao_por_safra(acordos_na_mao, pagamentos_na_mao)
        assert len(resultado) == 1
        assert float(resultado["valor_pago"].iloc[0]) == pytest.approx(1100.0)

    def test_acordo_sem_pagamento_conta_como_zero(self, acordos_na_mao):
        resultado = recuperacao_por_safra(acordos_na_mao, pd.DataFrame())
        assert float(resultado["valor_pago"].iloc[0]) == 0.0
        assert float(resultado["recuperacao"].iloc[0]) == 0.0

    def test_sem_acordo_devolve_vazio_com_colunas(self):
        resultado = recuperacao_por_safra(pd.DataFrame(), pd.DataFrame())
        assert len(resultado) == 0
        assert "recuperacao" in resultado.columns


class TestRecuperacaoEmJanela:
    """O indicador que corrige o viés de maturidade de safra."""

    def test_so_conta_pagamento_dentro_da_janela(self, acordos_na_mao, pagamentos_na_mao):
        """Janela de 15 dias: PG002, de 20/02, fica de fora porque o acordo
        AD001 é de 20/01 e o pagamento veio 31 dias depois."""
        resultado = recuperacao_em_janela(
            acordos_na_mao,
            pagamentos_na_mao,
            dias=15,
            data_de_corte=pd.Timestamp("2025-06-01"),
        )
        assert float(resultado["valor_pago_na_janela"].iloc[0]) == pytest.approx(700.0)

    def test_janela_longa_pega_tudo(self, acordos_na_mao, pagamentos_na_mao):
        resultado = recuperacao_em_janela(
            acordos_na_mao,
            pagamentos_na_mao,
            dias=365,
            data_de_corte=pd.Timestamp("2026-06-01"),
        )
        assert float(resultado["valor_pago_na_janela"].iloc[0]) == pytest.approx(1100.0)

    def test_safra_madura_e_marcada(self, acordos_na_mao, pagamentos_na_mao):
        resultado = recuperacao_em_janela(
            acordos_na_mao,
            pagamentos_na_mao,
            dias=30,
            data_de_corte=pd.Timestamp("2025-12-31"),
        )
        assert bool(resultado["madura"].iloc[0]) is True

    def test_safra_imatura_e_marcada(self, acordos_na_mao, pagamentos_na_mao):
        """Safra nova não entra na comparação, em vez de entrar com número
        que parece ruim."""
        resultado = recuperacao_em_janela(
            acordos_na_mao,
            pagamentos_na_mao,
            dias=90,
            data_de_corte=pd.Timestamp("2025-02-01"),
        )
        assert bool(resultado["madura"].iloc[0]) is False

    def test_traz_os_dias_de_vida(self, acordos_na_mao, pagamentos_na_mao):
        """20/01 até 01/03 são 40 dias para o AD001; o mínimo da safra é o
        do acordo mais novo, AD002 de 25/01, com 35 dias."""
        resultado = recuperacao_em_janela(
            acordos_na_mao,
            pagamentos_na_mao,
            dias=90,
            data_de_corte=pd.Timestamp("2025-03-01"),
        )
        assert int(resultado["dias_de_vida"].iloc[0]) == 35

    def test_sem_pagamento_devolve_zero_e_nao_erro(self, acordos_na_mao):
        resultado = recuperacao_em_janela(acordos_na_mao, pd.DataFrame(), dias=90)
        assert float(resultado["valor_pago_na_janela"].iloc[0]) == 0.0

    def test_sem_acordo_devolve_vazio_com_colunas(self):
        resultado = recuperacao_em_janela(pd.DataFrame(), pd.DataFrame())
        assert len(resultado) == 0
        assert "madura" in resultado.columns


class TestAging:
    def test_uma_linha_por_faixa(self, contratos_na_mao):
        assert len(aging(contratos_na_mao)) == 4

    @pytest.mark.parametrize(
        ("faixa", "saldo", "participacao"),
        [
            ("1-30", 1000.0, 0.10),
            ("31-60", 2000.0, 0.20),
            ("61-90", 3000.0, 0.30),
            ("90+", 4000.0, 0.40),
        ],
    )
    def test_saldo_e_participacao_de_cada_faixa(self, contratos_na_mao, faixa, saldo, participacao):
        resultado = aging(contratos_na_mao).set_index("faixa_de_atraso")
        assert float(resultado.loc[faixa, "saldo"]) == pytest.approx(saldo)
        assert float(resultado.loc[faixa, "participacao"]) == pytest.approx(participacao)

    def test_as_participacoes_somam_um(self, contratos_na_mao):
        assert aging(contratos_na_mao)["participacao"].sum() == pytest.approx(1.0)

    def test_a_ordem_segue_a_faixa_e_nao_o_saldo(self, contratos_na_mao):
        """A leitura da carteira depende da sequência 1-30, 31-60, 61-90, 90+."""
        resultado = aging(contratos_na_mao)
        assert resultado["faixa_de_atraso"].tolist() == ["1-30", "31-60", "61-90", "90+"]

    def test_calcula_a_faixa_quando_ela_nao_vem_pronta(self, contratos_na_mao):
        sem_faixa = contratos_na_mao.drop(columns=["faixa_de_atraso"])
        resultado = aging(sem_faixa)
        assert len(resultado) == 4

    def test_carteira_vazia_devolve_vazio_com_colunas(self):
        resultado = aging(pd.DataFrame())
        assert len(resultado) == 0
        assert "participacao" in resultado.columns


class TestRollRate:
    @pytest.fixture
    def inicio(self):
        return pd.DataFrame(
            {
                "id_contrato": ["CT001", "CT002", "CT003", "CT004"],
                "faixa_de_atraso": ["1-30", "1-30", "31-60", "61-90"],
            }
        )

    @pytest.fixture
    def fim(self):
        """CT001 piorou, CT002 ficou, CT003 piorou, CT004 melhorou."""
        return pd.DataFrame(
            {
                "id_contrato": ["CT001", "CT002", "CT003", "CT004"],
                "faixa_de_atraso": ["31-60", "1-30", "61-90", "31-60"],
            }
        )

    def test_conta_quem_piorou(self, inicio, fim):
        """Da faixa 1-30: CT001 piorou, CT002 não. Roll rate = 50%."""
        resultado = roll_rate(inicio, fim).set_index("faixa_origem")
        assert int(resultado.loc["1-30", "migraram"]) == 1
        assert float(resultado.loc["1-30", "roll_rate"]) == pytest.approx(0.50)

    def test_quem_melhorou_nao_conta_como_migracao(self, inicio, fim):
        """CT004 foi de 61-90 para 31-60: melhorou, não é roll."""
        resultado = roll_rate(inicio, fim).set_index("faixa_origem")
        assert int(resultado.loc["61-90", "migraram"]) == 0

    def test_contrato_que_nao_existe_nos_dois_fica_de_fora(self, inicio, fim):
        """Entrada e saída de carteira não são migração de faixa."""
        novo = pd.concat(
            [fim, pd.DataFrame({"id_contrato": ["CT999"], "faixa_de_atraso": ["90+"]})],
            ignore_index=True,
        )
        resultado = roll_rate(inicio, novo)
        assert int(resultado["contratos"].sum()) == 4

    def test_sem_contrato_em_comum_devolve_vazio(self, inicio):
        outro = pd.DataFrame({"id_contrato": ["CT900"], "faixa_de_atraso": ["90+"]})
        assert len(roll_rate(inicio, outro)) == 0

    def test_carteira_vazia_devolve_vazio_com_colunas(self, inicio):
        resultado = roll_rate(pd.DataFrame(), inicio)
        assert len(resultado) == 0
        assert "roll_rate" in resultado.columns


class TestTicketEDesconto:
    def test_ticket_medio(self, acordos_na_mao):
        """(800 + 1.200) / 2 = 1.000."""
        assert ticket_e_desconto(acordos_na_mao)["ticket_medio"] == pytest.approx(1000.0)

    def test_desconto_medio_e_razao_de_somas(self, acordos_na_mao):
        """(200 + 800) / (1.000 + 2.000) = 33,33%."""
        resultado = ticket_e_desconto(acordos_na_mao)
        assert resultado["desconto_medio"] == pytest.approx(0.3333, abs=0.0001)

    def test_a_media_dos_percentuais_daria_outro_numero(self, acordos_na_mao):
        """A diferença que justifica a escolha: média dos percentuais seria
        (20% + 40%) / 2 = 30%, e não 33,33%. Numa carteira com muitos
        contratos pequenos, a distorção é bem maior."""
        media_dos_percentuais = (
            acordos_na_mao["desconto"] / acordos_na_mao["valor_original"]
        ).mean()
        assert media_dos_percentuais == pytest.approx(0.30)
        assert ticket_e_desconto(acordos_na_mao)["desconto_medio"] != pytest.approx(0.30)

    def test_parcelas_medias(self, acordos_na_mao):
        """(2 + 4) / 2 = 3."""
        assert ticket_e_desconto(acordos_na_mao)["parcelas_medias"] == pytest.approx(3.0)

    def test_sem_acordo_devolve_tudo_vazio(self):
        resultado = ticket_e_desconto(pd.DataFrame())
        assert all(valor is None for valor in resultado.values())


class TestProdutividade:
    def test_uma_linha_por_operador(self, acionamentos_na_mao, acordos_na_mao, pagamentos_na_mao):
        horas = pd.Series({"OP001": 10.0, "OP002": 5.0})
        resultado = produtividade(acionamentos_na_mao, acordos_na_mao, pagamentos_na_mao, horas)
        assert len(resultado) == 2

    def test_conta_os_acionamentos_de_cada_um(
        self, acionamentos_na_mao, acordos_na_mao, pagamentos_na_mao
    ):
        horas = pd.Series({"OP001": 10.0, "OP002": 5.0})
        resultado = produtividade(
            acionamentos_na_mao, acordos_na_mao, pagamentos_na_mao, horas
        ).set_index("id_operador")
        assert int(resultado.loc["OP001", "acionamentos"]) == 6
        assert int(resultado.loc["OP002", "acionamentos"]) == 4

    def test_acordos_por_hora(self, acionamentos_na_mao, acordos_na_mao, pagamentos_na_mao):
        """OP001 fez 1 acordo em 10 horas = 0,1 acordo por hora."""
        horas = pd.Series({"OP001": 10.0, "OP002": 5.0})
        resultado = produtividade(
            acionamentos_na_mao, acordos_na_mao, pagamentos_na_mao, horas
        ).set_index("id_operador")
        assert float(resultado.loc["OP001", "acordos_por_hora"]) == pytest.approx(0.1)

    def test_operador_sem_hora_logada_nao_divide_por_zero(
        self, acionamentos_na_mao, acordos_na_mao, pagamentos_na_mao
    ):
        """Operador que entrou hoje tem zero hora. Dividir por zero daria
        infinito e ele apareceria como o mais produtivo da operação."""
        horas = pd.Series({"OP001": 0.0, "OP002": 5.0})
        resultado = produtividade(
            acionamentos_na_mao, acordos_na_mao, pagamentos_na_mao, horas
        ).set_index("id_operador")
        assert pd.isna(resultado.loc["OP001", "acordos_por_hora"])

    def test_traz_a_contagem_absoluta_ao_lado_da_taxa(
        self, acionamentos_na_mao, acordos_na_mao, pagamentos_na_mao
    ):
        """Uma taxa sobre quatro acionamentos não diz nada, e a coluna de
        acionamentos deixa isso visível para quem lê."""
        horas = pd.Series({"OP001": 10.0, "OP002": 5.0})
        resultado = produtividade(acionamentos_na_mao, acordos_na_mao, pagamentos_na_mao, horas)
        assert "acionamentos" in resultado.columns
        assert "cpc" in resultado.columns

    def test_sem_acionamento_devolve_vazio_com_colunas(self):
        resultado = produtividade(
            pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.Series(dtype="float64")
        )
        assert len(resultado) == 0
        assert "valor_por_hora" in resultado.columns


class TestDesempenhoPorCanal:
    def test_uma_linha_por_canal(self, acionamentos_na_mao, acordos_na_mao):
        resultado = desempenho_por_canal(acionamentos_na_mao, acordos_na_mao)
        assert len(resultado) == 2

    def test_conta_acionamento_por_canal(self, acionamentos_na_mao, acordos_na_mao):
        resultado = desempenho_por_canal(acionamentos_na_mao, acordos_na_mao).set_index("canal")
        assert int(resultado.loc["voz", "acionamentos"]) == 6
        assert int(resultado.loc["WhatsApp", "acionamentos"]) == 4

    def test_taxa_de_contato_por_canal(self, acionamentos_na_mao, acordos_na_mao):
        """Na fixture, os seis de voz são exatamente os seis com contato, e
        os quatro de WhatsApp são os quatro sem contato. Então voz dá 100% e
        WhatsApp dá 0%.

        A fixture é extrema de propósito: ela separa os canais de forma
        limpa, o que torna fácil ver se a função está agrupando certo. Base
        real não se parece com isso, e por isso existe o teste de
        plausibilidade contra a base grande.
        """
        resultado = desempenho_por_canal(acionamentos_na_mao, acordos_na_mao).set_index("canal")
        assert float(resultado.loc["voz", "taxa_de_contato"]) == pytest.approx(1.0)
        assert float(resultado.loc["WhatsApp", "taxa_de_contato"]) == pytest.approx(0.0)

    def test_cpc_por_canal(self, acionamentos_na_mao, acordos_na_mao):
        """Voz: 6 acionamentos, 4 com CPC (2 promessas + 2 CPC). 4/6 = 66,67%."""
        resultado = desempenho_por_canal(acionamentos_na_mao, acordos_na_mao).set_index("canal")
        assert float(resultado.loc["voz", "cpc_sobre_acionamentos"]) == pytest.approx(4 / 6)
        assert int(resultado.loc["voz", "cpc"]) == 4

    def test_canal_sem_cpc_nao_tem_conversao(self, acionamentos_na_mao, acordos_na_mao):
        """WhatsApp não teve CPC nenhum: a conversão é vazia, não zero."""
        resultado = desempenho_por_canal(acionamentos_na_mao, acordos_na_mao).set_index("canal")
        assert pd.isna(resultado.loc["WhatsApp", "conversao"])

    def test_ordena_pelo_volume(self, acionamentos_na_mao, acordos_na_mao):
        resultado = desempenho_por_canal(acionamentos_na_mao, acordos_na_mao)
        assert resultado["acionamentos"].tolist() == sorted(
            resultado["acionamentos"].tolist(), reverse=True
        )

    def test_sem_acionamento_devolve_vazio_com_colunas(self):
        resultado = desempenho_por_canal(pd.DataFrame(), pd.DataFrame())
        assert len(resultado) == 0
        assert "conversao" in resultado.columns


class TestCanal:
    def test_sao_cinco_canais(self):
        assert len(list(Canal)) == 5

    def test_o_valor_sobrevive_ao_texto(self):
        assert Canal("WhatsApp") is Canal.WHATSAPP
        assert f"{Canal.VOZ}" == "voz"


class TestPropriedadesDoFunil:
    @given(
        st.integers(min_value=0, max_value=10_000),
        st.integers(min_value=0, max_value=10_000),
        st.integers(min_value=0, max_value=10_000),
        st.integers(min_value=0, max_value=10_000),
    )
    def test_toda_taxa_fica_entre_zero_e_um(
        self, acionamentos: int, contatos: int, cpc: int, promessas: int
    ):
        """Para qualquer funil hierarquicamente válido."""
        assume(contatos <= acionamentos)
        assume(cpc <= contatos)
        assume(promessas <= cpc)

        funil = Funil(acionamentos, contatos, cpc, promessas, 0, 0)
        funil.conferir_hierarquia()
        for taxa in (
            funil.taxa_de_contato,
            funil.cpc_sobre_acionamentos,
            funil.cpc_sobre_contatos,
            funil.taxa_de_promessa,
        ):
            assert taxa is None or 0.0 <= taxa <= 1.0

    @given(
        st.integers(min_value=1, max_value=10_000),
        st.integers(min_value=0, max_value=10_000),
    )
    def test_cpc_sobre_contatos_e_sempre_maior_que_sobre_acionamentos(
        self, acionamentos: int, cpc: int
    ):
        """Porque contatos nunca passa de acionamentos."""
        contatos = max(cpc, 1)
        assume(contatos <= acionamentos)
        funil = Funil(acionamentos, contatos, min(cpc, contatos), 0, 0, 0)
        sobre_acionamentos = funil.cpc_sobre_acionamentos
        sobre_contatos = funil.cpc_sobre_contatos
        assert sobre_acionamentos is not None
        assert sobre_contatos is not None
        assert sobre_contatos >= sobre_acionamentos - 1e-9
