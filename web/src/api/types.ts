/** What the backend sends (backend/statesync/api/). If a field changes there, change it here. */

export type Row = Record<string, unknown>

/** A Vega-Lite v5 chart; checked again before it is drawn (charts/check.ts). */
export type ChartSpec = Record<string, unknown>

// ── An answer ────────────────────────────────────────────────────────────────

/** Where the answer came from. */
export type Route = 'sql' | 'docs' | 'hybrid' | 'neither'

/** The query that ran (ref is its SQL), or a page of a document (ref is the id of its first passage that was read).
 * `number` is the [1] in the answer's text; an answer from the database alone has none. */
export type Citation = { ref: string; number?: number } & (
  | { kind: 'sql' }
  | { kind: 'passage'; title: string; page: number | null }
)

/** One question and its answer: what POST /ask returns, and what a reopened conversation shows. */
export interface Turn {
  session_id: string
  workspace_id: string | null
  turn_index: number
  question: string
  /** The question with "it" and "that year" filled in from the conversation. */
  standalone: string
  route: Route
  answer: string
  /** The query whose result is shown, if one ran. */
  sql: string | null
  columns: string[]
  /** The result; only its first rows in a reopened conversation. */
  rows: Row[]
  row_count: number
  chart: ChartSpec | null
  citations: Citation[]
  latency_ms: number
  trace: Trace
}

/** What happens to a question while it is being answered: a step begins, or a piece of the answer is written. */
export type News = { step: string } | { text: string }

/** How the answer came about, for the Inspector (pipeline/state.py). */
export interface Trace {
  /** The SQL is one the owner approved for this question. */
  verified: boolean
  /** Warnings shown under the answer. */
  caveats: string[]
  figures: TracedFigures | null
  /** What the query did, in words. */
  explanation: string | null
  router: RouterTrace
  database_part: string
  documents_part: string
  /** Rows the model was shown after its first query failed. */
  samples: { table: string; rows: Row[] }[]
  failures: { sql: string; category: string; message: string }[]
  search: SearchTrace | null
  /** Every passage found, in the order the answer writer was given them. */
  passages: Passage[]
  model_calls: ModelCall[]
  steps: { name: string; ms: number }[]
}

export interface Figure {
  text: string
  matched: boolean
  source: {
    kind: 'cell' | 'text' | 'aggregate' | 'question' | 'page' | 'derived'
    row?: number
    column?: string
    aggregate?: string
    /** The cited page's number. */
    number?: number
  } | null
}

export interface TracedFigures {
  figures: Figure[]
  matched: number
  unmatched: string[]
}

/** What the router was shown and how sure it was; empty when it never ran. */
export interface RouterTrace {
  card?: string
  documents?: { title: string; score: number }[]
  probabilities?: Record<string, number>
  /** Why Jev could not be asked; both sources were then searched. */
  unavailable?: string
}

export interface FoundPassage {
  passage_id: string
  document_id: string
  title: string
  page: number | null
  score: number
}

export interface Passage extends FoundPassage {
  content: string
  /** Jev's probability that it holds the answer; null when it was not scored. */
  relevance: number | null
  /** Its place before Jev re-ordered the list, from 1. */
  rank_searched: number
  /** Found by the words it shares with the question, not by its meaning. */
  by_words: boolean
}

export interface SearchTrace {
  text: string
  /** How many passages the answer writer reads. */
  read: number
  first_round: FoundPassage[]
  scored: number
  ms: { search: number; order: number }
}

export interface ModelCall {
  role: string
  model: string
  ms: number
  tokens_in?: number
  tokens_out?: number
  /** Set instead of the token counts when the call failed. */
  error?: string
}

export interface ConversationSummary {
  session_id: string
  workspace_id: string | null
  turn_count: number
  started_at: string
  last_activity: string
  first_question: string
}

// ── Workspaces ───────────────────────────────────────────────────────────────

export type SetupState = 'created' | 'scanned' | 'drafted' | 'approved'

export interface Workspace {
  workspace_id: string
  name: string
  connection_id: string
  business_context: string
  /** Questions offered on an empty chat. */
  suggestions: string[]
  setup_state: SetupState
  created_at: string
  updated_at: string
  counts: { tables: number; approved: number; definitions: number; examples: number }
}

/** What a table (column_name '') or a column means. */
export interface Note {
  table_name: string
  column_name: string
  data_type: string
  row_estimate: number | null
  sample_values: string[]
  description: string | null
  description_source: 'ai' | 'owner' | null
  approved: boolean
}

export interface Definition {
  definition_id: string
  term: string
  definition: string
  source: 'ai' | 'owner'
  approved: boolean
}

/** An approved answer: a question whose SQL someone marked correct. */
export interface Example {
  example_id: string
  question: string
  sql_text: string
}

export interface DraftJob {
  state: 'running' | 'done' | 'failed'
  done: number
  total: number
  error: string | null
}

export interface SchemaColumn {
  name: string
  type: string
  nullable: boolean
  foreign_key: boolean
}

export interface SchemaTable {
  name: string
  row_estimate: number
  columns: SchemaColumn[]
}

export interface SchemaEdge {
  from_table: string
  from_column: string
  to_table: string
  to_column: string
}

/** GET /workspaces/{id}/tables */
export interface SchemaGraph {
  tables: SchemaTable[]
  edges: SchemaEdge[]
}

// ── Data sources ─────────────────────────────────────────────────────────────

export type LibraryDocumentStatus = 'processing' | 'ready' | 'failed'

export interface LibraryFolder {
  folder_id: string
  name: string
  created_at: string
  document_count: number
  ready_count: number
  workspace_ids: string[]
}

export interface LibraryDocument {
  document_id: string
  folder_id: string
  title: string
  filename: string
  content_type: string
  pages: number | null
  bytes: number
  status: LibraryDocumentStatus
  error: string | null
  chunk_count: number
  created_at: string
}

export type ConnectionStatus = 'ok' | 'failed'

export type SslMode = 'disable' | 'prefer' | 'require' | 'verify-ca' | 'verify-full'

/** A Postgres database the user connected (never carries the password). */
export interface Connection {
  connection_id: string
  name: string
  host: string
  port: number
  dbname: string
  username: string
  sslmode: SslMode | string
  /** null until one is chosen. */
  schema_name: string | null
  status: ConnectionStatus
  check_detail: string | null
  checked_at: string | null
  created_at: string
  workspace_ids: string[]
}

/** The body of POST /connections. The password is sent once and never returned. */
export interface NewConnection {
  name: string
  host: string
  port: number
  dbname: string
  username: string
  password: string
  sslmode: SslMode
}

/** What a create or a test returns: the connection and the schemas the login can read. */
export interface ConnectionCheck {
  connection: Connection
  schemas: string[]
  warnings: string[]
}
