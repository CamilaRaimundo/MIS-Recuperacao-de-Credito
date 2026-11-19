"""Leitor dos arquivos TMDL do modelo semantico.

O TMDL e o formato de texto do modelo do Power BI, e e justamente por ser
texto que ele pode entrar em controle de versao e ser conferido por teste.
Este modulo le os arquivos e devolve o modelo como objeto, para o teste
comparar com o esquema real da camada gold.

Por que isso vale o trabalho: o erro mais comum em modelo de Power BI nao e
DAX errado, e coluna renomeada. Alguem ajusta o pipeline, a coluna muda de
nome, o TMDL continua apontando para a antiga, e o problema so aparece na
proxima atualizacao agendada, em producao, para quem abre o relatorio. Um
teste que le os dois lados pega isso antes do commit.

O leitor NAO interpreta DAX. Ele enxerga a estrutura (tabela, coluna,
medida, relacionamento, papel, grupo de calculo) e guarda a expressao como
texto, o que basta para procurar referencia a tabela e coluna.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

# Referencia a coluna em DAX: tabela[coluna] ou 'tabela com espaco'[coluna].
REFERENCIA_DE_COLUNA = re.compile(r"(?:'([^']+)'|(\w+))\[([^\]]+)\]")

# Referencia a medida em DAX: [Nome da medida], sem tabela antes.
REFERENCIA_DE_MEDIDA = re.compile(r"(?<![\w'\]])\[([^\]]+)\]")


@dataclass(frozen=True)
class Coluna:
    """Uma coluna declarada no TMDL."""

    nome: str
    tipo_de_dado: str
    coluna_de_origem: str
    oculta: bool = False
    e_chave: bool = False
    resumida_por: str | None = None
    formato: str | None = None
    ordenada_por: str | None = None
    descricao: str | None = None


@dataclass(frozen=True)
class Medida:
    """Uma medida DAX declarada no TMDL."""

    nome: str
    expressao: str
    formato: str | None = None
    pasta: str | None = None
    descricao: str | None = None


@dataclass(frozen=True)
class Tabela:
    """Uma tabela do modelo, com suas colunas e medidas."""

    nome: str
    colunas: tuple[Coluna, ...]
    medidas: tuple[Medida, ...] = ()
    e_grupo_de_calculo: bool = False

    @property
    def nomes_das_colunas(self) -> tuple[str, ...]:
        return tuple(coluna.nome for coluna in self.colunas)

    def coluna(self, nome: str) -> Coluna | None:
        for coluna in self.colunas:
            if coluna.nome == nome:
                return coluna
        return None


@dataclass(frozen=True)
class Relacionamento:
    """Um relacionamento entre duas tabelas.

    O lado `de` e sempre o lado "muitos" e o lado `para` o lado "um", que e
    a convencao do TMDL: fromColumn fica na fato, toColumn na dimensao.
    """

    nome: str
    tabela_de: str
    coluna_de: str
    tabela_para: str
    coluna_para: str
    ativo: bool = True
    direcao_do_filtro: str = "oneDirection"

    @property
    def par_de_tabelas(self) -> frozenset[str]:
        return frozenset({self.tabela_de, self.tabela_para})


@dataclass(frozen=True)
class Papel:
    """Um papel de seguranca em nivel de linha."""

    nome: str
    permissao_do_modelo: str
    filtros: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class ItemDeCalculo:
    """Um item de grupo de calculo."""

    nome: str
    expressao: str
    ordem: int | None = None
    formato_sobrescrito: str | None = None


@dataclass(frozen=True)
class GrupoDeCalculo:
    """Um grupo de calculo, com seus itens.

    O grupo mora dentro de uma tabela, entao `nome` e o nome da tabela que o
    contem, que e tambem o nome que aparece no painel.
    """

    nome: str
    precedencia: int | None
    itens: tuple[ItemDeCalculo, ...]


@dataclass(frozen=True)
class Modelo:
    """O modelo semantico inteiro, como lido dos arquivos TMDL."""

    tabelas: tuple[Tabela, ...]
    relacionamentos: tuple[Relacionamento, ...]
    papeis: tuple[Papel, ...]
    grupos_de_calculo: tuple[GrupoDeCalculo, ...]
    opcoes: tuple[str, ...]
    anotacoes: Mapping[str, str]

    @property
    def nomes_das_tabelas(self) -> tuple[str, ...]:
        return tuple(tabela.nome for tabela in self.tabelas)

    def tabela(self, nome: str) -> Tabela | None:
        for tabela in self.tabelas:
            if tabela.nome == nome:
                return tabela
        return None

    def tem_coluna(self, tabela: str, coluna: str) -> bool:
        achada = self.tabela(tabela)
        return achada is not None and achada.coluna(coluna) is not None

    @property
    def medidas(self) -> tuple[Medida, ...]:
        return tuple(medida for tabela in self.tabelas for medida in tabela.medidas)

    def nomes_das_medidas(self) -> frozenset[str]:
        return frozenset(medida.nome for medida in self.medidas)


# ─── leitura em arvore ───────────────────────────────────────────────────────
#
# O TMDL se organiza por indentacao com tabulacao, igual YAML. O leitor
# primeiro transforma o arquivo numa arvore de nos e depois interpreta a
# arvore. Separar as duas coisas deixa o codigo bem menos emaranhado do que
# tentar interpretar enquanto le.


@dataclass
class _No:
    """Um no da arvore: o cabecalho, o valor e os filhos."""

    indentacao: int
    cabecalho: str
    valor: str
    filhos: list[_No] = field(default_factory=list)

    @property
    def palavra_chave(self) -> str:
        return self.cabecalho.split(" ", 1)[0]

    @property
    def argumento(self) -> str:
        resto = self.cabecalho.split(" ", 1)
        return _sem_aspas(resto[1]) if len(resto) > 1 else ""

    def propriedade(self, nome: str) -> str | None:
        """Valor de uma propriedade `nome: valor` entre os filhos."""
        prefixo = f"{nome}:"
        for filho in self.filhos:
            if filho.cabecalho.startswith(prefixo):
                return filho.cabecalho[len(prefixo) :].strip()
        return None

    def tem_sinalizador(self, nome: str) -> bool:
        """Propriedade booleana escrita sem valor, como `isHidden`."""
        return any(filho.cabecalho == nome for filho in self.filhos)

    def filhos_com(self, palavra: str) -> Iterator[_No]:
        for filho in self.filhos:
            if filho.palavra_chave == palavra:
                yield filho

    @property
    def descricao(self) -> str | None:
        """Os comentarios `///` que o leitor guardou como descricao."""
        partes = [filho.valor for filho in self.filhos if filho.cabecalho == "///"]
        return " ".join(partes) if partes else None


def _sem_aspas(texto: str) -> str:
    recortado = texto.strip()
    if len(recortado) >= 2 and recortado[0] == recortado[-1] == "'":
        return recortado[1:-1]
    return recortado


def _indentacao(linha: str) -> int:
    return len(linha) - len(linha.lstrip("\t"))


def _achatar(linhas: Sequence[str]) -> list[_No]:
    """Transforma as linhas numa lista de nos, com a indentacao de cada um.

    Tres formas de valor aparecem no TMDL e as tres precisam de tratamento
    diferente:

    * `chave = valor` numa linha, para expressao curta;
    * `chave = ``` ` e o valor cercado por tres acentos graves, para
      expressao de varias linhas;
    * `chave =` e o valor nas linhas seguintes, mais indentadas, sem cerca,
      que e como o TMDL escreve filtro de papel e item de grupo de calculo.
    """
    nos: list[_No] = []
    i = 0
    while i < len(linhas):
        linha = linhas[i]
        recortada = linha.strip()

        if not recortada:
            i += 1
            continue

        indentacao = _indentacao(linha)

        # Comentario de documentacao. Guardado como no proprio, para a
        # descricao chegar ao objeto e poder ser conferida.
        if recortada.startswith("///"):
            nos.append(_No(indentacao, "///", recortada[3:].strip()))
            i += 1
            continue

        if recortada.endswith("= ```"):
            cabecalho = recortada[: -len("= ```")].strip()
            i += 1
            corpo: list[str] = []
            while i < len(linhas) and linhas[i].strip() != "```":
                corpo.append(linhas[i].strip())
                i += 1
            i += 1  # pula a cerca de fechamento
            nos.append(_No(indentacao, cabecalho, "\n".join(corpo)))
            continue

        if recortada.endswith("="):
            cabecalho = recortada[:-1].strip()
            i += 1
            corpo = []
            # A expressao de varias linhas fica um nivel MAIS fundo que as
            # propriedades do objeto, e e essa diferenca que separa as duas
            # coisas. Parar em `<= indentacao` engoliria a propriedade que
            # vem depois da expressao, como o `ordinal:` de um item de
            # grupo de calculo, e ela desapareceria do modelo lido.
            while i < len(linhas):
                proxima = linhas[i]
                if not proxima.strip():
                    i += 1
                    continue
                if _indentacao(proxima) <= indentacao + 1:
                    break
                corpo.append(proxima.strip())
                i += 1
            nos.append(_No(indentacao, cabecalho, "\n".join(corpo)))
            continue

        if " = " in recortada:
            cabecalho, _, valor = recortada.partition(" = ")
            nos.append(_No(indentacao, cabecalho.strip(), valor.strip()))
            i += 1
            continue

        nos.append(_No(indentacao, recortada, ""))
        i += 1

    return nos


def _aninhar(nos: Sequence[_No]) -> list[_No]:
    """Monta a arvore a partir da lista achatada, pela indentacao."""
    raiz: list[_No] = []
    pilha: list[_No] = []
    for no in nos:
        while pilha and pilha[-1].indentacao >= no.indentacao:
            pilha.pop()
        if pilha:
            pilha[-1].filhos.append(no)
        else:
            raiz.append(no)
        pilha.append(no)
    return raiz


def ler_arvore(texto: str) -> list[_No]:
    """Le um arquivo TMDL e devolve a arvore de nos."""
    return _aninhar(_achatar(texto.splitlines()))


# ─── interpretacao ──────────────────────────────────────────────────────────


def _coluna_de(no: _No) -> Coluna:
    return Coluna(
        nome=no.argumento,
        tipo_de_dado=no.propriedade("dataType") or "",
        coluna_de_origem=no.propriedade("sourceColumn") or no.argumento,
        oculta=no.tem_sinalizador("isHidden"),
        e_chave=no.tem_sinalizador("isKey"),
        resumida_por=no.propriedade("summarizeBy"),
        formato=no.propriedade("formatString"),
        ordenada_por=no.propriedade("sortByColumn"),
        descricao=no.descricao,
    )


def _medida_de(no: _No) -> Medida:
    return Medida(
        nome=no.argumento,
        expressao=no.valor,
        formato=no.propriedade("formatString"),
        pasta=no.propriedade("displayFolder"),
        descricao=no.descricao,
    )


def _tabela_de(no: _No) -> Tabela:
    return Tabela(
        nome=no.argumento,
        colunas=tuple(_coluna_de(filho) for filho in no.filhos_com("column")),
        medidas=tuple(_medida_de(filho) for filho in no.filhos_com("measure")),
        e_grupo_de_calculo=any(no.filhos_com("calculationGroup")),
    )


def _relacionamento_de(no: _No) -> Relacionamento:
    de = no.propriedade("fromColumn") or ""
    para = no.propriedade("toColumn") or ""
    tabela_de, _, coluna_de = de.partition(".")
    tabela_para, _, coluna_para = para.partition(".")
    return Relacionamento(
        nome=no.argumento,
        tabela_de=_sem_aspas(tabela_de),
        coluna_de=_sem_aspas(coluna_de),
        tabela_para=_sem_aspas(tabela_para),
        coluna_para=_sem_aspas(coluna_para),
        # O TMDL omite isActive quando o relacionamento esta ativo, entao a
        # ausencia da propriedade significa ativo.
        ativo=no.propriedade("isActive") != "false",
        direcao_do_filtro=(no.propriedade("crossFilteringBehavior") or "oneDirection"),
    )


def _papel_de(no: _No) -> Papel:
    filtros = {filho.argumento: filho.valor for filho in no.filhos_com("tablePermission")}
    return Papel(
        nome=no.argumento,
        permissao_do_modelo=no.propriedade("modelPermission") or "",
        filtros=filtros,
    )


def _item_de_calculo_de(no: _No) -> ItemDeCalculo:
    ordem = no.propriedade("ordinal")
    formato = None
    for filho in no.filhos_com("formatStringDefinition"):
        formato = filho.valor
    return ItemDeCalculo(
        nome=no.argumento,
        expressao=no.valor,
        ordem=int(ordem) if ordem is not None else None,
        formato_sobrescrito=formato,
    )


def _grupo_de(tabela: _No, grupo: _No) -> GrupoDeCalculo:
    """Monta o grupo de calculo a partir da tabela que o contem.

    O nome vem da tabela porque o no `calculationGroup` nao tem nome
    proprio: no modelo tabular o grupo e uma propriedade da tabela.
    """
    precedencia = grupo.propriedade("precedence")
    return GrupoDeCalculo(
        nome=tabela.argumento,
        precedencia=int(precedencia) if precedencia else None,
        itens=tuple(_item_de_calculo_de(filho) for filho in grupo.filhos_com("calculationItem")),
    )


# Palavras que aparecem no corpo do `model` como opcao sem valor.
_PROPRIEDADES_DO_MODELO = frozenset(
    {
        "culture",
        "defaultPowerBIDataSourceVersion",
        "sourceQueryCulture",
        "dataAccessOptions",
    }
)


def _ler_modelo(raiz: Sequence[_No]) -> tuple[tuple[str, ...], dict[str, str]]:
    """Devolve as opcoes sem valor e as anotacoes do arquivo model.tmdl."""
    opcoes: list[str] = []
    anotacoes: dict[str, str] = {}
    for no in raiz:
        if no.palavra_chave != "model":
            continue
        for filho in no.filhos:
            if filho.palavra_chave == "annotation":
                anotacoes[filho.cabecalho.split(" ", 1)[1].strip()] = filho.valor
            elif filho.cabecalho == "///":
                continue
            elif ":" in filho.cabecalho:
                nome = filho.cabecalho.split(":", 1)[0]
                if nome not in _PROPRIEDADES_DO_MODELO:
                    opcoes.append(filho.cabecalho)
            else:
                opcoes.append(filho.cabecalho)
    return tuple(opcoes), anotacoes


def ler_pasta(definicao: Path) -> Modelo:
    """Le a pasta `definition` de um modelo semantico inteiro.

    Espera a estrutura que o Power BI grava: `model.tmdl`,
    `relationships.tmdl`, `roles.tmdl`, `calculationGroups.tmdl` e a pasta
    `tables` com um arquivo por tabela.
    """
    tabelas: list[Tabela] = []
    relacionamentos: list[Relacionamento] = []
    papeis: list[Papel] = []
    grupos: list[GrupoDeCalculo] = []

    for arquivo in sorted((definicao / "tables").glob("*.tmdl")):
        for no in ler_arvore(arquivo.read_text(encoding="utf-8")):
            if no.palavra_chave != "table":
                continue
            tabelas.append(_tabela_de(no))
            for filho in no.filhos_com("calculationGroup"):
                grupos.append(_grupo_de(no, filho))

    for arquivo in sorted(definicao.glob("*.tmdl")):
        raiz = ler_arvore(arquivo.read_text(encoding="utf-8"))
        for no in raiz:
            if no.palavra_chave == "relationship":
                relacionamentos.append(_relacionamento_de(no))
            elif no.palavra_chave == "role":
                papeis.append(_papel_de(no))

    opcoes, anotacoes = _ler_modelo(
        ler_arvore((definicao / "model.tmdl").read_text(encoding="utf-8"))
    )

    return Modelo(
        tabelas=tuple(tabelas),
        relacionamentos=tuple(relacionamentos),
        papeis=tuple(papeis),
        grupos_de_calculo=tuple(grupos),
        opcoes=opcoes,
        anotacoes=anotacoes,
    )


def colunas_referenciadas(dax: str) -> set[tuple[str, str]]:
    """Pares (tabela, coluna) citados numa expressao DAX.

    Serve para o teste conferir que toda referencia do DAX existe no modelo.
    Nao e analise sintatica: e busca por padrao `tabela[coluna]`, que e o
    bastante para pegar coluna renomeada.
    """
    achadas: set[tuple[str, str]] = set()
    for com_aspas, sem_aspas, coluna in REFERENCIA_DE_COLUNA.findall(dax):
        achadas.add((com_aspas or sem_aspas, coluna))
    return achadas


def medidas_referenciadas(dax: str) -> set[str]:
    """Nomes de medida citados numa expressao DAX, no formato `[Nome]`.

    A expressao regular exige que nao haja identificador antes do colchete,
    para nao confundir `tabela[coluna]` com referencia a medida.
    """
    return set(REFERENCIA_DE_MEDIDA.findall(dax))
