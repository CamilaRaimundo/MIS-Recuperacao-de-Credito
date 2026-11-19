"""Gera os arquivos TMDL das tabelas a partir do esquema real.

Escrever TMDL na mao para sete tabelas e repetitivo e, pior, abre espaco para
o modelo semantico divergir do dado: alguem renomeia uma coluna no pipeline e
o TMDL continua apontando para a antiga, e o erro so aparece quando o Power
BI tenta atualizar.

Este script le a gold de verdade e escreve o TMDL a partir dela. O teste
confere que os dois batem.

O arquivo de medidas e o calendario NAO sao gerados: eles tem descricao e
decisao escritas a mao que nenhum gerador saberia produzir.

Rodar:  uv run python scripts/gerar_tmdl.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))

from mis_credito.application.pipeline import executar  # noqa: E402
from mis_credito.domain.carteira import ParametrosDaCarteira  # noqa: E402
from mis_credito.infrastructure.gerador import gerar  # noqa: E402
from shared.semente import Semente  # noqa: E402

DESTINO = RAIZ / "powerbi" / "MIS-Recuperacao.SemanticModel" / "definition" / "tables"

# Tabelas escritas a mao, que o gerador nao deve sobrescrever.
ESCRITAS_A_MAO = {"Medidas", "dim_calendario"}

# Coluna que o painel nunca deve mostrar, por minimizacao de dado pessoal.
#
# O documento existe na base para o painel poder demonstrar deduplicacao e
# mascaramento, mas painel gerencial nao precisa dele: o gestor decide por
# faixa e por equipe, nao por pessoa. Esconder no modelo e mais seguro que
# confiar em quem monta o visual lembrar de nao arrastar a coluna.
COLUNAS_OCULTAS = {"documento_devedor", "cnpj_credor"}

# Descricao de cada coluna, para aparecer no painel e no dicionario.
DESCRICOES = {
    "id_acionamento": "Chave da tentativa de contato.",
    "resultado": "Sem contato, contato com terceiro, CPC ou promessa. A ordem e hierarquica.",
    "duracao_segundos": "So faz sentido em voz; zero nos outros canais.",
    "canal": "Voz, WhatsApp, SMS, e-mail ou digital.",
    "faixa_de_atraso": "Aging do contrato: 1-30, 31-60, 61-90 ou 90+.",
    "id_operador": "Vazio nos canais automaticos, que nao tem operador.",
    "valor_original": "Saldo devedor antes do desconto.",
    "desconto": "Abatimento concedido na negociacao.",
    "valor_acordado": "O que o devedor se comprometeu a pagar.",
    "parcelas": "Numero de parcelas do acordo.",
    "status": "Pago, em dia ou quebrado.",
    "valor_pago": "Valor efetivamente recebido na parcela.",
    "saldo": "Saldo devedor do contrato na carteira.",
    "dias_de_atraso": "Dias desde o vencimento.",
    "email_supervisor": "Chave do RLS dinamico: comparada com USERPRINCIPALNAME().",
    "equipe": "Equipe do operador. Unidade de filtro do RLS de supervisor.",
    "site": "Unidade da operacao. Unidade de filtro do RLS de gerente.",
    "documento_devedor": "Documento FICTICIO, com digito verificador invalido de proposito.",
    "competencia": "Mes de referencia no formato AAAA-MM.",
    "data": "Dia do acionamento, sem hora. Chave do relacionamento com o calendario.",
}

TIPO_TMDL = {
    "int64": "int64",
    "Int64": "int64",
    "float64": "double",
    "bool": "boolean",
    "object": "string",
    "string": "string",
    "datetime64[ns]": "dateTime",
    "datetime64[s]": "dateTime",
    "datetime64[us]": "dateTime",
}

FORMATO = {
    "int64": "#,0",
    "double": "#,0.00",
    "dateTime": "dd/MM/yyyy",
    "boolean": '"""VERDADEIRO"";""VERDADEIRO"";""FALSO"""',
}

# Coluna de valor em reais ganha formato de moeda.
COLUNAS_EM_REAIS = {
    "valor_original",
    "desconto",
    "valor_acordado",
    "valor_pago",
    "saldo",
    "saldo_medio",
    "valor_recuperado",
    "ticket_medio",
}


def tipo_de(serie: pd.Series) -> str:
    return TIPO_TMDL.get(str(serie.dtype), "string")


def escrever_tabela(nome: str, df: pd.DataFrame) -> str:
    """Monta o TMDL de uma tabela."""
    linhas = [
        "/// Tabela da camada gold. Gerada por scripts/gerar_tmdl.py a",
        "/// partir do esquema real, para o modelo nao divergir do dado.",
        f"table {nome}",
        "",
    ]

    for coluna in df.columns:
        tipo = tipo_de(df[coluna])
        formato = "\\R$ #,0.00" if coluna in COLUNAS_EM_REAIS else FORMATO.get(tipo)

        linhas.append(f"\tcolumn {coluna}")
        if coluna in COLUNAS_OCULTAS:
            linhas.append("\t\tisHidden")
        linhas.append(f"\t\tdataType: {tipo}")
        if formato:
            linhas.append(f"\t\tformatString: {formato}")
        # summarizeBy none em tudo: com discourageImplicitMeasures ligado,
        # a soma vem de medida nomeada e nao de arrastar coluna.
        linhas.append("\t\tsummarizeBy: none")
        linhas.append(f"\t\tsourceColumn: {coluna}")
        if coluna in DESCRICOES:
            linhas.append(f"\t\t/// {DESCRICOES[coluna]}")
        linhas.append("")
        linhas.append("\t\tannotation SummarizationSetBy = User")
        linhas.append("")

    linhas += [
        f"\tpartition {nome} = m",
        "\t\tmode: import",
        "\t\tsource =",
        "\t\t\t\tlet",
        f'\t\t\t\t\tFonte = Parquet.Document(File.Contents(CaminhoGold & "{nome}.parquet"))',
        "\t\t\t\tin",
        "\t\t\t\t\tFonte",
        "",
        "\tannotation PBI_ResultType = Table",
        "",
    ]
    return "\n".join(linhas)


def main() -> int:
    print("gerando a base para ler o esquema real...")
    base = gerar(ParametrosDaCarteira(contratos=800, meses=2), Semente(), com_falhas=False)
    resultado = executar(base, RAIZ / "data" / "_tmdl", gravar=False)

    DESTINO.mkdir(parents=True, exist_ok=True)
    escritas = []

    for nome, df in resultado.gold.items():
        if nome in ESCRITAS_A_MAO or nome.startswith("gold_"):
            # As tabelas gold_ agregadas nao entram no modelo: o Power BI
            # calcula tudo por medida, a partir das fatos. Elas existem para
            # conferencia e para quem quiser consumir direto.
            continue
        caminho = DESTINO / f"{nome}.tmdl"
        caminho.write_text(escrever_tabela(nome, df), encoding="utf-8")
        escritas.append((nome, len(df.columns)))

    # A tabela de permissao nao vem da gold: ela e cadastro, nao dado
    # extraido. Entra no modelo porque o RLS depende dela.
    permissao = pd.DataFrame(
        {
            "email": pd.Series(dtype="object"),
            "nivel_de_acesso": pd.Series(dtype="object"),
            "equipe": pd.Series(dtype="object"),
            "site": pd.Series(dtype="object"),
        }
    )
    (DESTINO / "dim_permissao.tmdl").write_text(
        escrever_tabela("dim_permissao", permissao), encoding="utf-8"
    )
    escritas.append(("dim_permissao", 4))

    for nome, colunas in sorted(escritas):
        print(f"  {nome:<22} {colunas} colunas")
    print(f"\n{len(escritas)} tabelas escritas em {DESTINO}")
    print("Medidas.tmdl e dim_calendario.tmdl nao foram tocados: sao escritos a mao.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
