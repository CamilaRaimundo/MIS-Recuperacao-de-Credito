-- Comparacao entre canais, com custo estimado por acordo.
--
-- Esta e a analise que mais gera decisao de investimento numa operacao de
-- cobranca, e tambem a que mais engana.
--
-- O canal com maior conversao costuma ser o que recebe a carteira mais
-- facil: quem responde WhatsApp ja estava disposto a negociar. Comparar
-- conversao por canal sem olhar o perfil da carteira e vies de selecao, e o
-- memo executivo registra isso.
--
-- O custo por acionamento esta na consulta como valor literal porque ele e
-- premissa de modelagem, nao dado extraido. Numa operacao real ele viria do
-- contrato com a operadora e do custo de folha.

WITH custo AS (
    SELECT * FROM (VALUES
        ('voz',      1.85),
        ('WhatsApp', 0.12),
        ('SMS',      0.08),
        ('e-mail',   0.01),
        ('digital',  0.03)
    ) AS t(canal, custo_unitario)
),
acionamentos AS (
    SELECT
        canal,
        COUNT(*)                                                  AS acionamentos,
        COUNT(*) FILTER (WHERE resultado <> 'sem contato')        AS contatos,
        COUNT(*) FILTER (WHERE resultado IN ('CPC', 'promessa'))  AS cpc,
        COUNT(*) FILTER (WHERE resultado = 'promessa')            AS promessas
    FROM fato_acionamento
    GROUP BY canal
),
acordos AS (
    SELECT
        canal,
        COUNT(DISTINCT id_acordo) AS acordos,
        SUM(valor_acordado)       AS valor_acordado
    FROM fato_acordo
    GROUP BY canal
)
SELECT
    a.canal,
    a.acionamentos,
    a.contatos,
    a.cpc,
    COALESCE(ac.acordos, 0)                                        AS acordos,
    ROUND(a.contatos::NUMERIC / NULLIF(a.acionamentos, 0), 4)      AS taxa_de_contato,
    ROUND(a.cpc::NUMERIC / NULLIF(a.acionamentos, 0), 4)           AS cpc_sobre_acionamentos,
    ROUND(COALESCE(ac.acordos, 0)::NUMERIC / NULLIF(a.cpc, 0), 4)  AS conversao,
    ROUND(a.acionamentos * c.custo_unitario, 2)                    AS custo_total,
    ROUND(
        (a.acionamentos * c.custo_unitario) / NULLIF(COALESCE(ac.acordos, 0), 0), 2
    )                                                              AS custo_por_acordo,
    ROUND(COALESCE(ac.valor_acordado, 0), 2)                       AS valor_acordado,
    -- Retorno sobre o custo do canal. E o numero que decide onde investir.
    ROUND(
        COALESCE(ac.valor_acordado, 0) / NULLIF(a.acionamentos * c.custo_unitario, 0), 2
    )                                                              AS retorno_por_real
FROM acionamentos a
JOIN custo c         ON c.canal = a.canal
LEFT JOIN acordos ac ON ac.canal = a.canal
ORDER BY a.acionamentos DESC;
