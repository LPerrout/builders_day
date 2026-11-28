-- onda · Torre de Controle — esquema PostgreSQL
-- Aplicado no início do backend (idempotente). Tabelas de histórico são só de inserção:
-- nada é apagado, para a plataforma poder auditar e estudar a operação depois.

-- Caso: estado atual (1 linha por caso). O documento completo (dossiê, parecer, recibos) fica em `dados`;
-- as colunas são o que a plataforma consulta e filtra.
CREATE TABLE IF NOT EXISTS casos (
    id                    text PRIMARY KEY,
    chave                 text NOT NULL,
    tipo                  text NOT NULL,
    linha                 text NOT NULL,
    sentido               text,
    stop_id               text,
    stop_name             text,
    id_veiculo            text,
    titulo                text NOT NULL,
    prioridade            text NOT NULL,
    status                text NOT NULL,
    etapa_atual           text,
    detector              text NOT NULL,
    confianca_regra       double precision,
    planejado_min         double precision,
    normal_min            double precision,
    observado_min         double precision,
    confianca_ia          double precision,
    risco                 double precision,
    motivo_humano         text,
    hipotese              text,
    nivel_sugerido        text,
    texto_sugerido        text,
    modelo_investigador   text,
    veredito_critico      text,
    confianca_critico     double precision,
    modelo_critico        text,
    custo_ia_usd          numeric(12, 6) NOT NULL DEFAULT 0,
    tokens_ia             integer NOT NULL DEFAULT 0,
    detectado_em          timestamptz NOT NULL,
    atualizado_em         timestamptz NOT NULL,
    encerrado_em          timestamptz,
    dados                 jsonb NOT NULL
);
CREATE INDEX IF NOT EXISTS casos_status_idx      ON casos (status);
CREATE INDEX IF NOT EXISTS casos_detectado_idx   ON casos (detectado_em DESC);
CREATE INDEX IF NOT EXISTS casos_linha_idx       ON casos (linha, detectado_em DESC);
CREATE INDEX IF NOT EXISTS casos_tipo_idx        ON casos (tipo, detectado_em DESC);

-- Cada mudança de status ou prioridade de um caso (linha do tempo da fila).
CREATE TABLE IF NOT EXISTS casos_status_historico (
    id          bigserial PRIMARY KEY,
    caso_id     text NOT NULL REFERENCES casos (id) ON DELETE CASCADE,
    em          timestamptz NOT NULL,
    status      text NOT NULL,
    prioridade  text NOT NULL,
    etapa       text
);
CREATE INDEX IF NOT EXISTS casos_status_historico_caso_idx ON casos_status_historico (caso_id, em);
CREATE INDEX IF NOT EXISTS casos_status_historico_em_idx   ON casos_status_historico (em);

-- Rastro dos agentes: cada passo (ferramenta, resposta, votação, política, operador).
CREATE TABLE IF NOT EXISTS passos_agente (
    caso_id     text NOT NULL REFERENCES casos (id) ON DELETE CASCADE,
    seq         integer NOT NULL,
    em          timestamptz NOT NULL,
    agente      text NOT NULL,
    acao        text NOT NULL,
    resumo      text NOT NULL,
    ms          integer,
    tokens      integer,
    custo_usd   numeric(12, 6),
    PRIMARY KEY (caso_id, seq)
);
CREATE INDEX IF NOT EXISTS passos_agente_agente_idx ON passos_agente (agente, em);

-- Decisão do operador (no máximo uma por caso), com o que a IA recomendava na hora.
CREATE TABLE IF NOT EXISTS decisoes (
    caso_id            text PRIMARY KEY REFERENCES casos (id) ON DELETE CASCADE,
    operador           text NOT NULL,
    decisao            text NOT NULL,        -- aceitou | ajustou | rejeitou
    nivel              text,
    texto_final        text,
    motivo             text,
    decidido_em        timestamptz NOT NULL,
    recomendacao_ia    text,                 -- avisar | nao_avisar
    confianca_ia       double precision,
    veredito_critico   text,
    modelo_triagem     text,
    concordou          boolean NOT NULL,     -- aceitou ou ajustou = concordou com a IA
    tempo_ate_decisao_s integer              -- da detecção até a decisão
);
CREATE INDEX IF NOT EXISTS decisoes_em_idx       ON decisoes (decidido_em);
CREATE INDEX IF NOT EXISTS decisoes_operador_idx ON decisoes (operador, decidido_em);

-- Avisos publicados ao passageiro (pelo operador ou pela política automática de baixo risco).
CREATE TABLE IF NOT EXISTS avisos (
    id            bigserial PRIMARY KEY,
    caso_id       text NOT NULL REFERENCES casos (id) ON DELETE CASCADE,
    linha         text NOT NULL,
    stop_ids      text[] NOT NULL DEFAULT '{}',
    texto         text NOT NULL,
    nivel         text NOT NULL,
    publicado_em  timestamptz NOT NULL,
    aprovado_por  text NOT NULL,
    automatico    boolean NOT NULL,
    UNIQUE (caso_id, publicado_em)
);
CREATE INDEX IF NOT EXISTS avisos_linha_idx ON avisos (linha, publicado_em DESC);
ALTER TABLE avisos ADD COLUMN IF NOT EXISTS expirado_em timestamptz;
ALTER TABLE avisos ADD COLUMN IF NOT EXISTS motivo_expiracao text;

-- Manual operacional vivo (regras do Aprendiz).
CREATE TABLE IF NOT EXISTS regras_manual (
    id               text PRIMARY KEY,
    regra            text NOT NULL,
    origem_decisoes  text[] NOT NULL DEFAULT '{}',
    ativa            boolean NOT NULL,
    criada_em        timestamptz NOT NULL
);

-- GPS lido das fontes ao vivo, como chegou (base do modo histórico do dia de hoje).
-- `recebido_em`/`minuto_recebido` equivalem ao `minuto_utc` dos arquivos da organização: sem eles não dá
-- para aplicar a regra de "não ver o futuro" ao reproduzir o dia (app/nucleo/disponibilidade.py).
CREATE TABLE IF NOT EXISTS gps_gravado (
    id                bigserial PRIMARY KEY,
    fonte             text NOT NULL,              -- its | gtfs_rt (qual fonte da prioridade respondeu)
    id_veiculo        text NOT NULL,
    linha             text,
    shape_id          text,
    lat               double precision NOT NULL,
    lon               double precision NOT NULL,
    velocidade        double precision,
    datetime_veiculo  timestamptz NOT NULL,       -- horário que o veículo informou
    recebido_em       timestamptz NOT NULL,       -- quando o nosso servidor recebeu
    minuto_recebido   timestamptz NOT NULL        -- recebido_em truncado no minuto
);
CREATE INDEX IF NOT EXISTS gps_gravado_minuto_idx ON gps_gravado (minuto_recebido);
CREATE INDEX IF NOT EXISTS gps_gravado_linha_idx  ON gps_gravado (linha, minuto_recebido);

-- Benchmark ao vivo: previsão congelada (o que a plataforma disse) x chegada real observada depois.
CREATE TABLE IF NOT EXISTS previsoes_congeladas (
    id            text PRIMARY KEY,
    lote          text NOT NULL,
    congelado_em  timestamptz NOT NULL,
    linha         text NOT NULL,
    stop_id       text NOT NULL,
    stop_name     text,
    id_veiculo    text NOT NULL,
    destino       text,
    p10           timestamptz NOT NULL,
    p50           timestamptz NOT NULL,
    p90           timestamptz NOT NULL,
    horizonte_min double precision NOT NULL,
    chegada_real  timestamptz,
    erro_s        integer,                -- chegada_real − p50 (+ = chegou depois do previsto)
    status        text NOT NULL,          -- aguardando | chegou | sem_chegada
    resolvido_em  timestamptz
);
CREATE INDEX IF NOT EXISTS previsoes_congeladas_em_idx ON previsoes_congeladas (congelado_em);
CREATE INDEX IF NOT EXISTS previsoes_congeladas_linha_idx ON previsoes_congeladas (linha, congelado_em);

-- Série temporal da operação: uma foto por minuto.
CREATE TABLE IF NOT EXISTS metricas_snapshot (
    em                          timestamptz PRIMARY KEY,
    casos_abertos               integer NOT NULL,
    aguardando_operador         integer NOT NULL,
    casos_para_operador_1h      integer NOT NULL,
    decisoes_total              integer NOT NULL,
    concordancia_ia_operador    double precision,
    aceitas_sem_ajuste          double precision,
    regras_ativas               integer NOT NULL,
    casos_detectados            integer NOT NULL,
    casos_investigados          integer NOT NULL,
    publicados_sozinhos         integer NOT NULL,
    custo_ia_usd                numeric(12, 6) NOT NULL,
    onibus_ao_vivo              integer,
    passagens                   bigint,
    dados                       jsonb NOT NULL
);

-- ---------------------------------------------------------------- visões para a plataforma

CREATE OR REPLACE VIEW vw_casos_por_hora AS
SELECT date_trunc('hour', detectado_em) AS hora, tipo, prioridade, count(*) AS casos,
       count(*) FILTER (WHERE motivo_humano IS NOT NULL) AS para_operador
FROM casos GROUP BY 1, 2, 3;

CREATE OR REPLACE VIEW vw_concordancia_ia_operador AS
SELECT date_trunc('hour', decidido_em) AS hora, operador, count(*) AS decisoes,
       avg(concordou::int)::double precision AS concordancia,
       avg((decisao = 'aceitou')::int)::double precision AS aceitas_sem_ajuste,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY tempo_ate_decisao_s) AS mediana_tempo_ate_decisao_s
FROM decisoes GROUP BY 1, 2;

CREATE OR REPLACE VIEW vw_custo_por_agente AS
SELECT agente, date_trunc('hour', em) AS hora, count(*) AS passos, sum(tokens) AS tokens,
       sum(custo_usd) AS custo_usd, avg(ms)::integer AS ms_medio
FROM passos_agente GROUP BY 1, 2;

CREATE OR REPLACE VIEW vw_linhas_mais_afetadas AS
SELECT linha, count(*) AS casos, count(*) FILTER (WHERE status = 'publicado') AS avisos_publicados,
       max(detectado_em) AS ultimo_caso
FROM casos GROUP BY linha;
