-- Recuperacao por safra de acordo.
--
-- Safra e o mes em que o acordo foi FECHADO. O pagamento pode cair em
-- qualquer mes seguinte, e e isso que a analise quer ver.
--
-- Atencao na leitura: a safra mais nova sempre recupera menos, porque teve
-- menos tempo. Para comparar safras, use a consulta 03, que fixa a janela.

WITH pago_por_acordo AS (
    SELECT id_acordo, SUM(valor_pago) AS valor_pago
    FROM fato_pagamento
    GROUP BY id_acordo
)
SELECT
    a.competencia                                              AS safra,
    COUNT(DISTINCT a.id_acordo)                                AS acordos,
    ROUND(SUM(a.valor_original), 2)                            AS valor_original,
    ROUND(SUM(a.desconto), 2)                                  AS desconto_concedido,
    ROUND(SUM(a.valor_acordado), 2)                            AS valor_acordado,
    ROUND(SUM(COALESCE(p.valor_pago, 0)), 2)                   AS valor_pago,
    ROUND(SUM(COALESCE(p.valor_pago, 0)) / NULLIF(SUM(a.valor_acordado), 0), 4)
                                                               AS recuperacao,
    COUNT(*) FILTER (WHERE a.status = 'quebrado')              AS quebrados,
    ROUND(
        COUNT(*) FILTER (WHERE a.status = 'quebrado')::NUMERIC
        / NULLIF(COUNT(*), 0), 4
    )                                                          AS taxa_de_quebra
FROM fato_acordo a
LEFT JOIN pago_por_acordo p ON p.id_acordo = a.id_acordo
GROUP BY a.competencia
ORDER BY a.competencia;
