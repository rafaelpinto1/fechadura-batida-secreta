-- Esquema do banco da fechadura (PROTOCOLO.md, Secao 8.5).
-- Pode ser executado de novo sem erro: tudo usa IF NOT EXISTS ou CREATE OR REPLACE.
-- O banco NAO guarda o padrao de ritmo nem dado biometrico.

-- Fuso do banco: as visoes agrupam por dia no fuso da casa (o mesmo do arquivo .env).
DO $$
BEGIN
  EXECUTE format('ALTER DATABASE %I SET timezone TO %L', current_database(), 'America/Sao_Paulo');
END
$$;

CREATE TABLE IF NOT EXISTS usuario (
  id         serial PRIMARY KEY,
  nome       text NOT NULL UNIQUE CHECK (nome ~ '^[a-z0-9_.-]{1,24}$'),
  papel      text NOT NULL CHECK (papel IN ('morador', 'familiar')),
  senha_hash text NOT NULL,
  criado_em  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS porta (
  id                text PRIMARY KEY CHECK (id ~ '^[a-z0-9_-]{1,24}$'),
  descricao         text NOT NULL DEFAULT '',
  ultimo_seq_evento bigint NOT NULL DEFAULT 0,
  criado_em         timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS evento_acesso (
  id                  bigserial PRIMARY KEY,
  porta_id            text NOT NULL REFERENCES porta (id),
  seq                 bigint NOT NULL CHECK (seq BETWEEN 1 AND 4294967295),
  origem              text NOT NULL CHECK (origem IN ('batida', 'painel', 'serial')),
  resultado           text NOT NULL CHECK (resultado IN ('aceito', 'rejeitado', 'bloqueado', 'cadastro')),
  n_batidas           smallint NOT NULL CHECK (n_batidas BETWEEN 0 AND 16),
  margem              double precision,
  na_fila             boolean NOT NULL,
  horario_dispositivo timestamptz NOT NULL,
  horario_envio       timestamptz NOT NULL,
  recebido_em         timestamptz NOT NULL DEFAULT now(),
  UNIQUE (porta_id, seq)
);
CREATE INDEX IF NOT EXISTS evento_acesso_porta_horario ON evento_acesso (porta_id, horario_dispositivo DESC);
CREATE INDEX IF NOT EXISTS evento_acesso_horario ON evento_acesso (horario_dispositivo DESC);

-- Uma linha por porta, atualizada no lugar.
CREATE TABLE IF NOT EXISTS estado_porta (
  porta_id     text PRIMARY KEY REFERENCES porta (id),
  estado       text NOT NULL CHECK (estado IN ('trancada', 'aberta', 'bloqueada', 'offline')),
  atualizado_em timestamptz NOT NULL DEFAULT now(),
  ultimo_sinal timestamptz
);

CREATE TABLE IF NOT EXISTS telemetria (
  id                  bigserial PRIMARY KEY,
  porta_id            text NOT NULL REFERENCES porta (id),
  horario_dispositivo timestamptz NOT NULL,
  recebido_em         timestamptz NOT NULL DEFAULT now(),
  uptime_s            bigint NOT NULL,
  pico                bigint NOT NULL,
  fundo               double precision NOT NULL,
  rssi                integer NOT NULL,
  heap                bigint NOT NULL,
  fila                bigint NOT NULL,
  perdidas            bigint NOT NULL
);
CREATE INDEX IF NOT EXISTS telemetria_porta_recebido ON telemetria (porta_id, recebido_em DESC);
CREATE INDEX IF NOT EXISTS telemetria_recebido ON telemetria (recebido_em);

CREATE TABLE IF NOT EXISTS comando (
  id          bigserial PRIMARY KEY,   -- e a sequencia "s" do comando assinado
  porta_id    text NOT NULL REFERENCES porta (id),
  usuario     text NOT NULL,
  tipo        text NOT NULL CHECK (tipo IN ('abrir', 'cadastrar')),
  situacao    text NOT NULL DEFAULT 'enviado' CHECK (situacao IN ('enviado', 'confirmado', 'rejeitado', 'expirado')),
  criado_em   timestamptz NOT NULL DEFAULT now(),
  resolvido_em timestamptz
);
CREATE INDEX IF NOT EXISTS comando_porta_situacao ON comando (porta_id, situacao);

-- Sem chave estrangeira: o id vem do topico e pode ser de uma porta que nao existe.
CREATE TABLE IF NOT EXISTS mensagem_rejeitada (
  id          bigserial PRIMARY KEY,
  porta_id    text NOT NULL,
  topico      text NOT NULL,
  motivo      text NOT NULL,
  tamanho     integer NOT NULL,
  recebido_em timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS mensagem_rejeitada_recebido ON mensagem_rejeitada (recebido_em DESC);

-- Visoes ---------------------------------------------------------------------------------------------------------

-- Tentativas (eventos que nao vieram de comando do painel) por hora e resultado.
CREATE OR REPLACE VIEW v_tentativas_por_hora AS
SELECT porta_id,
       date_trunc('hour', horario_dispositivo) AS hora,
       resultado,
       count(*)::integer AS quantidade
  FROM evento_acesso
 WHERE origem <> 'painel'
 GROUP BY porta_id, date_trunc('hour', horario_dispositivo), resultado;

-- Margem das tentativas aceitas por dia: uma queda gradual mostra mudanca no modo de bater.
CREATE OR REPLACE VIEW v_margem_diaria AS
SELECT porta_id,
       (horario_dispositivo AT TIME ZONE current_setting('TimeZone'))::date AS dia,
       avg(margem) AS margem_media,
       min(margem) AS margem_minima,
       count(*)::integer AS tentativas_aceitas
  FROM evento_acesso
 WHERE resultado = 'aceito' AND origem <> 'painel' AND margem IS NOT NULL
 GROUP BY porta_id, (horario_dispositivo AT TIME ZONE current_setting('TimeZone'))::date;

-- Portas sem nenhuma mensagem aceita ha mais de 5 minutos (ou nunca vistas).
CREATE OR REPLACE VIEW v_portas_sem_sinal AS
SELECT p.id AS porta_id,
       e.estado,
       e.ultimo_sinal,
       CASE WHEN e.ultimo_sinal IS NULL THEN NULL
            ELSE extract(epoch FROM (now() - e.ultimo_sinal))::bigint END AS segundos_sem_sinal
  FROM porta p
  LEFT JOIN estado_porta e ON e.porta_id = p.id
 WHERE e.ultimo_sinal IS NULL OR e.ultimo_sinal < now() - interval '5 minutes';

-- Limpeza: a telemetria com mais de 30 dias e apagada (o Node-RED chama esta rotina uma vez por dia).
CREATE OR REPLACE FUNCTION limpar_telemetria() RETURNS bigint
LANGUAGE plpgsql AS $$
DECLARE
  apagadas bigint;
BEGIN
  DELETE FROM telemetria WHERE recebido_em < now() - interval '30 days';
  GET DIAGNOSTICS apagadas = ROW_COUNT;
  RETURN apagadas;
END
$$;
