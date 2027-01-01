-- Aplicado a cada inicialização; todas as instruções são idempotentes.
CREATE TABLE IF NOT EXISTS languages (
  code text PRIMARY KEY,
  name text NOT NULL,
  native_name text NOT NULL,
  speech_locale text NOT NULL,
  enabled boolean NOT NULL DEFAULT true,
  position int NOT NULL DEFAULT 100
);
INSERT INTO languages (code, name, native_name, speech_locale, position) VALUES
  ('es', 'Espanhol', 'Español', 'es-ES', 1),
  ('en', 'Inglês', 'English', 'en-US', 2)
ON CONFLICT DO NOTHING;

CREATE TABLE IF NOT EXISTS settings (
  id int PRIMARY KEY DEFAULT 1 CHECK (id = 1),
  data jsonb NOT NULL DEFAULT '{}'
);
INSERT INTO settings (id) VALUES (1) ON CONFLICT DO NOTHING;

CREATE TABLE IF NOT EXISTS ai_batches (
  id bigserial PRIMARY KEY,
  language text NOT NULL REFERENCES languages(code),
  direction text NOT NULL CHECK (direction IN ('export', 'import')),
  source text NOT NULL,
  schema_version int NOT NULL DEFAULT 1,
  payload jsonb NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS concepts (
  id bigserial PRIMARY KEY,
  language text NOT NULL REFERENCES languages(code),
  key text NOT NULL,
  kind text NOT NULL DEFAULT 'vocabulary',
  term text NOT NULL,
  translation text,
  pronunciation text,
  explanation text,
  examples jsonb NOT NULL DEFAULT '[]',
  prior_attempts int NOT NULL DEFAULT 0,
  prior_correct int NOT NULL DEFAULT 0,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (language, key)
);

CREATE TABLE IF NOT EXISTS activities (
  id bigserial PRIMARY KEY,
  language text NOT NULL REFERENCES languages(code),
  source text NOT NULL,
  external_id text NOT NULL,
  type text NOT NULL,
  difficulty text NOT NULL,
  prompt text NOT NULL,
  payload jsonb NOT NULL,
  active boolean NOT NULL DEFAULT true,
  batch_id bigint REFERENCES ai_batches(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (language, source, external_id)
);
CREATE INDEX IF NOT EXISTS activities_lang_type ON activities (language, type);

CREATE TABLE IF NOT EXISTS activity_concepts (
  activity_id bigint NOT NULL REFERENCES activities(id) ON DELETE CASCADE,
  concept_id bigint NOT NULL REFERENCES concepts(id) ON DELETE CASCADE,
  PRIMARY KEY (activity_id, concept_id)
);
CREATE INDEX IF NOT EXISTS activity_concepts_concept ON activity_concepts (concept_id);

CREATE TABLE IF NOT EXISTS sessions (
  id bigserial PRIMARY KEY,
  language text NOT NULL REFERENCES languages(code),
  activity_ids bigint[] NOT NULL,
  started_at timestamptz NOT NULL DEFAULT now(),
  finished_at timestamptz
);

-- Histórico imutável: a aplicação só insere aqui.
CREATE TABLE IF NOT EXISTS attempts (
  id bigserial PRIMARY KEY,
  activity_id bigint NOT NULL REFERENCES activities(id),
  session_id bigint REFERENCES sessions(id),
  language text NOT NULL REFERENCES languages(code),
  type text NOT NULL,
  response jsonb NOT NULL,
  evaluation text NOT NULL CHECK (evaluation IN ('deterministic', 'self', 'pending_ai')),
  correct boolean,
  rating int CHECK (rating BETWEEN 1 AND 4),
  duration_ms int NOT NULL DEFAULT 0,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS attempts_lang_date ON attempts (language, created_at);
CREATE INDEX IF NOT EXISTS attempts_activity ON attempts (activity_id);

CREATE TABLE IF NOT EXISTS review_states (
  concept_id bigint NOT NULL REFERENCES concepts(id) ON DELETE CASCADE,
  level text NOT NULL CHECK (level IN ('recognition', 'recall', 'application')),
  stage int NOT NULL DEFAULT 0,
  streak int NOT NULL DEFAULT 0,
  due_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (concept_id, level)
);

CREATE TABLE IF NOT EXISTS media (
  id bigserial PRIMARY KEY,
  filename text NOT NULL UNIQUE,
  mime text NOT NULL,
  size int NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS submissions (
  id bigserial PRIMARY KEY,
  attempt_id bigint NOT NULL UNIQUE REFERENCES attempts(id),
  language text NOT NULL REFERENCES languages(code),
  text text NOT NULL DEFAULT '',
  media_id bigint REFERENCES media(id),
  status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'evaluated', 'no_text')),
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS conversation_reports (
  id bigserial PRIMARY KEY,
  language text NOT NULL REFERENCES languages(code),
  topic text NOT NULL,
  level text NOT NULL DEFAULT '',
  prompt text NOT NULL DEFAULT '',
  report text NOT NULL,
  status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'evaluated')),
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS evaluations (
  id bigserial PRIMARY KEY,
  submission_id bigint REFERENCES submissions(id),
  report_id bigint REFERENCES conversation_reports(id),
  batch_id bigint REFERENCES ai_batches(id),
  corrected_text text,
  feedback text NOT NULL DEFAULT '',
  score int CHECK (score BETWEEN 0 AND 100),
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK (num_nonnulls(submission_id, report_id) = 1)
);

CREATE TABLE IF NOT EXISTS errors (
  id bigserial PRIMARY KEY,
  language text NOT NULL REFERENCES languages(code),
  concept_id bigint REFERENCES concepts(id),
  attempt_id bigint REFERENCES attempts(id),
  evaluation_id bigint REFERENCES evaluations(id),
  origin text NOT NULL CHECK (origin IN ('deterministic', 'self', 'ai')),
  -- Correções da IA nascem 'proposed' e só alimentam o estudo depois de aceitas.
  status text NOT NULL CHECK (status IN ('proposed', 'accepted', 'rejected')),
  original text NOT NULL,
  correction text NOT NULL,
  explanation text NOT NULL DEFAULT '',
  category text NOT NULL,
  detail jsonb NOT NULL DEFAULT '{}',
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS errors_lang_status ON errors (language, status, created_at);

CREATE TABLE IF NOT EXISTS shadowing_logs (
  id bigserial PRIMARY KEY,
  language text NOT NULL REFERENCES languages(code),
  title text NOT NULL,
  minutes int NOT NULL CHECK (minutes > 0),
  difficulties text NOT NULL DEFAULT '',
  practiced_on date NOT NULL DEFAULT CURRENT_DATE,
  created_at timestamptz NOT NULL DEFAULT now()
);
