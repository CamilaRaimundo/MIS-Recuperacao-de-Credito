"""Gera o dicionário de medidas a partir do próprio modelo TMDL.

O dicionário escrito à mão envelhece no primeiro ajuste de DAX e ninguém
percebe. Gerado do modelo, ele é sempre o retrato do que o Power BI calcula.

Rodar:  uv run python scripts/gerar_dicionario.py
"""

from __future__ import annotations

from pathlib import Path

from mis_credito.infrastructure.tmdl import ler_pasta

RAIZ = Path(__file__).resolve().parents[1]
DEFINICAO = RAIZ / "powerbi" / "MIS-Recuperacao.SemanticModel" / "definition"
DESTINO = RAIZ / "docs" / "dicionario_de_medidas.md"


def _celula(texto: str | None) -> str:
    return (texto or "").replace("\n", " ").replace("|", "\\|").strip()


def montar() -> str:
    modelo = ler_pasta(DEFINICAO)
    linhas = [
        "# Dicionário de medidas",
        "",
        "Gerado por `scripts/gerar_dicionario.py` a partir do modelo TMDL.",
        "Não edite à mão: rode o script de novo.",
        "",
    ]
    medidas = [m for t in modelo.tabelas for m in t.medidas]
    for pasta in sorted({m.pasta or "Sem pasta" for m in medidas}):
        linhas += [
            f"## {pasta}",
            "",
            "| Medida | Formato | DAX | Descrição |",
            "| --- | --- | --- | --- |",
        ]
        for medida in (m for m in medidas if (m.pasta or "Sem pasta") == pasta):
            dax = " ".join(medida.expressao.split())
            linhas.append(
                f"| {medida.nome} | `{_celula(medida.formato)}` | `{_celula(dax)}` | {_celula(medida.descricao)} |"
            )
        linhas.append("")
    for grupo in modelo.grupos_de_calculo:
        linhas += [f"## Grupo de cálculo: {grupo.nome}", ""]
        linhas += [f"- {item.nome}" for item in grupo.itens]
        linhas.append("")
    return "\n".join(linhas)


def main() -> int:
    DESTINO.write_text(montar(), encoding="utf-8")
    print(f"dicionário gravado em {DESTINO}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
