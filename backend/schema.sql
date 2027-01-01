-- StateSync's own database: what people connected, uploaded, taught it and asked it.
-- The backend runs this file every time it starts, so it must stay safe to run again.
-- The company's data is never copied here: it stays in the company's own database (company_db.py).

CREATE EXTENSION IF NOT EXISTS vector;

-- A company database someone connected. The password is encrypted; the key is not in this database.
CREATE TABLE IF NOT EXISTS connections (
  connection_id  text PRIMARY KEY,
  name           text NOT NULL UNIQUE,
  host           text NOT NULL,
  port           integer NOT NULL,
  dbname         text NOT NULL,
  username       text NOT NULL,
  password_enc   text NOT NULL,
  sslmode        text NOT NULL,
  schema_name    text,                          -- NULL until one is chosen
  status         text NOT NULL DEFAULT 'ok' CHECK (status IN ('ok', 'failed')),
  check_detail   text,
  checked_at     timestamptz NOT NULL DEFAULT now(),
  created_at     timestamptz NOT NULL DEFAULT now()
);

-- A place to ask questions: one database, the document folders it searches, and what the owner taught it.
CREATE TABLE IF NOT EXISTS workspaces (
  workspace_id      text PRIMARY KEY,
  name              text NOT NULL,
  connection_id     text NOT NULL REFERENCES connections,
  business_context  text NOT NULL DEFAULT '',
  suggestions       jsonb NOT NULL DEFAULT '[]',   -- questions offered on an empty chat; the demo sets them
  setup_state       text NOT NULL DEFAULT 'created'
                    CHECK (setup_state IN ('created', 'scanned', 'drafted', 'approved')),
  created_at        timestamptz NOT NULL DEFAULT now(),
  updated_at        timestamptz NOT NULL DEFAULT now()
);

-- What each table and column means. column_name '' is the table itself. Only approved notes reach a prompt.
CREATE TABLE IF NOT EXISTS notes (
  workspace_id        text NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  table_name          text NOT NULL,
  column_name         text NOT NULL DEFAULT '',
  data_type           text,
  row_estimate        bigint,
  sample_values       jsonb,
  description         text,
  description_source  text CHECK (description_source IN ('ai', 'owner')),
  approved            boolean NOT NULL DEFAULT false,
  PRIMARY KEY (workspace_id, table_name, column_name)
);

-- What a business term means here ("revenue", "on time").
CREATE TABLE IF NOT EXISTS definitions (
  definition_id  text PRIMARY KEY,
  workspace_id   text NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  term           text NOT NULL,
  definition     text NOT NULL,
  source         text NOT NULL CHECK (source IN ('ai', 'owner')),
  approved       boolean NOT NULL DEFAULT false
);
CREATE UNIQUE INDEX IF NOT EXISTS definitions_term ON definitions (workspace_id, lower(term));

-- A question whose SQL someone marked correct. Asked again, the same SQL runs and the answer says "Verified".
CREATE TABLE IF NOT EXISTS examples (
  example_id     text PRIMARY KEY,
  workspace_id   text NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  question       text NOT NULL,
  question_norm  text NOT NULL,
  sql_text       text NOT NULL,
  created_at     timestamptz NOT NULL DEFAULT now(),
  UNIQUE (workspace_id, question_norm)
);

CREATE TABLE IF NOT EXISTS folders (
  folder_id   text PRIMARY KEY,
  name        text NOT NULL UNIQUE,
  created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS workspace_folders (
  workspace_id  text NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  folder_id     text NOT NULL REFERENCES folders ON DELETE CASCADE,
  PRIMARY KEY (workspace_id, folder_id)
);

CREATE TABLE IF NOT EXISTS documents (
  document_id   text PRIMARY KEY,
  folder_id     text NOT NULL REFERENCES folders ON DELETE CASCADE,
  title         text NOT NULL,
  filename      text NOT NULL,
  content_type  text NOT NULL,
  pages         integer NOT NULL,
  bytes         integer NOT NULL,
  sha256        text NOT NULL,
  status        text NOT NULL DEFAULT 'processing' CHECK (status IN ('processing', 'ready', 'failed')),
  error         text,
  created_at    timestamptz NOT NULL DEFAULT now(),
  UNIQUE (folder_id, sha256)
);

-- A document cut into passages small enough to search and cite. Each one is from a single page.
-- No index on the embedding: every passage is compared, which is exact and takes milliseconds at this size.
CREATE TABLE IF NOT EXISTS passages (
  passage_id   text PRIMARY KEY,
  document_id  text NOT NULL REFERENCES documents ON DELETE CASCADE,
  ordinal      integer NOT NULL,
  page         integer,
  content      text NOT NULL,
  embedding    vector(384) NOT NULL,            -- of the title and the content (embeddings.py)
  UNIQUE (document_id, ordinal)
);

CREATE TABLE IF NOT EXISTS conversations (
  session_id    text PRIMARY KEY,
  workspace_id  text REFERENCES workspaces ON DELETE SET NULL,   -- its conversations stay readable without it
  created_at    timestamptz NOT NULL DEFAULT now(),
  updated_at    timestamptz NOT NULL DEFAULT now()
);

-- One question and exactly what the person saw in reply, so a reopened conversation looks the same.
CREATE TABLE IF NOT EXISTS turns (
  session_id    text NOT NULL REFERENCES conversations ON DELETE CASCADE,
  turn_index    integer NOT NULL,
  question      text NOT NULL,                  -- as typed
  standalone    text NOT NULL,                  -- with "it" and "that year" filled in
  route         text NOT NULL,
  answer        text NOT NULL,
  sql           text,                           -- the query whose result is shown
  chart         jsonb,
  columns       jsonb NOT NULL DEFAULT '[]',
  rows          jsonb NOT NULL DEFAULT '[]',
  citations     jsonb NOT NULL DEFAULT '[]',
  trace         jsonb NOT NULL,                 -- what each step did, for the Inspector
  latency_ms    integer NOT NULL,
  created_at    timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (session_id, turn_index)
);
