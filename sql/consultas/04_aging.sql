-- Distribuicao da carteira por faixa de atraso.
--
-- Mostra onde o dinheiro esta parado. Carteira concentrada em 90+ recupera
-- menos e precisa de outra estrategia de abordagem.
--
-- A ordenacao segue a faixa e nao o saldo: a leitura depende da sequencia
-- 1-30, 31-60, 61-90, 90+, nao de qual faixa tem mais dinheiro.

SELECT
    faixa_de_atraso,
    COUNT(*)                                                      AS contratos,
    ROUND(SUM(saldo), 2)                                          AS saldo,
    ROUND(AVG(saldo), 2)                                          AS saldo_medio,
    ROUND(SUM(saldo) / SUM(SUM(saldo)) OVER (), 4)                AS participacao,
    ROUND(AVG(dias_de_atraso), 1)                                 AS dias_medios
FROM dim_contrato
GROUP BY faixa_de_atraso
ORDER BY
    CASE faixa_de_atraso
        WHEN '1-30'  THEN 1
        WHEN '31-60' THEN 2
        WHEN '61-90' THEN 3
        WHEN '90+'   THEN 4
        ELSE 5
    END;
