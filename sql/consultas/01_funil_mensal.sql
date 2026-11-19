-- Funil de cobranca por competencia.
--
-- A consulta que alimenta a pagina de funil do painel. O encadeamento das
-- etapas aparece no CASE: cada uma conta um subconjunto da anterior.
--
-- Repare no DISTINCT em acordo e pagamento. Sem ele, um acordo com tres
-- pagamentos apareceria tres vezes e a conversao passaria de 100%.

WITH acionamentos AS (
    SELECT
        competencia,
        COUNT(*)                                                       AS acionamentos,
        COUNT(*) FILTER (WHERE resultado <> 'sem contato')             AS contatos,
        COUNT(*) FILTER (WHERE resultado IN ('CPC', 'promessa'))       AS cpc,
        COUNT(*) FILTER (WHERE resultado = 'promessa')                 AS promessas
    FROM fato_acionamento
    GROUP BY competencia
),
acordos AS (
    SELECT competencia, COUNT(DISTINCT id_acordo) AS acordos
    FROM fato_acordo
    GROUP BY competencia
),
pagamentos AS (
    SELECT competencia, COUNT(DISTINCT id_acordo) AS acordos_com_pagamento
    FROM fato_pagamento
    GROUP BY competencia
)
SELECT
    a.competencia,
    a.acionamentos,
    a.contatos,
    a.cpc,
    a.promessas,
    COALESCE(ac.acordos, 0)                                   AS acordos,
    COALESCE(pg.acordos_com_pagamento, 0)                     AS acordos_com_pagamento,
    ROUND(a.contatos::NUMERIC / NULLIF(a.acionamentos, 0), 4) AS taxa_de_contato,
    ROUND(a.cpc::NUMERIC / NULLIF(a.acionamentos, 0), 4)      AS cpc_sobre_acionamentos,
    ROUND(a.cpc::NUMERIC / NULLIF(a.contatos, 0), 4)          AS cpc_sobre_contatos,
    ROUND(a.promessas::NUMERIC / NULLIF(a.cpc, 0), 4)         AS taxa_de_promessa,
    ROUND(COALESCE(ac.acordos, 0)::NUMERIC / NULLIF(a.cpc, 0), 4) AS conversao_em_acordo
FROM acionamentos a
LEFT JOIN acordos ac    ON ac.competencia = a.competencia
LEFT JOIN pagamentos pg ON pg.competencia = a.competencia
ORDER BY a.competencia;
