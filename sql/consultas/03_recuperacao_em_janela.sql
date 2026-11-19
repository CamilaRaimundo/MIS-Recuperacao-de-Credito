-- Recuperacao nos primeiros 90 dias de cada safra.
--
-- Esta consulta existe para corrigir o erro de leitura que a consulta 02
-- provoca.
--
-- Olhando a recuperacao acumulada, a safra de janeiro recupera 46% e a de
-- dezembro recupera 0%, e a conclusao obvia e que a operacao piorou. Esta
-- errada: a safra de dezembro foi fechada ha poucos dias e quase nenhuma
-- parcela venceu. Ela nao recuperou menos, teve menos tempo.
--
-- Fixando a janela, as safras ficam comparaveis. Safra que ainda nao
-- completou 90 dias e marcada como imatura e fica fora da comparacao, em vez
-- de entrar com um numero que parece ruim.

WITH corte AS (
    SELECT MAX(data_pagamento) AS data_de_corte FROM fato_pagamento
),
pago_na_janela AS (
    SELECT
        p.id_acordo,
        SUM(p.valor_pago) AS valor_pago
    FROM fato_pagamento p
    JOIN fato_acordo a ON a.id_acordo = p.id_acordo
    WHERE p.data_pagamento <= a.data_acordo + INTERVAL '90 days'
    GROUP BY p.id_acordo
)
SELECT
    a.competencia                                               AS safra,
    COUNT(DISTINCT a.id_acordo)                                 AS acordos,
    ROUND(SUM(a.valor_acordado), 2)                             AS valor_acordado,
    ROUND(SUM(COALESCE(j.valor_pago, 0)), 2)                    AS valor_pago_na_janela,
    ROUND(
        SUM(COALESCE(j.valor_pago, 0)) / NULLIF(SUM(a.valor_acordado), 0), 4
    )                                                           AS recuperacao_na_janela,
    MIN(c.data_de_corte::DATE - a.data_acordo::DATE)            AS dias_de_vida,
    MIN(c.data_de_corte::DATE - a.data_acordo::DATE) >= 90      AS madura
FROM fato_acordo a
CROSS JOIN corte c
LEFT JOIN pago_na_janela j ON j.id_acordo = a.id_acordo
GROUP BY a.competencia
ORDER BY a.competencia;
