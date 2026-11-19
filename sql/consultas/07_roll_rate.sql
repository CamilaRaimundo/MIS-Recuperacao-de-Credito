-- Roll rate: quanto da carteira piorou de faixa.
--
-- E o indicador que antecipa problema. Ele mostra a carteira envelhecendo
-- antes de o prejuizo aparecer no resultado.
--
-- A base deste projeto fotografa a carteira num momento, entao o roll rate
-- aqui e calculado entre a faixa do contrato e a faixa registrada no
-- acionamento mais antigo dele. Numa operacao real haveria uma foto mensal
-- da carteira, e isso esta dito em LIMITACOES.

WITH faixa_de_origem AS (
    SELECT DISTINCT ON (id_contrato)
        id_contrato,
        faixa_de_atraso AS faixa_inicial
    FROM fato_acionamento
    ORDER BY id_contrato, data_hora ASC
),
ordem AS (
    SELECT * FROM (VALUES
        ('1-30', 1), ('31-60', 2), ('61-90', 3), ('90+', 4)
    ) AS t(faixa, posicao)
)
SELECT
    fo.faixa_inicial                                             AS faixa_origem,
    COUNT(*)                                                     AS contratos,
    COUNT(*) FILTER (WHERE od.posicao > oo.posicao)              AS migraram,
    ROUND(
        COUNT(*) FILTER (WHERE od.posicao > oo.posicao)::NUMERIC
        / NULLIF(COUNT(*), 0), 4
    )                                                            AS roll_rate,
    ROUND(SUM(c.saldo), 2)                                       AS saldo_na_origem,
    ROUND(SUM(c.saldo) FILTER (WHERE od.posicao > oo.posicao), 2) AS saldo_que_piorou
FROM faixa_de_origem fo
JOIN dim_contrato c ON c.id_contrato = fo.id_contrato
JOIN ordem oo       ON oo.faixa = fo.faixa_inicial
JOIN ordem od       ON od.faixa = c.faixa_de_atraso
GROUP BY fo.faixa_inicial, oo.posicao
ORDER BY oo.posicao;
