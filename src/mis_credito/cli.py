"""Linha de comando do MIS de Recuperação de Crédito.

    mis-credito executar    gera a base simulada e roda bronze, silver e gold
    mis-credito resultados  grava o resumo que o site do portfólio lê

Este é o único módulo que imprime na tela. No resto, a saída vai para o log.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from mis_credito.application.pipeline import ResultadoDoPipeline, executar
from mis_credito.domain.carteira import ParametrosDaCarteira
from mis_credito.infrastructure.gerador import gerar, gerar_permissoes
from shared.arquivos import gravar_parquet
from shared.execucao import atual, medir
from shared.registro import configurar
from shared.resultados import gravar_resultados
from shared.semente import Semente

app = typer.Typer(
    help="MIS de recuperação de crédito. Dados simulados.",
    no_args_is_help=True,
    add_completion=False,
)
console = Console()

PASTA_DADOS = Path("data")
ARQUIVO_RESULTADOS = Path("resultados/resultados.json")

# Limites de volume da linha de comando. Sem teto, um parâmetro digitado com
# um zero a mais trava a máquina gerando dezenas de milhões de linhas.
MAX_CONTRATOS = 50_000
MAX_MESES = 24


def _rodar(
    contratos: int, meses: int, semente: int, pasta: Path, gravar: bool
) -> ResultadoDoPipeline:
    parametros = ParametrosDaCarteira(contratos=contratos, meses=meses)
    base = gerar(parametros, Semente(semente), com_falhas=True)
    return executar(base, pasta, gravar=gravar)


@app.callback()
def principal(
    verboso: Annotated[bool, typer.Option("--verboso", "-v", help="Log de depuração")] = False,
) -> None:
    configurar("DEBUG" if verboso else "INFO")


@app.command("executar")
@medir("mis_credito", "executar")
def comando_executar(
    contratos: Annotated[int, typer.Option(min=100, max=MAX_CONTRATOS)] = 8_000,
    meses: Annotated[int, typer.Option(min=1, max=MAX_MESES)] = 12,
    semente: Annotated[int, typer.Option(help="Semente da geração")] = 20261016,
    pasta: Annotated[Path, typer.Option(help="Raiz das camadas")] = PASTA_DADOS,
) -> None:
    """Gera a base com as oito falhas e roda o pipeline inteiro."""
    resultado = _rodar(contratos, meses, semente, pasta, gravar=True)
    medicao = atual()
    medicao.contar("lidas", sum(len(df) for df in resultado.bronze.values()))
    medicao.contar("gravadas", sum(len(df) for df in resultado.gold.values()))
    for motivo, quantidade in resultado.motivos_de_rejeicao().items():
        medicao.rejeitar(motivo, quantidade)
    # O cadastro de acesso nao vem da extracao, mas o modelo do Power BI le
    # ele da mesma pasta que as outras tabelas.
    gravar_parquet(
        gerar_permissoes(resultado.gold["dim_operador"]), pasta / "gold" / "dim_permissao.parquet"
    )

    tabela = Table(title="Camadas (dados simulados)")
    tabela.add_column("Tabela")
    tabela.add_column("Bronze", justify="right")
    tabela.add_column("Silver", justify="right")
    for nome, df in resultado.bronze.items():
        tabela.add_row(nome, f"{len(df):,}", f"{len(resultado.silver.get(nome, df)):,}")
    console.print(tabela)

    motivos = resultado.motivos_de_rejeicao()
    console.print(f"Linhas rejeitadas: {resultado.total_rejeitado:,}")
    for motivo, quantidade in sorted(motivos.items()):
        console.print(f"  {motivo}: {quantidade:,}")


@app.command("resultados")
def comando_resultados(
    contratos: Annotated[int, typer.Option(min=100, max=MAX_CONTRATOS)] = 8_000,
    meses: Annotated[int, typer.Option(min=1, max=MAX_MESES)] = 12,
    semente: Annotated[int, typer.Option()] = 20261016,
    destino: Annotated[Path, typer.Option()] = ARQUIVO_RESULTADOS,
) -> None:
    """Grava o resumo medido para o site. Nenhum número é escrito à mão."""
    resultado = _rodar(contratos, meses, semente, PASTA_DADOS, gravar=False)
    gold = resultado.gold
    funil = gold["gold_funil_mensal"]
    janela = gold["gold_recuperacao_janela"]
    maduras = janela[janela["madura"]]

    dados = {
        "projeto": "MIS-Recuperacao-de-Credito",
        "dados": "simulados",
        "parametros": {"contratos": contratos, "meses": meses, "semente": semente},
        "linhas_bronze": sum(len(df) for df in resultado.bronze.values()),
        "linhas_rejeitadas": resultado.total_rejeitado,
        "motivos_de_rejeicao": resultado.motivos_de_rejeicao(),
        "funil_total": {
            coluna: int(funil[coluna].sum())
            for coluna in ("acionamentos", "contatos", "cpc", "promessas", "acordos")
        },
        "taxa_de_contato": float(funil["contatos"].sum() / funil["acionamentos"].sum()),
        "conversao_em_acordo": float(funil["acordos"].sum() / funil["cpc"].sum()),
        "recuperacao_90_dias_safras_maduras": (
            float(maduras["valor_pago_na_janela"].sum() / maduras["valor_acordado"].sum())
            if not maduras.empty
            else None
        ),
        "safras_maduras": len(maduras),
        "aging": gold["gold_aging"],
        "canal": gold["gold_canal"],
    }
    gravar_resultados(dados, destino)
    console.print(f"[green]resultados gravados em {destino}[/green]")
