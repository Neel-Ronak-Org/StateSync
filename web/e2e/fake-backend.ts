/**
 * A stand-in for the backend, so the browser tests are quick and always the same. It answers with the real shapes
 * (src/api/types.ts) and keeps what was sent to it; the rules themselves are tested in backend/tests.
 *
 * A test says what it needs: reply() sets the next answer, refuse() makes the next matching request fail.
 */

import type { Page, Route } from '@playwright/test'

import type { Connection, LibraryDocument, LibraryFolder, Note, Trace, Turn, Workspace } from '../src/api/types'

export const PASSWORD = 'open-sesame'

type Json = Record<string, unknown>
type Answer = Partial<Omit<Turn, 'trace'>> & { trace?: Partial<Trace> }
interface Sent {
  /** "POST /ask" */
  request: string
  body: Json
  headers: Record<string, string>
}

const AT = '2026-12-01T10:00:00Z'

const EMPTY_TRACE: Trace = {
  verified: false, caveats: [], figures: null, explanation: null, database_part: '', documents_part: '',
  router: { probabilities: { sql: 0.9, docs: 0.05, both: 0.03, neither: 0.02 } },
  samples: [], failures: [], search: null, passages: [], steps: [{ name: 'route', ms: 300 }, { name: 'answer', ms: 840 }],
  model_calls: [
    { role: 'sql', model: 'large-model', tokens_in: 2100, tokens_out: 90, ms: 1240 },
    { role: 'answer', model: 'large-model', tokens_in: 700, tokens_out: 70, ms: 840 },
  ],
}

const COUNT: Answer = {
  route: 'sql',
  answer: 'There are 550 orders in total.',
  sql: 'SELECT count(*) AS total_orders FROM orders',
  columns: ['total_orders'],
  rows: [{ total_orders: 550 }],
  trace: { explanation: 'Counted the rows of orders.' },
}

const STATUS_ROWS = [{ order_status: 'delivered', n: 96478 }, { order_status: 'shipped', n: 1107 }, { order_status: 'canceled', n: 625 }]

/** An answer with a chart. */
export const BY_STATUS: Answer = {
  route: 'sql',
  answer: 'Delivered orders dominate: 96,478 of 98,210.',
  sql: 'SELECT order_status, count(*) AS n FROM orders GROUP BY 1 ORDER BY 2 DESC',
  columns: ['order_status', 'n'],
  rows: STATUS_ROWS,
  chart: {
    mark: 'bar',
    data: { values: STATUS_ROWS },
    encoding: { x: { field: 'order_status', type: 'nominal' }, y: { field: 'n', type: 'quantitative' } },
  },
}

/** An answer from a document. */
export const FROM_DOCUMENT: Answer = {
  route: 'docs',
  answer: 'Refunds are issued within 7 business days [1].',
  sql: null,
  columns: [],
  rows: [],
  citations: [{ kind: 'passage', ref: 'p-1', title: 'Refund policy', page: 3, number: 1 }],
  trace: {
    explanation: null,
    passages: [{
      passage_id: 'p-1', document_id: 'd-1', title: 'Refund policy', page: 3, content: 'We pay refunds within 7 business days.',
      score: 0.7, relevance: 0.9, rank_searched: 1, by_words: false,
    }],
  },
}

const note = (table_name: string, column_name: string, sample_values: string[] = []): Note => ({
  table_name, column_name, data_type: column_name ? 'text' : 'table', row_estimate: column_name ? null : 1000, sample_values,
  description: null, description_source: null, approved: false,
})

export class FakeBackend {
  signedIn = true
  readonly sent: Sent[] = []
  readonly conversations = new Map<string, Turn[]>()
  workspaces: Workspace[] = []
  connections: Connection[] = []
  folders: LibraryFolder[] = []
  documents: LibraryDocument[] = []
  notes: Note[] = []
  definitions: { definition_id: string; term: string; definition: string; source: 'ai' | 'owner'; approved: boolean }[] = []
  examples: { example_id: string; question: string; sql_text: string }[] = []
  chosenFolders: string[] = []
  /** What a login can read, as the next connection or test reports it. */
  schemas = ['public']
  private answers: Answer[] = []
  private refusals: { request: string; status: number; detail: string; headers: Record<string, string> }[] = []
  private drafting = false
  private ids = 0

  // ── What a test sets up ────────────────────────────────────────────────────

  reply(answer: Answer): void {
    this.answers.push(answer)
  }

  /** The next such request ("POST /ask") fails like this. */
  refuse(request: string, status: number, detail: string, headers: Record<string, string> = {}): void {
    this.refusals.push({ request, status, detail, headers })
  }

  bodies(request: string): Json[] {
    return this.sent.filter((s) => s.request === request).map((s) => s.body)
  }

  addConnection(name: string, changes: Partial<Connection> = {}): Connection {
    const connection: Connection = {
      connection_id: this.id('cn'), name, host: 'db.example.com', port: 5432, dbname: 'shop', username: 'reader',
      sslmode: 'prefer', schema_name: 'public', status: 'ok', check_detail: null, checked_at: AT, created_at: AT,
      workspace_ids: [], ...changes,
    }
    this.connections.push(connection)
    return connection
  }

  addWorkspace(name: string, changes: Partial<Workspace> = {}): Workspace {
    const connection = this.connections.find((c) => c.connection_id === changes.connection_id) ?? this.addConnection(`${name} database`)
    const workspace: Workspace = {
      workspace_id: this.id('ws'), name, connection_id: connection.connection_id, business_context: '', suggestions: [],
      setup_state: 'created', created_at: AT, updated_at: AT, counts: { tables: 2, approved: 0, definitions: 0, examples: 0 },
      ...changes,
    }
    connection.workspace_ids.push(workspace.workspace_id)
    this.workspaces.push(workspace)
    return workspace
  }

  addFolder(name: string): LibraryFolder {
    const folder: LibraryFolder = { folder_id: this.id('fo'), name, created_at: AT, document_count: 0, ready_count: 0, workspace_ids: [] }
    this.folders.push(folder)
    return folder
  }

  addDocument(folder: LibraryFolder, filename: string, changes: Partial<LibraryDocument> = {}): LibraryDocument {
    const document: LibraryDocument = {
      document_id: this.id('do'), folder_id: folder.folder_id, title: filename.replace(/\.\w+$/, ''), filename,
      content_type: filename.endsWith('.pdf') ? 'application/pdf' : 'text/plain', pages: filename.endsWith('.pdf') ? 12 : 1,
      bytes: 2048, status: 'ready', error: null, created_at: AT, ...changes,
    } as LibraryDocument
    this.documents.push(document)
    return document
  }

  addConversation(workspace: Workspace, answers: Answer[]): string {
    const sessionId = this.id('session')
    answers.forEach((answer) => this.turn(sessionId, workspace.workspace_id, answer.question ?? '', answer))
    return sessionId
  }

  // ── Answering requests ─────────────────────────────────────────────────────

  async install(page: Page): Promise<void> {
    await page.route('**/api/**', (route) => this.handle(route))
  }

  private async handle(route: Route): Promise<void> {
    const request = route.request()
    const path = decodeURIComponent(new URL(request.url()).pathname.replace(/^\/api/, ''))
    const name = `${request.method()} ${path}`
    const headers = request.headers()
    let body: Json = {}
    if (headers['content-type'] === 'application/json') body = JSON.parse(request.postData() ?? '{}') as Json
    this.sent.push({ request: name, body, headers })
    const send = (status: number, reply?: unknown, extra: Record<string, string> = {}) =>
      route.fulfill({ status, headers: extra, contentType: 'application/json', body: reply === undefined ? '' : JSON.stringify(reply) })

    const refusal = this.refusals.findIndex((r) => r.request === name)
    if (refusal >= 0) {
      const [{ status, detail, headers: extra }] = this.refusals.splice(refusal, 1)
      return send(status, { detail }, extra)
    }
    if (name === 'GET /health') return send(200, { status: 'ok' })
    if (name === 'POST /session') {
      if (body.password !== PASSWORD) return send(401, { detail: 'That password is not right.' })
      this.signedIn = true
      return send(204)
    }
    if (!this.signedIn || headers['x-statesync'] !== '1') return send(401, { detail: 'Please sign in.' })

    if (name === 'POST /ask') {
      const turn = this.turn(String(body.session_id), String(body.workspace_id), String(body.question), this.answers.shift() ?? COUNT)
      const news = [{ step: 'route' }, { step: 'answer' }, { text: turn.answer }, { turn }]
      return route.fulfill({ contentType: 'application/x-ndjson', body: news.map((n) => `${JSON.stringify(n)}\n`).join('') })
    }
    const reply = this.answerTo(request.method(), path, body, headers)
    if (reply === undefined) return send(404, { detail: 'Not found.' })
    return reply === null ? send(204) : send(200, reply)
  }

  private answerTo(method: string, path: string, body: Json, headers: Record<string, string>): unknown {
    const [, area, id, part, item, leaf] = path.split('/')
    const is = (wanted: string, place: string) => method === wanted && place === [area, id && ':id', part].filter(Boolean).join('/')

    if (is('DELETE', 'session')) {
      this.signedIn = false
      return null
    }
    if (area === 'conversations') return this.conversation(method, id, leaf === 'rows' ? Number(item) : null)
    if (area === 'workspaces') return this.workspace(method, id, part, item, body)
    if (area === 'connections') return this.connection(method, id, part, body)
    if (area === 'folders' || area === 'documents') return this.library(method, area, id, part, body, headers)
    return undefined
  }

  private turn(sessionId: string, workspaceId: string, question: string, answer: Answer): Turn {
    const turns = this.conversations.get(sessionId) ?? []
    const filled = { ...COUNT, ...answer }
    const turn = {
      question, standalone: question, chart: null, latency_ms: 1234, row_count: filled.rows?.length ?? 0,
      citations: filled.sql ? [{ kind: 'sql', ref: filled.sql }] : [],
      ...filled,
      session_id: sessionId, workspace_id: workspaceId, turn_index: turns.length + 1,
      trace: { ...EMPTY_TRACE, ...filled.trace },
    } as Turn
    this.conversations.set(sessionId, [...turns, turn])
    return turn
  }

  private conversation(method: string, id: string | undefined, rowsOf: number | null): unknown {
    if (!id) {
      const conversations = [...this.conversations].map(([session_id, turns]) => ({
        session_id, workspace_id: turns[0].workspace_id, turn_count: turns.length, started_at: AT, last_activity: AT,
        first_question: turns[0].question,
      }))
      return { conversations }
    }
    const turns = this.conversations.get(id)
    if (!turns) return undefined
    if (method === 'DELETE') {
      this.conversations.delete(id)
      return null
    }
    if (rowsOf !== null) return { rows: turns[rowsOf - 1].rows }
    return { turns: turns.map((t) => ({ ...t, rows: t.rows.slice(0, 100) })) }
  }

  private workspace(method: string, id: string | undefined, part: string | undefined, item: string | undefined, body: Json): unknown {
    if (!id) {
      if (method === 'POST') return { workspace: this.addWorkspace(String(body.name), { ...body }) }
      return { workspaces: this.workspaces }
    }
    const workspace = this.workspaces.find((w) => w.workspace_id === id)
    if (!workspace) return undefined
    const key = `${method} ${part ?? ''}`.trim()
    switch (key) {
      case 'GET':
        return { workspace }
      case 'PATCH':
        return { workspace: Object.assign(workspace, body) }
      case 'DELETE':
        this.workspaces = this.workspaces.filter((w) => w !== workspace)
        this.connections.forEach((c) => (c.workspace_ids = c.workspace_ids.filter((w) => w !== id)))
        return null
      case 'GET tables': {
        const column = (name: string, type = 'text', foreign_key = false) => ({ name, type, nullable: false, foreign_key })
        return {
          tables: [
            { name: 'orders', row_estimate: 1000, columns: [column('order_id'), column('customer_id', 'text', true), column('order_status')] },
            { name: 'customers', row_estimate: 900, columns: [column('customer_id'), column('customer_state')] },
          ],
          edges: [{ from_table: 'orders', from_column: 'customer_id', to_table: 'customers', to_column: 'customer_id' }],
        }
      }
      case 'GET notes':
        return { notes: this.notes }
      case 'PUT notes':
        for (const change of body.items as Json[]) {
          const changed = this.notes.find((n) => n.table_name === change.table_name && n.column_name === change.column_name)
          Object.assign(changed!, { description: change.description, description_source: 'owner', approved: false })
        }
        return { updated: (body.items as Json[]).length }
      case 'POST draft':
        this.drafting = true
        return { job: { state: 'running', done: 0, total: 1, error: null } }
      case 'GET draft':
        return { job: this.draft() }
      case 'POST approve':
        this.notes.forEach((n) => (n.approved = Boolean(n.description)))
        this.definitions.forEach((d) => (d.approved = true))
        workspace.setup_state = 'approved'
        return { workspace, approved_columns: this.notes.length, approved_definitions: this.definitions.length }
      case 'PUT definitions':
        for (const { term, definition } of body.items as { term: string; definition: string }[]) {
          this.definitions.push({ definition_id: this.id('df'), term, definition, source: 'owner', approved: false })
        }
        return { definitions: this.definitions }
      case 'GET definitions':
        return { definitions: this.definitions }
      case 'DELETE definitions':
        this.definitions = this.definitions.filter((d) => d.definition_id !== item)
        return null
      case 'GET examples':
        return { examples: this.examples }
      case 'POST examples':
        this.examples.push({ example_id: this.id('ex'), question: String(body.question), sql_text: String(body.sql) })
        return { example_id: 'ex' }
      case 'DELETE examples':
        this.examples = this.examples.filter((e) => e.question !== body.question)
        return { removed: 1 }
      case 'PUT folders':
        this.chosenFolders = body.folder_ids as string[]
        return { folder_ids: this.chosenFolders }
      case 'GET folders':
        return { folder_ids: this.chosenFolders }
      default:
        return undefined
    }
  }

  /** Each poll sees the job as it was, then it moves on: first running, then done with the drafts written. */
  private draft(): Json | null {
    if (!this.drafting) return this.notes.length ? { state: 'done', done: 1, total: 1, error: null } : null
    this.drafting = false
    this.notes = [note('orders', ''), note('orders', 'order_id', ['e481f51c']), note('orders', 'order_status', ['delivered', 'shipped'])]
    for (const n of this.notes) {
      Object.assign(n, { description: `Draft: ${n.column_name || n.table_name}.`, description_source: 'ai' })
    }
    this.definitions = [{ definition_id: this.id('df'), term: 'Revenue', definition: 'The sum of item prices.', source: 'ai', approved: false }]
    return { state: 'running', done: 0, total: 1, error: null }
  }

  private connection(method: string, id: string | undefined, part: string | undefined, body: Json): unknown {
    if (!id) {
      if (method === 'GET') return { connections: this.connections }
      const connection = this.addConnection(String(body.name), {
        host: String(body.host), dbname: String(body.dbname), username: String(body.username),
        schema_name: this.schemas.length === 1 ? this.schemas[0] : null,
      })
      return { connection, schemas: this.schemas, warnings: [] }
    }
    const connection = this.connections.find((c) => c.connection_id === id)
    if (!connection) return undefined
    if (part === 'test') return { connection, schemas: this.schemas, warnings: [] }
    if (part === 'schema') return { connection: Object.assign(connection, { schema_name: body.schema_name }) }
    this.connections = this.connections.filter((c) => c !== connection)
    return null
  }

  private library(method: string, area: string, id: string | undefined, part: string | undefined, body: Json, headers: Record<string, string>): unknown {
    const count = () => this.folders.forEach((f) => {
      const inside = this.documents.filter((d) => d.folder_id === f.folder_id)
      Object.assign(f, { document_count: inside.length, ready_count: inside.filter((d) => d.status === 'ready').length })
    })
    count()
    if (area === 'documents') {
      this.documents = this.documents.filter((d) => d.document_id !== id)
      return null
    }
    if (!id) return method === 'POST' ? { folder: this.addFolder(String(body.name)) } : { folders: this.folders }
    const folder = this.folders.find((f) => f.folder_id === id)
    if (!folder) return undefined
    if (part === 'documents') {
      if (method === 'GET') return { documents: this.documents.filter((d) => d.folder_id === id) }
      return { document: this.addDocument(folder, decodeURIComponent(headers['x-filename']), { status: 'processing' }) }
    }
    if (method === 'PATCH') return { folder: Object.assign(folder, { name: body.name }) }
    this.folders = this.folders.filter((f) => f !== folder)
    this.documents = this.documents.filter((d) => d.folder_id !== id)
    return null
  }

  private id(kind: string): string {
    this.ids += 1
    return `${kind}-${this.ids}`
  }
}
