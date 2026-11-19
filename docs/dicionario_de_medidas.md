# Dicionário de medidas

Gerado por `scripts/gerar_dicionario.py` a partir do modelo TMDL.
Não edite à mão: rode o script de novo.

## 01 Funil

| Medida | Formato | DAX | Descrição |
| --- | --- | --- | --- |
| Acionamentos | `#,0` | `COUNTROWS(fato_acionamento)` | Total de tentativas de contato no periodo. |
| Contatos | `#,0` | `CALCULATE( COUNTROWS(fato_acionamento), fato_acionamento[resultado] <> "sem contato" )` | Acionamentos em que alguem atendeu, nem que fosse outra pessoa. |
| CPC | `#,0` | `CALCULATE( COUNTROWS(fato_acionamento), fato_acionamento[resultado] IN { "CPC", "promessa" } )` | Contato com a pessoa certa: falou com quem pode negociar. Contato com terceiro nao entra. |
| Promessas | `#,0` | `CALCULATE( COUNTROWS(fato_acionamento), fato_acionamento[resultado] = "promessa" )` |  |
| Acordos | `#,0` | `DISTINCTCOUNT(fato_acordo[id_acordo])` | DISTINCTCOUNT e nao COUNTROWS: depois de um relacionamento, a mesma linha pode aparecer duas vezes e contar linha inflaria. |

## 02 Taxas

| Medida | Formato | DAX | Descrição |
| --- | --- | --- | --- |
| Taxa de contato | `0.0%` | `DIVIDE([Contatos], [Acionamentos])` | Contatos sobre acionamentos. Mede a qualidade da base e do discador: telefone errado aparece aqui antes de qualquer outro lugar. |
| CPC sobre acionamentos | `0.0%` | `DIVIDE([CPC], [Acionamentos])` | A definicao que usa o total de chamadas no denominador. Existe tambem CPC sobre contatos, que da numero bem maior, e as duas aparecem no mercado com o mesmo nome. |
| CPC sobre contatos | `0.0%` | `DIVIDE([CPC], [Contatos])` | A outra definicao de CPC. Esta no painel ao lado da primeira de proposito, para a diferenca ficar visivel. |
| Taxa de promessa | `0.0%` | `DIVIDE([Promessas], [CPC])` | Sobre CPC, nao sobre acionamentos: mede a eficacia da negociacao, e so entra quem chegou a falar com o devedor. |
| Conversao em acordo | `0.0%` | `DIVIDE([Acordos], [CPC])` |  |
| Promessa que virou acordo | `0.0%` | `DIVIDE([Acordos], [Promessas])` | Quanto da intencao vira contrato formalizado. |

## 03 Dinheiro

| Medida | Formato | DAX | Descrição |
| --- | --- | --- | --- |
| Valor acordado | `\R$ #,0.00` | `SUM(fato_acordo[valor_acordado])` |  |
| Valor original | `\R$ #,0.00` | `SUM(fato_acordo[valor_original])` |  |
| Desconto concedido | `\R$ #,0.00` | `SUM(fato_acordo[desconto])` |  |
| Valor recuperado | `\R$ #,0.00` | `SUM(fato_pagamento[valor_pago])` | O indicador de resultado da operacao. Os outros medem atividade; este mede dinheiro que entrou. |
| Ticket medio | `\R$ #,0.00` | `DIVIDE([Valor acordado], [Acordos])` |  |
| Desconto medio | `0.0%` | `DIVIDE([Desconto concedido], [Valor original])` | Razao entre a soma dos descontos e a soma dos valores originais, e nao a media dos percentuais de desconto. A media dos percentuais daria peso igual a um acordo de 200 reais e a um de 50 mil, e numa carteira com muitos contratos pequenos isso distorce a politica comercial inteira. |
| Saldo da carteira | `\R$ #,0.00` | `SUM(dim_contrato[saldo])` |  |

## 04 Recuperacao

| Medida | Formato | DAX | Descrição |
| --- | --- | --- | --- |
| Recuperacao | `0.0%` | `DIVIDE([Valor recuperado], [Valor acordado])` | Valor pago sobre valor acordado, pela safra do acordo.  ATENCAO na leitura: safra recente sempre recupera menos, porque teve menos tempo. Para comparar safras entre si, use [Recuperacao em 90 dias]. |
| Recuperacao em 90 dias | `0.0%` | `VAR DiasDaJanela = 90 VAR Resultado = CALCULATE( SUM(fato_pagamento[valor_pago]), FILTER( fato_pagamento, DATEDIFF( RELATED(fato_acordo[data_acordo]), fato_pagamento[data_pagamento], DAY ) <= DiasDaJanela ) ) RETURN DIVIDE(Resultado, [Valor acordado])` | Recuperacao contando so os primeiros 90 dias de vida de cada safra.  Esta medida existe por causa de um erro de leitura real: olhando a recuperacao acumulada, a safra de janeiro recupera 46% e a de dezembro 0%, e parece que a operacao desabou. Fixando a janela, o mesmo dado mostra 17% a 20% em todas as safras maduras. |
| Safra madura | `` | `VAR DataDeCorte = MAX(fato_pagamento[data_pagamento]) VAR DataDoAcordo = MIN(fato_acordo[data_acordo]) RETURN IF(DATEDIFF(DataDoAcordo, DataDeCorte, DAY) >= 90, "Sim", "Nao")` | Safra que ainda nao completou 90 dias nao e comparavel com as outras, e o painel marca isso em vez de deixar o numero enganar. |
| Acordos quebrados | `#,0` | `CALCULATE( DISTINCTCOUNT(fato_acordo[id_acordo]), fato_acordo[status] = "quebrado" )` |  |
| Taxa de quebra | `0.0%` | `DIVIDE([Acordos quebrados], [Acordos])` | O denominador e o acordo FECHADO no periodo, nao o acordo que quebrou no periodo. Misturar os dois e o erro de safra: um acordo de marco que quebra em maio pertence a marco. |

## 05 Produtividade

| Medida | Formato | DAX | Descrição |
| --- | --- | --- | --- |
| Operadores ativos | `#,0` | `CALCULATE( DISTINCTCOUNT(fato_acionamento[id_operador]), fato_acionamento[id_operador] <> BLANK() )` |  |
| Horas logadas | `#,0.0` | `-- Dias distintos em que o operador acionou, vezes a jornada -- media de discagem. Operador de cobranca nao fica seis horas -- discando: tem pausa, treinamento e reuniao. VAR JornadaMedia = 5.0 VAR DiasLogados = CALCULATE( DISTINCTCOUNT(fato_acionamento[data]), fato_acionamento[id_operador] <> BLANK() ) RETURN DiasLogados * JornadaMedia` |  |
| CPC por hora | `#,0.00` | `DIVIDE([CPC], [Horas logadas])` |  |
| Acordos por hora | `#,0.000` | `DIVIDE([Acordos], [Horas logadas])` |  |
| Valor por hora | `\R$ #,0.00` | `DIVIDE([Valor recuperado], [Horas logadas])` | Hora logada, e nao hora contratada: operador em treinamento nao esta discando, e dividir pela jornada inteira penaliza quem teve menos tempo de discagem sem ter culpa. |

## 06 Metas

| Medida | Formato | DAX | Descrição |
| --- | --- | --- | --- |
| Meta de recuperacao | `0.0%` | `0.20` | Meta fixa de 20% de recuperacao em 90 dias, coerente com o que a base entrega. Numa operacao real ela viria de uma tabela de metas por mes e por carteira. |
| Atingimento da meta | `0.0%` | `DIVIDE([Recuperacao em 90 dias], [Meta de recuperacao])` |  |
| Recuperacao do mes anterior | `\R$ #,0.00` | `CALCULATE( [Valor recuperado], DATEADD(dim_calendario[data], -1, MONTH) )` |  |
| Variacao sobre o mes anterior | `+0.0%;-0.0%;0.0%` | `VAR Atual = [Valor recuperado] VAR Anterior = [Recuperacao do mes anterior] RETURN DIVIDE(Atual - Anterior, Anterior)` | DIVIDE e nao a barra: com o primeiro mes da serie, o denominador e vazio e a barra devolveria erro no visual. |

## 07 Qualidade

| Medida | Formato | DAX | Descrição |
| --- | --- | --- | --- |
| Ultima atualizacao | `` | `"Dados de " & FORMAT(MAX(fato_acionamento[data_hora]), "dd/MM/yyyy")` | Fica visivel em toda pagina. Painel sem data de atualizacao gera a pergunta "isso esta atualizado?" em toda reuniao. |
| Selo de dados simulados | `` | `"DADOS SIMULADOS"` | Exigencia de etica do portfolio: aparece em todas as paginas. |

## Grupo de cálculo: Comparacao

- Atual
- Acumulado no mes
- Acumulado no ano
- Mes anterior
- Ano anterior
- Variacao sobre o mes anterior
- Variacao sobre o ano anterior
