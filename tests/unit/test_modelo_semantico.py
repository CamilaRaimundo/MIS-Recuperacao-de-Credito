"""Confere o modelo semântico do Power BI contra o dado de verdade.

O modelo fica em TMDL, que é texto. Isso permite que o teste leia os arquivos
e confira, a cada commit, o que normalmente só se descobre quando a
atualização agendada quebra em produção: coluna renomeada, medida apontando
para medida que não existe, relacionamento bidirecional que vaza o RLS.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from mis_credito.application.pipeline import executar
from mis_credito.infrastructure.tmdl import (
    Modelo,
    colunas_referenciadas,
    ler_arvore,
    ler_pasta,
    medidas_referenciadas,
)

DEFINICAO = (
    Path(__file__).resolve().parents[2] / "powerbi" / "MIS-Recuperacao.SemanticModel" / "definition"
)

# Tabelas que existem só no modelo e não vêm da camada gold.
SO_NO_MODELO = {"Medidas", "Comparacao", "dim_permissao", "dim_calendario"}


@pytest.fixture(scope="module")
def modelo() -> Modelo:
    return ler_pasta(DEFINICAO)


@pytest.fixture(scope="module")
def gold(base_limpa, tmp_path_factory):
    resultado = executar(base_limpa, tmp_path_factory.mktemp("gold"), gravar=False)
    return resultado.gold


class TestLeitor:
    def test_le_tabela_coluna_e_medida(self):
        texto = (
            "table Vendas\n"
            "\tcolumn valor\n"
            "\t\tdataType: double\n"
            "\t\tsourceColumn: valor\n"
            "\n"
            "\tmeasure 'Total' = SUM(Vendas[valor])\n"
            "\t\tformatString: #,0\n"
        )
        raiz = ler_arvore(texto)
        assert [no.palavra_chave for no in raiz] == ["table"]

    def test_referencia_de_coluna_com_e_sem_aspas(self):
        dax = "SUM(fato[valor]) + SUM('tabela com espaco'[qtd])"
        assert colunas_referenciadas(dax) == {("fato", "valor"), ("tabela com espaco", "qtd")}

    def test_referencia_de_medida_nao_confunde_com_coluna(self):
        dax = "DIVIDE([Contatos], COUNTROWS(fato)) + SUM(fato[valor])"
        assert medidas_referenciadas(dax) == {"Contatos"}


class TestEstruturaDoModelo:
    def test_tem_as_tres_fatos_e_as_dimensoes(self, modelo):
        nomes = set(modelo.nomes_das_tabelas)
        esperadas = {
            "fato_acionamento",
            "fato_acordo",
            "fato_pagamento",
            "dim_contrato",
            "dim_operador",
            "dim_calendario",
            "dim_permissao",
            "Medidas",
        }
        assert esperadas <= nomes

    def test_toda_coluna_da_gold_esta_no_modelo(self, modelo, gold):
        faltando = []
        for tabela in modelo.tabelas:
            if tabela.nome in SO_NO_MODELO or tabela.nome not in gold:
                continue
            no_dado = set(gold[tabela.nome].columns)
            no_modelo = set(tabela.nomes_das_colunas)
            faltando += [f"{tabela.nome}.{c}" for c in no_dado ^ no_modelo]
        assert not faltando, f"modelo e gold divergem: {faltando}"

    def test_toda_coluna_citada_no_dax_existe(self, modelo):
        quebradas = []
        for tabela in modelo.tabelas:
            for medida in tabela.medidas:
                for nome_tabela, coluna in colunas_referenciadas(medida.expressao):
                    if not modelo.tem_coluna(nome_tabela, coluna):
                        quebradas.append(f"{medida.nome} -> {nome_tabela}[{coluna}]")
        assert not quebradas, quebradas

    def test_toda_medida_citada_existe(self, modelo):
        todas = {m.nome for t in modelo.tabelas for m in t.medidas}
        quebradas = [
            f"{m.nome} -> [{citada}]"
            for t in modelo.tabelas
            for m in t.medidas
            for citada in medidas_referenciadas(m.expressao)
            if citada not in todas and not modelo.tem_coluna(t.nome, citada)
        ]
        assert not quebradas, quebradas

    def test_toda_medida_tem_pasta(self, modelo):
        sem_pasta = [m.nome for t in modelo.tabelas for m in t.medidas if not m.pasta]
        assert not sem_pasta, sem_pasta

    def test_medida_numerica_tem_formato(self, modelo):
        # Medida de texto (selo, data de atualização, rótulo de safra) não tem
        # formato numérico. As outras precisam: sem formato o Power BI mostra
        # 0,2341 onde deveria mostrar 23,4%.
        de_texto = {"Safra madura", "Ultima atualizacao", "Selo de dados simulados"}
        sem_formato = [
            m.nome
            for t in modelo.tabelas
            for m in t.medidas
            if not m.formato and m.nome not in de_texto
        ]
        assert not sem_formato, sem_formato


class TestRelacionamentos:
    def test_todos_apontam_para_colunas_que_existem(self, modelo):
        for rel in modelo.relacionamentos:
            assert modelo.tem_coluna(rel.tabela_de, rel.coluna_de), rel.nome
            assert modelo.tem_coluna(rel.tabela_para, rel.coluna_para), rel.nome

    def test_nenhum_e_bidirecional(self, modelo):
        # Bidirecional deixa a fato devolver linhas de dimensão escondidas
        # pelo RLS. É o defeito de segurança mais comum em modelo de Power BI.
        bidirecionais = [
            r.nome for r in modelo.relacionamentos if r.direcao_do_filtro != "oneDirection"
        ]
        assert not bidirecionais

    def test_fato_fica_sempre_do_lado_muitos(self, modelo):
        # A única exceção é pagamento -> acordo: o acordo é o cabeçalho e o
        # pagamento é a parcela. É o padrão cabeçalho e detalhe, e o acordo
        # faz o papel de dimensão para o pagamento.
        cabecalho_e_detalhe = {("fato_pagamento", "fato_acordo")}
        for rel in modelo.relacionamentos:
            assert rel.tabela_de.startswith("fato_"), rel.nome
            par = (rel.tabela_de, rel.tabela_para)
            assert rel.tabela_para.startswith("dim_") or par in cabecalho_e_detalhe, rel.nome


class TestSegurancaEmNivelDeLinha:
    def test_papel_dinamico_usa_o_usuario_logado(self, modelo):
        papel = next(p for p in modelo.papeis if p.nome == "Operacao")
        filtro = papel.filtros["dim_operador"]
        assert "USERPRINCIPALNAME()" in filtro

    def test_papel_so_le(self, modelo):
        assert all(p.permissao_do_modelo == "read" for p in modelo.papeis)

    def test_documento_do_devedor_fica_oculto(self, modelo):
        # Minimização (LGPD, art. 6º, III): o painel gerencial decide por
        # faixa e equipe, nunca por pessoa.
        contrato = modelo.tabela("dim_contrato")
        assert contrato is not None
        coluna = contrato.coluna("documento_devedor")
        assert coluna is not None
        assert coluna.oculta
