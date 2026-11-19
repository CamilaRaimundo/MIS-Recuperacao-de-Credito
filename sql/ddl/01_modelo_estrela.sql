-- Modelo estrela da camada gold.
--
-- Tres fatos e tres dimensoes, com as fatos apontando para as dimensoes e
-- nenhuma dimensao apontando para outra. Esse e o ponto do esquema estrela:
-- o caminho entre qualquer fato e qualquer dimensao tem um salto so.
--
-- O que NAO existe aqui, de proposito:
--
-- * Relacionamento muitos para muitos. Ele obriga o Power BI a criar uma
--   tabela intermediaria em memoria e a filtragem passa a depender da
--   direcao configurada, que e uma fonte constante de numero errado.
-- * Floco de neve. Poderia haver dim_produto e dim_credor separadas, com
--   dim_contrato apontando para elas. Nao ha: a normalizacao economizaria
--   alguns megabytes e custaria um salto a mais em toda consulta.
-- * Chave composta nas fatos. Toda fato tem chave simples, o que deixa o
--   relacionamento no Power BI direto.

DROP TABLE IF EXISTS fato_pagamento CASCADE;
DROP TABLE IF EXISTS fato_acordo CASCADE;
DROP TABLE IF EXISTS fato_acionamento CASCADE;
DROP TABLE IF EXISTS dim_contrato CASCADE;
DROP TABLE IF EXISTS dim_operador CASCADE;
DROP TABLE IF EXISTS dim_calendario CASCADE;
DROP TABLE IF EXISTS dim_permissao CASCADE;

-- Dimensao de tempo.
--
-- Precisa ser continua, sem buraco, e marcada como tabela de datas no Power
-- BI. Sem isso a inteligencia de tempo do DAX nao funciona: comparar com o
-- mesmo mes do ano anterior passa a devolver vazio quando falta um dia na
-- base, e ninguem entende por que.
CREATE TABLE dim_calendario (
    data             DATE PRIMARY KEY,
    ano              INTEGER NOT NULL,
    mes              INTEGER NOT NULL,
    dia              INTEGER NOT NULL,
    ano_mes          VARCHAR(7) NOT NULL,
    trimestre        INTEGER NOT NULL,
    semana_do_ano    INTEGER NOT NULL,
    dia_da_semana    INTEGER NOT NULL,
    nome_do_dia      VARCHAR(10) NOT NULL,
    nome_do_mes      VARCHAR(12) NOT NULL,
    fim_de_semana    BOOLEAN NOT NULL,
    feriado          BOOLEAN NOT NULL,
    nome_do_feriado  VARCHAR(40),
    dia_util         BOOLEAN NOT NULL,
    -- Numero do dia util dentro do mes. E assim que a area de cobranca fala:
    -- "a concentracao de pagamento acontece do quinto dia util em diante".
    dia_util_do_mes  INTEGER NOT NULL
);

-- Dimensao de operador.
--
-- O email_supervisor e a chave do RLS. Ele fica aqui, e nao numa tabela
-- separada, porque a relacao entre operador e supervisor e um atributo do
-- operador, e separar criaria um floco de neve sem ganho nenhum.
CREATE TABLE dim_operador (
    id_operador      VARCHAR(10) PRIMARY KEY,
    nome_operador    VARCHAR(120) NOT NULL,
    equipe           VARCHAR(60) NOT NULL,
    supervisor       VARCHAR(120) NOT NULL,
    email_supervisor VARCHAR(160) NOT NULL,
    site             VARCHAR(40) NOT NULL,
    data_admissao    DATE
);

-- Dimensao de contrato.
--
-- A faixa de atraso fica aqui como atributo, e nao numa dimensao propria,
-- porque ela muda com o tempo para o mesmo contrato. Numa modelagem
-- historica completa isso viraria uma dimensao de mudanca lenta do tipo 2,
-- com data de inicio e fim de cada versao. Aqui a carteira e fotografada num
-- momento, o que e o suficiente para o painel e esta dito em LIMITACOES.
CREATE TABLE dim_contrato (
    id_contrato       VARCHAR(12) PRIMARY KEY,
    -- Documento ficticio, com digito verificador propositalmente invalido.
    -- Ele existe para o painel poder mostrar mascaramento e deduplicacao,
    -- e nao pertence a ninguem.
    documento_devedor VARCHAR(14) NOT NULL,
    credor            VARCHAR(60) NOT NULL,
    cnpj_credor       VARCHAR(18),
    produto           VARCHAR(30) NOT NULL,
    faixa_de_atraso   VARCHAR(10) NOT NULL,
    dias_de_atraso    INTEGER NOT NULL CHECK (dias_de_atraso > 0),
    saldo             NUMERIC(14, 2) NOT NULL CHECK (saldo > 0)
);

-- Fato de acionamento. A maior tabela, e a que recebe atualizacao
-- incremental no Power BI.
CREATE TABLE fato_acionamento (
    id_acionamento   VARCHAR(12) PRIMARY KEY,
    data_hora        TIMESTAMP NOT NULL,
    data             DATE NOT NULL REFERENCES dim_calendario(data),
    competencia      VARCHAR(7) NOT NULL,
    id_contrato      VARCHAR(12) NOT NULL REFERENCES dim_contrato(id_contrato),
    canal            VARCHAR(12) NOT NULL,
    -- Nulo e nao string vazia: canal automatico nao tem operador, e nulo e
    -- a forma certa de dizer "nao se aplica". String vazia obrigaria toda
    -- consulta a lembrar de filtrar por ela.
    id_operador      VARCHAR(10) REFERENCES dim_operador(id_operador),
    resultado        VARCHAR(24) NOT NULL,
    duracao_segundos INTEGER NOT NULL CHECK (duracao_segundos >= 0),
    faixa_de_atraso  VARCHAR(10) NOT NULL
);

CREATE TABLE fato_acordo (
    id_acordo       VARCHAR(12) PRIMARY KEY,
    id_contrato     VARCHAR(12) NOT NULL REFERENCES dim_contrato(id_contrato),
    id_acionamento  VARCHAR(12) NOT NULL REFERENCES fato_acionamento(id_acionamento),
    id_operador     VARCHAR(10) REFERENCES dim_operador(id_operador),
    canal           VARCHAR(12) NOT NULL,
    data_acordo     DATE NOT NULL REFERENCES dim_calendario(data),
    competencia     VARCHAR(7) NOT NULL,
    faixa_de_atraso VARCHAR(10) NOT NULL,
    valor_original  NUMERIC(14, 2) NOT NULL CHECK (valor_original > 0),
    desconto        NUMERIC(14, 2) NOT NULL CHECK (desconto >= 0),
    valor_acordado  NUMERIC(14, 2) NOT NULL CHECK (valor_acordado > 0),
    parcelas        INTEGER NOT NULL CHECK (parcelas BETWEEN 1 AND 60),
    status          VARCHAR(12) NOT NULL CHECK (status IN ('pago', 'em dia', 'quebrado')),
    -- Acordo da desconto, nao acrescimo. Esta restricao e a mesma regra que
    -- o esquema da silver aplica, declarada tambem aqui: o banco e a ultima
    -- linha de defesa, e carga por outro caminho nao passa pelo pipeline.
    CONSTRAINT acordado_nao_passa_do_original CHECK (valor_acordado <= valor_original)
);

CREATE TABLE fato_pagamento (
    id_pagamento      VARCHAR(12) PRIMARY KEY,
    id_acordo         VARCHAR(12) NOT NULL REFERENCES fato_acordo(id_acordo),
    id_contrato       VARCHAR(12) NOT NULL REFERENCES dim_contrato(id_contrato),
    numero_da_parcela INTEGER NOT NULL CHECK (numero_da_parcela BETWEEN 1 AND 60),
    data_pagamento    DATE NOT NULL REFERENCES dim_calendario(data),
    competencia       VARCHAR(7) NOT NULL,
    valor_pago        NUMERIC(14, 2) NOT NULL CHECK (valor_pago > 0)
);

-- Tabela de permissoes do RLS dinamico.
--
-- Esta e a diferenca entre RLS fixo e RLS dinamico, e vale explicar porque
-- e pergunta de entrevista.
--
-- No RLS fixo, cria-se um papel por equipe no Power BI e atribui-se pessoa a
-- papel na mao. Com nove equipes sao nove papeis, e toda mudanca de
-- supervisor vira ticket para quem administra o workspace.
--
-- No dinamico ha um papel so, com um filtro que compara USERPRINCIPALNAME()
-- com esta tabela. Mudanca de supervisor vira UPDATE numa linha, e o acesso
-- muda na proxima atualizacao do conjunto de dados.
--
-- O nivel de acesso permite o caso real de gerente e diretor: o filtro do
-- papel verifica o nivel antes de restringir por equipe.
CREATE TABLE dim_permissao (
    email           VARCHAR(160) NOT NULL,
    nivel_de_acesso VARCHAR(20) NOT NULL
        CHECK (nivel_de_acesso IN ('supervisor', 'gerente', 'diretoria')),
    -- Nulo significa "todas". Gerente de site ve as equipes do site dele;
    -- diretoria ve tudo.
    equipe          VARCHAR(60),
    site            VARCHAR(40),
    PRIMARY KEY (email, nivel_de_acesso)
);
