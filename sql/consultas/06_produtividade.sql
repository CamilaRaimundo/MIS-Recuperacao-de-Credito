-- Produtividade por operador, com a contagem absoluta ao lado.
--
-- Este e o indicador mais sensivel de todo painel de cobranca, porque entra
-- em avaliacao de pessoas. Por isso ele vem com a contagem ao lado da taxa:
-- uma taxa sobre quatro acionamentos nao diz nada, e a coluna de
-- acionamentos deixa isso visivel para quem le.
--
-- As horas logadas vem da contagem de dias distintos em que o operador
-- acionou, multiplicada por uma jornada media. Numa operacao real elas
-- viriam do sistema de telefonia.

WITH dias_logados AS (
    SELECT
        id_operador,
        COUNT(DISTINCT data) AS dias
    FROM fato_acionamento
    WHERE id_operador IS NOT NULL
    GROUP BY id_operador
),
atividade AS (
    SELECT
        id_operador,
        COUNT(*)                                                  AS acionamentos,
        COUNT(*) FILTER (WHERE resultado IN ('CPC', 'promessa'))  AS cpc,
        COUNT(*) FILTER (WHERE resultado = 'promessa')            AS promessas,
        SUM(duracao_segundos) / 3600.0                            AS horas_em_chamada
    FROM fato_acionamento
    WHERE id_operador IS NOT NULL
    GROUP BY id_operador
),
resultado_financeiro AS (
    SELECT
        a.id_operador,
        COUNT(DISTINCT a.id_acordo)        AS acordos,
        SUM(COALESCE(p.valor_pago, 0))     AS valor_recuperado
    FROM fato_acordo a
    LEFT JOIN (
        SELECT id_acordo, SUM(valor_pago) AS valor_pago
        FROM fato_pagamento
        GROUP BY id_acordo
    ) p ON p.id_acordo = a.id_acordo
    WHERE a.id_operador IS NOT NULL
    GROUP BY a.id_operador
)
SELECT
    o.id_operador,
    o.nome_operador,
    o.equipe,
    o.supervisor,
    o.site,
    atv.acionamentos,
    atv.cpc,
    atv.promessas,
    COALESCE(rf.acordos, 0)                                        AS acordos,
    ROUND(COALESCE(rf.valor_recuperado, 0), 2)                     AS valor_recuperado,
    -- 5 horas logadas por dia e a media de uma operacao com pausa,
    -- treinamento e reuniao. Operador nao fica seis horas discando.
    ROUND((dl.dias * 5.0)::NUMERIC, 1)                             AS horas_logadas,
    ROUND(atv.cpc::NUMERIC / NULLIF(dl.dias * 5.0, 0), 2)           AS cpc_por_hora,
    ROUND(COALESCE(rf.acordos, 0)::NUMERIC / NULLIF(dl.dias * 5.0, 0), 3)
                                                                   AS acordos_por_hora,
    ROUND(COALESCE(rf.valor_recuperado, 0) / NULLIF(dl.dias * 5.0, 0), 2)
                                                                   AS valor_por_hora
FROM dim_operador o
JOIN atividade atv           ON atv.id_operador = o.id_operador
JOIN dias_logados dl         ON dl.id_operador = o.id_operador
LEFT JOIN resultado_financeiro rf ON rf.id_operador = o.id_operador
ORDER BY valor_recuperado DESC;
