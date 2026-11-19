# Páginas do relatório

O relatório é montado no Power BI Desktop sobre o modelo semântico deste
projeto. Esta é a especificação de cada página: pergunta que ela responde,
visuais e medidas. Toda página tem, no rodapé, `Ultima atualizacao` e
`Selo de dados simulados`.

## Princípios de layout

- Uma pergunta de negócio por página. O título da página é a pergunta.
- Cartões de KPI no topo, da esquerda para a direita na ordem do funil.
- Cor de destaque só para o que exige ação (abaixo da meta). O resto em cinza.
- Filtros de período, canal e faixa de atraso no painel lateral, sincronizados
  entre as páginas.
- Nenhum gráfico de pizza com mais de três fatias; nenhum eixo cortado.

## 1. Visão executiva: a operação está recuperando o esperado?

| Visual | Medidas | Observação |
| --- | --- | --- |
| Cartões | Valor recuperado, Recuperacao em 90 dias, Atingimento da meta, Taxa de quebra | Atingimento em vermelho abaixo de 100% |
| Linha mensal | Recuperacao em 90 dias com o grupo de cálculo Comparacao (Atual e Ano anterior) | Só safras maduras |
| Barras horizontais | Valor recuperado por produto | Ordenado do maior para o menor |

## 2. Funil: onde a operação perde gente?

| Visual | Medidas | Observação |
| --- | --- | --- |
| Funil | Acionamentos, Contatos, CPC, Promessas, Acordos | Rótulo com o valor e a taxa da etapa |
| Matriz | Taxa de contato, CPC sobre acionamentos, CPC sobre contatos, Taxa de promessa por mês | Mostra as duas definições de CPC lado a lado |

## 3. Canais: qual canal converte?

| Visual | Medidas | Observação |
| --- | --- | --- |
| Dispersão | Eixo X Acionamentos, eixo Y Conversao em acordo, tamanho Valor recuperado, por canal | Volume contra eficiência |
| Tabela | Por canal: Taxa de contato, Conversao em acordo, Ticket medio | |

## 4. Safras: os acordos estão sendo pagos?

| Visual | Medidas | Observação |
| --- | --- | --- |
| Matriz de safra | Linhas: mês do acordo. Valores: Recuperacao, Recuperacao em 90 dias, Safra madura | Formatação condicional em escala de uma cor |
| Colunas | Acordos quebrados por mês | |

## 5. Carteira: como está o atraso?

| Visual | Medidas | Observação |
| --- | --- | --- |
| Colunas empilhadas 100% | Saldo da carteira por faixa de atraso e produto | Aging |
| Cartões | Saldo da carteira, Desconto medio | |

## 6. Produtividade: quem produz mais por hora?

| Visual | Medidas | Observação |
| --- | --- | --- |
| Tabela por operador | Acionamentos, CPC por hora, Acordos por hora, Valor por hora | Sempre com a contagem ao lado da taxa |
| Barras | Valor por hora por equipe | Com RLS, o supervisor só vê a própria equipe |

## Como testar o RLS no Desktop

Modelagem > Exibir como > marcar o papel `Operacao` e informar, em "Outro
usuário", um e-mail de supervisor da tabela `dim_permissao`. A página de
produtividade deve mostrar só a equipe dele. Com um e-mail que não está na
tabela, nenhuma linha aparece.
