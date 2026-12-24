# MIS de Recuperação de Crédito

[![CI](https://github.com/CamilaRaimundo/MIS-Recuperacao-de-Credito/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/CamilaRaimundo/MIS-Recuperacao-de-Credito/actions/workflows/ci.yml)

Parte do [Portfólio de Ciência de Dados](https://github.com/CamilaRaimundo/Portfolio-Ciencia-de-Dados) de Camila Pereira Raimundo. Site do projeto: [mis-recuperacao-de-credito.vercel.app](https://mis-recuperacao-de-credito.vercel.app).

Painel gerencial de uma operação de cobrança, do dado bruto ao modelo
semântico do Power BI: pipeline em camadas bronze, silver e gold, modelo
estrela, 34 medidas DAX, grupo de cálculo para comparação de períodos e
segurança em nível de linha dinâmica.

> **Dados simulados.** Nenhuma empresa, cliente ou pessoa real aparece aqui.
> Os parâmetros da carteira são ancorados em dado público do Banco Central
> (séries 21084, 21114, 21127 e 21129 do SGS) para os números ficarem na
> ordem de grandeza do setor.

![O funil perde mais entre acionar e falar com a pessoa certa.](docs/resultado.png)

## O problema de negócio

Uma operação de cobrança mede atividade (quantas ligações, quantas
mensagens) com facilidade e mede resultado (quanto dinheiro voltou) com
dificuldade. O MIS existe para ligar as duas pontas: mostrar onde o funil
perde gente, qual canal converte, qual safra de acordos está pagando e qual
equipe produz mais por hora trabalhada.

## O que está medido

Base padrão: 8.000 contratos, 12 meses, semente 20261016. Os números abaixo
saem de `resultados/resultados.json`, gerado por `python -m mis_credito
resultados`.

| Indicador | Valor |
| --- | ---: |
| Linhas na bronze | 225.522 |
| Linhas rejeitadas na silver, com motivo | 2.150 |
| Acionamentos | 190.841 |
| Taxa de contato | 23,8% |
| Conversão de CPC em acordo | 14,2% |
| Recuperação em 90 dias, safras maduras | 18,0% |

## Três decisões que um gestor de BI vai perguntar

**1. Recuperação por safra engana; por janela fixa, não.** Olhando o
acumulado, a safra de janeiro recupera muito mais que a de dezembro, e a
conclusão óbvia é que a operação piorou. Está errada: a safra de dezembro
teve poucos dias de vida. A medida `Recuperacao em 90 dias` compara todas as
safras no mesmo prazo e marca como imatura a que ainda não completou 90 dias.

**2. CPC tem duas definições no mercado, com o mesmo nome.** CPC sobre
acionamentos e CPC sobre contatos aparecem lado a lado no painel, com a
definição na descrição da medida. Comparar o CPC de duas empresas sem saber
qual denominador cada uma usa é comparar coisas diferentes.

**3. RLS dinâmico com negação por padrão.** Um papel só, que compara
`USERPRINCIPALNAME()` com a tabela de permissões. Supervisor vê a própria
equipe, gerente vê o site, diretoria vê tudo e **quem não está cadastrado não
vê nada**. A mesma regra está em SQL (`sql/consultas/08_rls_simulado.sql`) e é
testada com quatro perfis, incluindo uma tentativa de injeção.

## Arquitetura

```mermaid
flowchart LR
    A[Gerador<br/>8 tipos de falha] --> B[Bronze<br/>como veio]
    B --> C[Silver<br/>tipado, deduplicado,<br/>rejeitados com motivo]
    C --> D[Gold<br/>modelo estrela]
    D --> E[PostgreSQL<br/>DDL com FK e CHECK]
    D --> F[Power BI<br/>PBIP + TMDL]
    D --> G[resultados.json<br/>site]
    H[API do Banco Central] -.calibra.-> A
```

Camadas internas: `domain` (indicadores e regras, sem pandas de entrada e
saída quando possível), `application` (pipeline), `infrastructure` (gerador,
leitor de TMDL) e `cli`.

## O modelo semântico

Fica em [`powerbi/MIS-Recuperacao.SemanticModel`](powerbi/MIS-Recuperacao.SemanticModel)
no formato PBIP com TMDL, que é texto e entra no Git. Isso permite revisar
DAX em pull request e testar o modelo:

- toda coluna citada em DAX existe na tabela;
- toda medida citada por outra medida existe;
- as colunas do modelo são exatamente as da camada gold;
- nenhum relacionamento é bidirecional (bidirecional vaza o RLS);
- o documento do devedor fica oculto (minimização da LGPD).

O [dicionário de medidas](docs/dicionario_de_medidas.md) é gerado do próprio
modelo. O layout das páginas do relatório está em
[docs/paginas_do_relatorio.md](docs/paginas_do_relatorio.md).

## Qualidade de dados

O gerador injeta oito tipos de falha que aparecem em extração real de
sistema de cobrança e devolve a lista exata do que sujou:

1. data no futuro (relógio errado ou ajuste manual);
2. duração de chamada negativa (diferença de carimbo na virada do dia);
3. operador que não existe mais no cadastro;
4. resultado com grafia diferente (espaço no fim);
5. linha duplicada inteira (carga reprocessada);
6. acordo sem contrato correspondente;
7. valor acordado maior que o valor original;
8. pagamento negativo (estorno gravado errado). Os testes conferem que a
silver pega cada uma e que **nenhuma linha boa é rejeitada**.

## Como rodar

```bash
uv sync --all-groups

uv run python -m mis_credito executar          # gera a base e roda as camadas
uv run python -m mis_credito resultados        # grava resultados/resultados.json
uv run python scripts/gerar_tmdl.py            # regrava o TMDL a partir da gold
uv run python scripts/gerar_dicionario.py      # regrava o dicionário de medidas
```

Para abrir no Power BI Desktop, siga [docs/abrir_no_power_bi.md](docs/abrir_no_power_bi.md).

## Como testar

```bash
uv run pytest -m "not integration and not live"
docker compose up -d && uv run pytest -m integration
```

## Limites declarados

- A base é sintética. Os parâmetros vêm de dado público, mas a relação entre
  canal, faixa de atraso e resposta é hipótese, não estimativa.
- As horas logadas são estimadas por dias com atividade vezes uma jornada
  média de discagem. Numa operação real viriam da telefonia.
- O relatório (as páginas com os visuais) é montado no Power BI Desktop sobre
  este modelo. O que é versionado e testado é o modelo semântico.

## LGPD

Ver [docs/lgpd.md](docs/lgpd.md).

## Autora

Camila Pereira Raimundo. [LinkedIn](https://www.linkedin.com/in/camila-pereira-raimundo)
· [GitHub](https://github.com/CamilaRaimundo)
