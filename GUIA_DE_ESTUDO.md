# Guia de estudo do MIS de Recuperação de Crédito

Este é o projeto que conversa com a sua experiência em cobrança: carteira,
canal, campanha, retorno. Em entrevista de BI ele vale mais que os outros
porque mostra as três coisas que separam júnior de pleno: modelagem,
DAX com intenção e segurança.

## Ordem de leitura

1. `src/mis_credito/domain/indicadores.py`: os dez indicadores, em Python.
   Entenda cada um antes de ver em DAX.
2. `sql/ddl/01_modelo_estrela.sql`: o modelo estrela e o comentário do topo,
   que explica o que **não** existe e por quê.
3. `powerbi/.../tables/Medidas.tmdl`: as 34 medidas. Compare com o Python.
4. `powerbi/.../roles.tmdl` e `sql/consultas/08_rls_simulado.sql`: o RLS.
5. `src/mis_credito/application/pipeline.py`: bronze, silver e gold.
6. `tests/`: comece por `tests/unit/test_modelo_semantico.py`.

## Os conceitos que você precisa dominar

### Modelo estrela

Fato guarda evento (acionamento, acordo, pagamento), com chave para as
dimensões e números que se somam. Dimensão guarda descrição (contrato,
operador, data). O caminho de qualquer fato para qualquer dimensão tem um
salto só.

Pergunta típica: "por que não floco de neve?" Resposta: a normalização
economizaria pouco espaço e custaria um relacionamento a mais em toda
consulta, deixando o DAX mais lento e mais difícil de ler.

### Granularidade

Antes de qualquer tabela, a pergunta é "uma linha representa o quê?". Em
`fato_acionamento`, uma tentativa de contato. Em `fato_acordo`, um acordo.
Misturar granularidades é a origem do fan-out (veja a consulta 18 do SQL Analítico).

### Contexto de filtro e CALCULATE

`CALCULATE` muda o contexto de filtro. Em `Contatos`, ele conta as linhas de
acionamento **com o filtro adicional** `resultado <> "sem contato"`. Saiba
explicar com suas palavras: "a medida conta o que o visual pede, mais a
condição que eu coloquei".

### DIVIDE e não a barra

`DIVIDE(a, b)` devolve vazio quando `b` é zero. A barra devolve infinito ou
erro. Em painel, vazio é honesto; infinito parece defeito.

### DISTINCTCOUNT e não COUNTROWS em `Acordos`

Depois de um relacionamento, a mesma linha de acordo pode aparecer mais de
uma vez no contexto. Contar linha inflaria; contar id distinto, não.

### Grupo de cálculo

A tabela `Comparacao` aplica a mesma transformação (mês anterior, ano
anterior, acumulado) a qualquer medida. Sem ela, cada medida precisaria de
seis versões. Pergunta típica: "como você evitaria 200 medidas no modelo?".

### RLS dinâmico

Um papel só, filtro comparando `USERPRINCIPALNAME()` com a tabela de
permissões. Três pontos para falar:

1. **Negação por padrão**: quem não está cadastrado não vê nada.
2. **Filtro em direção única**: com bidirecional, a fato traria de volta
   linhas que o RLS escondeu.
3. **E-mail único**: o teste pegou duas supervisoras homônimas com o mesmo
   e-mail. Pelo RLS, uma veria a equipe da outra. Essa história é ótima para
   entrevista, porque é um defeito de segurança real achado por teste.

### Bronze, silver e gold

- **Bronze**: como veio, sem tocar. É de onde se reprocessa quando a regra
  muda.
- **Silver**: tipado, deduplicado, com o que foi rejeitado separado e com
  motivo. Nada some em silêncio.
- **Gold**: no formato que o consumo precisa (modelo estrela e tabelas
  agregadas).

## As métricas de cobrança

| Métrica | Fórmula | Armadilha |
| --- | --- | --- |
| Taxa de contato | contatos / acionamentos | Mede a qualidade da base de telefones antes da operação |
| CPC | contato com a pessoa certa | Existem dois denominadores no mercado |
| Taxa de promessa | promessas / CPC | Sobre CPC, não sobre acionamentos |
| Conversão em acordo | acordos / CPC | |
| Taxa de quebra | acordos quebrados / acordos fechados | O denominador é o fechado no período |
| Recuperação | pago / acordado, por safra | Safra recente parece ruim por ter menos tempo |
| Recuperação em 90 dias | pago nos 90 primeiros dias / acordado | Compara safras no mesmo prazo |
| Roll rate | contratos que passam de uma faixa de atraso para a seguinte | Lê a deterioração da carteira |

## Perguntas de entrevista, com a resposta

**"Como você garante que o número do painel está certo?"**
Três camadas: o indicador está em Python com teste contra valor calculado à
mão; a mesma conta está em SQL e o teste compara SQL e Python; e o modelo
do Power BI é testado para não citar coluna que não existe.

**"O que você faz quando o dado chega sujo?"**
Separo na silver com o motivo escrito, conto, e o painel mostra quantas linhas
foram rejeitadas. O teste prova que cada tipo de falha é pego e que nenhuma
linha boa é descartada.

**"Já usou RLS?"**
Sim, dinâmico. Explique os três pontos acima e conte a história do e-mail
homônimo.

**"Por que versionar o modelo em TMDL?"**
Para revisar DAX em pull request, ver o que mudou entre versões e testar o
modelo automaticamente. Arquivo `.pbix` é binário: não dá para fazer nada
disso.

**"Qual indicador você olharia primeiro numa operação nova?"**
Recuperação em 90 dias por safra madura, porque é resultado, e não atividade.
Depois taxa de contato, porque é o primeiro gargalo do funil.

## Exercícios

1. Crie a medida `Acordos por operador` e teste no Desktop.
2. Mude o relacionamento de acionamento para operador para bidirecional e
   rode `pytest`. Veja qual teste falha e por quê.
3. Escreva em SQL a taxa de quebra por canal e compare com a medida DAX.
4. Monte a página 4 (safras) seguindo `docs/paginas_do_relatorio.md`.
