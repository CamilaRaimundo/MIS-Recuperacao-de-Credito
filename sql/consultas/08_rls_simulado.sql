-- Simula o filtro do RLS dinamico fora do Power BI.
--
-- Por que isso existe: o RLS roda dentro do Power BI Service e nao da para
-- testar automaticamente daqui. Mas a LOGICA dele e uma condicao SQL, e essa
-- da para testar.
--
-- A consulta abaixo reproduz exatamente o que o filtro do papel faz. O teste
-- de integracao roda ela com tres e-mails diferentes e confere que cada um
-- enxerga o que deveria, e so o que deveria.
--
-- O parametro :email e substituido pelo teste. No Power BI ele vira
-- USERPRINCIPALNAME(), que devolve o e-mail de quem abriu o relatorio.
--
-- ## A regra, em palavras
--
-- * diretoria ve tudo;
-- * gerente ve as equipes do site dele;
-- * supervisor ve so a propria equipe;
-- * quem nao esta na tabela nao ve nada.
--
-- O ultimo caso e o mais importante e o mais esquecido. Um filtro que
-- devolve tudo quando o e-mail nao esta cadastrado e pior que nao ter RLS,
-- porque da a impressao de que ha protecao.

SELECT
    o.id_operador,
    o.nome_operador,
    o.equipe,
    o.supervisor,
    o.site,
    COUNT(a.id_acionamento)                                       AS acionamentos,
    COUNT(*) FILTER (WHERE a.resultado IN ('CPC', 'promessa'))    AS cpc
FROM dim_operador o
LEFT JOIN fato_acionamento a ON a.id_operador = o.id_operador
WHERE EXISTS (
    SELECT 1
    FROM dim_permissao p
    WHERE p.email = :email
      AND (
          -- Diretoria ve tudo.
          p.nivel_de_acesso = 'diretoria'
          -- Gerente ve o site inteiro.
          OR (p.nivel_de_acesso = 'gerente' AND p.site = o.site)
          -- Supervisor ve a propria equipe.
          OR (p.nivel_de_acesso = 'supervisor' AND p.equipe = o.equipe)
      )
)
GROUP BY o.id_operador, o.nome_operador, o.equipe, o.supervisor, o.site
ORDER BY o.equipe, o.nome_operador;
