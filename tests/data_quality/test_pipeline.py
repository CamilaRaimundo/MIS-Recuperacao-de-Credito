"""O pipeline detecta cada falha injetada e não perde linha.

Este é o arquivo que dá autoridade ao pipeline. "Limpei os dados" sem isso é
afirmação sem prova: ninguém sabe o que saiu nem por quê.

O gerador devolve a lista exata do que sujou. Os testes abaixo confrontam
essa lista com o que a camada silver separou, falha por falha.
"""

from __future__ import annotations

import pandas as pd
import pytest

from mis_credito.application.pipeline import (
    ResultadoDoPipeline,
    conferir_sem_perda_entre_camadas,
    executar,
    gravar_bronze,
    ler_bronze,
    processar_gold,
    processar_silver,
)
from mis_credito.domain.esquemas import FUNIL_GOLD
from mis_credito.domain.indicadores import ResultadoDoAcionamento
from shared.qualidade import validar_separando


@pytest.fixture(scope="module")
def resultado(base_suja, tmp_path_factory):
    """Pipeline completo sobre a base suja, gravando em disco."""
    pasta = tmp_path_factory.mktemp("pipeline")
    return executar(base_suja, pasta)


@pytest.fixture(scope="module")
def falhas_por_tipo(base_suja) -> dict[str, int]:
    return base_suja.falhas_por_tipo()


class TestContaQueFecha:
    """A propriedade central: nenhuma linha desaparece em silêncio."""

    def test_bronze_mais_rejeitadas_da_silver(self, resultado):
        conferir_sem_perda_entre_camadas(resultado)

    def test_a_bronze_tem_exatamente_o_que_foi_gerado(self, resultado, base_suja):
        for nome, df in base_suja.como_dicionario().items():
            assert len(resultado.bronze[nome]) == len(df), nome

    def test_a_silver_tem_menos_linha_que_a_bronze(self, resultado):
        """Se tivesse igual, a validação não estaria pegando nada."""
        assert resultado.relatorio_silver.total_de_linhas < (
            resultado.relatorio_bronze.total_de_linhas
        )

    def test_a_remocao_cobre_as_falhas_injetadas(self, resultado, base_suja):
        """O total removido é pelo menos o total injetado.

        É maior, e isso está certo: há remoção em cascata. Quando um acordo
        sai por ter contrato inexistente, os pagamentos dele viram órfãos e
        saem junto, sem terem sido sujados diretamente.
        """
        removidas = resultado.relatorio_silver.total_rejeitado
        assert removidas >= base_suja.total_de_falhas

    def test_a_cascata_e_pequena_e_explicavel(self, resultado, base_suja):
        """A diferença entre removido e injetado precisa ser pequena. Se for
        grande, o pipeline está derrubando linha boa."""
        removidas = resultado.relatorio_silver.total_rejeitado
        excedente = removidas - base_suja.total_de_falhas
        assert excedente < base_suja.total_de_falhas * 0.25, (
            f"{excedente} linhas removidas além das injetadas"
        )


class TestCadaFalhaDetectada:
    def test_data_no_futuro_e_rejeitada(self, resultado):
        """Falha: data no ano 2099. O esquema limita o ano a 2027."""
        motivos = resultado.motivos_de_rejeicao()
        assert motivos.get("data_hora", 0) > 0

    def test_duracao_negativa_e_rejeitada(self, resultado):
        motivos = resultado.motivos_de_rejeicao()
        assert motivos.get("duracao_segundos", 0) > 0

    def test_grafia_do_resultado_e_rejeitada_ou_corrigida(self, resultado):
        """A normalização tira o espaço de "CPC ", então parte dessas linhas
        é corrigida em vez de rejeitada. O que não pode acontecer é sobrar
        valor fora da lista conhecida na silver."""
        silver = resultado.silver["fato_acionamento"]
        validos = {r.value for r in ResultadoDoAcionamento}
        assert set(silver["resultado"]) <= validos

    def test_linha_duplicada_e_removida(self, resultado, falhas_por_tipo):
        removidas = resultado.relatorio_silver.duplicadas_removidas.get("fato_acionamento", 0)
        assert removidas > 0
        # Nem toda duplicada é removida pela deduplicação: parte delas já
        # saiu antes por outro motivo, como data inválida na linha original.
        assert removidas <= falhas_por_tipo["linha_duplicada"]

    def test_nao_sobra_id_de_acionamento_repetido(self, resultado):
        """A prova de que a deduplicação funcionou."""
        silver = resultado.silver["fato_acionamento"]
        assert silver["id_acionamento"].is_unique

    def test_operador_inexistente_e_removido(self, resultado):
        """Falha: id_operador OP9999, que não existe na dimensão."""
        silver = resultado.silver["fato_acionamento"]
        operadores = set(resultado.silver["dim_operador"]["id_operador"]) | {""}
        assert set(silver["id_operador"]) <= operadores
        assert "OP9999" not in set(silver["id_operador"])

    def test_contrato_inexistente_e_removido(self, resultado):
        silver = resultado.silver["fato_acordo"]
        contratos = set(resultado.silver["dim_contrato"]["id_contrato"])
        assert set(silver["id_contrato"]) <= contratos
        assert "CT9999999" not in set(silver["id_contrato"])

    def test_valor_acordado_acima_do_original_e_rejeitado(self, resultado):
        """Acordo dá desconto, não acréscimo."""
        silver = resultado.silver["fato_acordo"]
        assert (silver["valor_acordado"] <= silver["valor_original"]).all()

    def test_pagamento_negativo_e_rejeitado(self, resultado):
        silver = resultado.silver["fato_pagamento"]
        assert (silver["valor_pago"] > 0).all()

    def test_pagamento_orfao_sai_junto_com_o_acordo(self, resultado):
        """A cascata, verificada: pagamento de acordo removido também sai."""
        acordos = set(resultado.silver["fato_acordo"]["id_acordo"])
        pagamentos = resultado.silver["fato_pagamento"]
        assert set(pagamentos["id_acordo"]) <= acordos


class TestRejeitadosComMotivo:
    def test_o_arquivo_de_rejeitados_e_gravado(self, base_suja, tmp_path):
        executar(base_suja, tmp_path)
        assert (tmp_path / "silver" / "rejeitados.parquet").exists()

    def test_todo_rejeitado_tem_motivo_escrito(self, resultado):
        """A diferença entre limpar dados e saber o que saiu."""
        for nome, df in resultado.rejeitados.items():
            assert "motivo_rejeicao" in df.columns, nome
            assert df["motivo_rejeicao"].notna().all(), nome
            assert (df["motivo_rejeicao"].astype(str).str.len() > 0).all(), nome

    def test_o_motivo_cita_a_coluna_culpada(self, resultado):
        motivos = resultado.motivos_de_rejeicao()
        assert motivos, "nenhum motivo registrado"
        for coluna in motivos:
            assert coluna, "motivo com coluna vazia"

    def test_o_rejeitado_guarda_a_tabela_de_origem(self, base_suja, tmp_path):
        from shared.arquivos import ler_parquet

        executar(base_suja, tmp_path)
        rejeitados = ler_parquet(tmp_path / "silver" / "rejeitados.parquet")
        assert "tabela_origem" in rejeitados.columns
        assert rejeitados["tabela_origem"].nunique() >= 2


class TestCamadaBronze:
    def test_grava_as_seis_tabelas(self, base_suja, tmp_path):
        gravar_bronze(base_suja, tmp_path)
        assert len(list(tmp_path.glob("*.parquet"))) == 6

    def test_le_de_volta_o_que_gravou(self, base_suja, tmp_path):
        gravar_bronze(base_suja, tmp_path)
        lido = ler_bronze(tmp_path)
        assert len(lido["fato_acionamento"]) == len(base_suja.fato_acionamento)

    def test_a_bronze_mantem_a_sujeira(self, base_suja, tmp_path):
        """Bronze guarda o arquivo como chegou. Se ela já vier limpa, não dá
        para reprocessar quando a regra mudar."""
        gravar_bronze(base_suja, tmp_path)
        lido = ler_bronze(tmp_path)
        resultados = set(lido["fato_acionamento"]["resultado"])
        assert "CPC " in resultados, "a bronze deveria ter mantido a grafia suja"

    def test_pasta_vazia_diz_o_que_fazer(self, tmp_path):
        with pytest.raises(FileNotFoundError, match="Rode a geracao"):
            ler_bronze(tmp_path)


class TestCamadaSilver:
    def test_a_silver_esta_limpa(self, resultado):
        """Nenhuma das sujeiras sobrevive."""
        acionamentos = resultado.silver["fato_acionamento"]
        assert (acionamentos["duracao_segundos"] >= 0).all()
        assert acionamentos["data_hora"].dt.year.max() <= 2027
        assert acionamentos["id_acionamento"].is_unique

    def test_a_silver_passa_no_proprio_esquema(self, resultado):
        """Se a silver não passa no esquema que ela mesma aplicou, alguma
        etapa posterior estragou o dado."""
        from mis_credito.domain.esquemas import ACIONAMENTO_SILVER

        validado = validar_separando(resultado.silver["fato_acionamento"], ACIONAMENTO_SILVER)
        assert len(validado.rejeitados) == 0

    def test_a_tipagem_aconteceu(self, resultado):
        acionamentos = resultado.silver["fato_acionamento"]
        assert pd.api.types.is_datetime64_any_dtype(acionamentos["data_hora"])
        assert pd.api.types.is_integer_dtype(acionamentos["duracao_segundos"])

    def test_o_calendario_passa_direto(self, resultado):
        """Calendário é gerado, não extraído: não tem o que validar."""
        assert len(resultado.silver["dim_calendario"]) == len(resultado.bronze["dim_calendario"])

    def test_sobra_dado_suficiente_para_o_painel(self, resultado):
        """Rejeitar demais seria tão ruim quanto rejeitar de menos."""
        acionamentos = resultado.silver["fato_acionamento"]
        bronze = resultado.bronze["fato_acionamento"]
        assert len(acionamentos) > len(bronze) * 0.95


class TestCamadaGold:
    def test_gera_as_tabelas_do_painel(self, resultado):
        esperadas = {
            "gold_funil_mensal",
            "gold_recuperacao_safra",
            "gold_recuperacao_janela",
            "gold_aging",
            "gold_canal",
            "gold_produtividade",
            "gold_resumo",
        }
        assert esperadas <= set(resultado.gold)

    def test_o_funil_mensal_tem_uma_linha_por_competencia(self, resultado):
        funil = resultado.gold["gold_funil_mensal"]
        acionamentos = resultado.silver["fato_acionamento"]
        assert len(funil) == acionamentos["competencia"].nunique()

    def test_o_funil_gold_passa_no_esquema(self, resultado):
        """O esquema da gold checa a hierarquia do funil: contatos não
        passam de acionamentos, CPC não passa de contatos."""
        validado = validar_separando(resultado.gold["gold_funil_mensal"], FUNIL_GOLD)
        assert len(validado.rejeitados) == 0, validado.rejeitados.to_dict()

    def test_nenhuma_taxa_passa_de_um(self, resultado):
        funil = resultado.gold["gold_funil_mensal"]
        for coluna in ("taxa_de_contato", "cpc_sobre_acionamentos", "taxa_de_promessa"):
            valores = funil[coluna].dropna()
            assert (valores <= 1.0).all(), coluna
            assert (valores >= 0.0).all(), coluna

    def test_o_total_do_funil_bate_com_a_silver(self, resultado):
        """A agregação não pode criar nem destruir acionamento."""
        funil = resultado.gold["gold_funil_mensal"]
        assert int(funil["acionamentos"].sum()) == len(resultado.silver["fato_acionamento"])

    def test_a_gold_e_gravada_em_parquet(self, base_suja, tmp_path):
        executar(base_suja, tmp_path)
        arquivos = list((tmp_path / "gold").glob("*.parquet"))
        assert len(arquivos) >= 13

    def test_a_gold_roda_sem_gravar(self, resultado):
        gold = processar_gold(resultado.silver)
        assert len(gold) >= 13


class TestPipelineSemFalhas:
    """Base limpa não pode ter linha rejeitada.

    Rejeitar linha boa é tão grave quanto deixar passar linha ruim, e é mais
    difícil de perceber: o pipeline parece estar funcionando bem.
    """

    @pytest.fixture(scope="class")
    @classmethod
    def limpo(cls, base_limpa, tmp_path_factory) -> ResultadoDoPipeline:
        pasta = tmp_path_factory.mktemp("limpo")
        return executar(base_limpa, pasta)

    def test_nada_e_rejeitado(self, limpo):
        assert limpo.total_rejeitado == 0

    def test_nada_e_deduplicado(self, limpo):
        assert not limpo.relatorio_silver.duplicadas_removidas

    def test_nenhuma_orfa(self, limpo):
        assert not limpo.relatorio_silver.orfas_removidas

    def test_silver_tem_o_mesmo_tamanho_da_bronze(self, limpo):
        for nome, df in limpo.bronze.items():
            assert len(limpo.silver[nome]) == len(df), nome

    def test_a_conta_fecha(self, limpo):
        conferir_sem_perda_entre_camadas(limpo)


class TestReprodutibilidade:
    def test_o_pipeline_da_o_mesmo_resultado_duas_vezes(self, base_suja, tmp_path):
        primeiro = executar(base_suja, tmp_path / "a")
        segundo = executar(base_suja, tmp_path / "b")
        pd.testing.assert_frame_equal(
            primeiro.gold["gold_funil_mensal"], segundo.gold["gold_funil_mensal"]
        )

    def test_rodar_sem_gravar_da_o_mesmo_que_gravando(self, base_suja, tmp_path):
        em_disco = executar(base_suja, tmp_path, gravar=True)
        em_memoria = executar(base_suja, tmp_path, gravar=False)
        pd.testing.assert_frame_equal(em_disco.gold["gold_aging"], em_memoria.gold["gold_aging"])


class TestProcessarSilverIsolado:
    def test_aceita_dicionario_direto(self, base_limpa):
        _silver, rejeitados, relatorio = processar_silver(base_limpa.como_dicionario())
        assert len(rejeitados) == 0
        assert relatorio.camada == "silver"

    def test_grava_quando_recebe_pasta(self, base_limpa, tmp_path):
        processar_silver(base_limpa.como_dicionario(), tmp_path)
        assert len(list(tmp_path.glob("*.parquet"))) == 6

    def test_tabela_sem_esquema_passa_direto(self, base_limpa):
        entrada = base_limpa.como_dicionario()
        entrada["tabela_nova"] = pd.DataFrame({"x": [1, 2, 3]})
        silver, _, _ = processar_silver(entrada)
        assert len(silver["tabela_nova"]) == 3
