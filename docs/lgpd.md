# LGPD no MIS de Recuperação de Crédito

Os dados deste projeto são simulados, mas o desenho segue o que seria exigido
de um MIS de cobrança real, que trata dado pessoal de devedor (Lei 13.709/2018).

## Base legal

Numa operação real, o tratamento para cobrança se apoia no **exercício
regular de direitos** e na **proteção do crédito** (art. 7º, VI e X). O MIS é
uso gerencial desse mesmo tratamento: precisa respeitar a finalidade e não
pode virar ferramenta de exposição do devedor.

## Princípios aplicados (art. 6º)

| Princípio | Como aparece aqui |
| --- | --- |
| Finalidade | O painel responde perguntas sobre a operação, não sobre pessoas |
| Necessidade (minimização) | `documento_devedor` e `cnpj_credor` ficam ocultos no modelo; a análise é por faixa, canal e equipe |
| Segurança | RLS dinâmico com negação por padrão; consulta parametrizada; nenhum dado pessoal em log |
| Prevenção | Teste que impede relacionamento bidirecional e e-mail de RLS compartilhado |
| Transparência | Dicionário de medidas gerado do modelo; motivo de cada linha rejeitada |

## Dado pessoal fictício

- O documento do devedor é gerado com **dígito verificador inválido de
  propósito** (`shared/ficticio.py`). CPF válido pertence a alguém; publicar
  milhares deles seria publicar documento de pessoas reais.
- E-mails usam os domínios reservados `.invalid` e `.test` (RFC 2606), que não
  entregam mensagem para ninguém.

## Log

O `shared/registro.py` grava log estruturado em JSON com contagens e nomes de
tabela. Nenhuma linha de dado vai para o log.

## Retenção

Num ambiente real, a gold do MIS guardaria só o período necessário para a
comparação anual (24 meses), e a bronze seria descartada depois do
reprocessamento confirmado.
