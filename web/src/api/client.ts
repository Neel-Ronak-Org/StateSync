/**
 * The only way the app talks to the backend.
 *
 * - The session is an HttpOnly cookie, which the browser sends by itself and scripts cannot read. The server accepts
 *   it only together with the X-StateSync header, which another site cannot add.
 * - Every failure becomes an ApiError whose message can be shown: the server's own words, or a fixed sentence.
 * - A 401 is announced, so the app returns to the sign-in screen from wherever the request was made.
 */

import type {
  Connection,
  ConnectionCheck,
  ConversationSummary,
  Definition,
  DraftJob,
  Example,
  LibraryDocument,
  LibraryFolder,
  NewConnection,
  News,
  Note,
  Row,
  SchemaGraph,
  Turn,
  Workspace,
} from '@/api/types'
import { announceAuthExpired } from '@/lib/auth'

export class ApiError extends Error {
  readonly status: number
  readonly retryAfterSeconds: number | null

  constructor(status: number, message: string, retryAfterSeconds: number | null = null) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.retryAfterSeconds = retryAfterSeconds
  }
}

type Method = 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'

function detailText(body: unknown): string | null {
  if (!body || typeof body !== 'object') return null
  const detail = (body as { detail?: unknown }).detail
  if (typeof detail === 'string') return detail
  // FastAPI request-validation errors: [{loc, msg, type}, ...]
  if (Array.isArray(detail)) {
    const messages = detail
      .map((d) => (d && typeof d === 'object' ? (d as { msg?: unknown }).msg : null))
      .filter((m): m is string => typeof m === 'string')
    if (messages.length) return messages.join('; ')
  }
  return null
}

interface RequestOptions {
  method?: Method
  body?: unknown
  /** A raw file body (uploads): sent as is with its own Content-Type and X-Filename. */
  upload?: { file: Blob; contentType: string; filename: string }
}

/** A successful response, its body unread; anything else throws an ApiError. */
async function request(path: string, { method = 'GET', body, upload }: RequestOptions): Promise<Response> {
  const headers: Record<string, string> = { 'X-StateSync': '1' }
  if (upload) {
    headers['Content-Type'] = upload.contentType
    headers['X-Filename'] = encodeURIComponent(upload.filename)
  } else if (body !== undefined) {
    headers['Content-Type'] = 'application/json'
  }
  const response = await fetch(`/api${path}`, {
    method,
    headers,
    body: upload ? upload.file : body === undefined ? undefined : JSON.stringify(body),
  }).catch(() => {
    throw new ApiError(0, "Can't reach StateSync. Is it running?")
  })
  if (response.ok) return response

  const detail = detailText(await response.json().catch(() => null))
  if (response.status === 401) {
    if (path !== '/session') announceAuthExpired() // a wrong password is for the sign-in form to show
    throw new ApiError(401, detail ?? 'Please sign in.')
  }
  if (response.status === 429) {
    const header = response.headers.get('Retry-After')
    const seconds = header && /^\d+$/.test(header) ? Number(header) : null
    throw new ApiError(
      429,
      seconds ? `Rate limit reached. Try again in ${seconds} seconds.` : 'Rate limit reached. Try again shortly.',
      seconds,
    )
  }
  throw new ApiError(response.status, detail ?? `Request failed (HTTP ${response.status}).`)
}

export async function apiFetch<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const text = await (await request(path, options)).text()
  return (text ? JSON.parse(text) : null) as T
}

/** Ask a question and watch it being answered: `onNews` gets every step that begins and every piece of the answer.
 * The reply is one JSON object per line, the finished answer last (backend/statesync/api/ask.py). */
async function ask(
  body: { question: string; workspace_id: string; session_id: string },
  onNews: (news: News) => void,
): Promise<Turn> {
  const reader = (await request('/ask', { method: 'POST', body })).body!.pipeThrough(new TextDecoderStream()).getReader()
  let unfinished = ''
  for (;;) {
    const { done, value } = await reader.read().catch(() => ({ done: true, value: undefined }))
    if (done) throw new ApiError(0, 'The connection was lost. Reopen the conversation in a moment to see the answer.')
    const lines = (unfinished + value).split('\n')
    unfinished = lines.pop() ?? ''
    for (const line of lines) {
      const news = JSON.parse(line) as News | { turn: Turn } | { problem: string }
      if ('turn' in news) return news.turn
      if ('problem' in news) throw new ApiError(503, news.problem)
      onNews(news)
    }
  }
}

const enc = encodeURIComponent

export const api = {
  health: () => apiFetch<{ status: string }>('/health'),
  signIn: (password: string) => apiFetch<null>('/session', { method: 'POST', body: { password } }),
  signOut: () => apiFetch<null>('/session', { method: 'DELETE' }),

  ask,
  conversations: () => apiFetch<{ conversations: ConversationSummary[] }>('/conversations'),
  conversation: (sessionId: string) => apiFetch<{ turns: Turn[] }>(`/conversations/${enc(sessionId)}`),
  turnRows: (sessionId: string, turnIndex: number) =>
    apiFetch<{ rows: Row[] }>(`/conversations/${enc(sessionId)}/turns/${turnIndex}/rows`),
  deleteConversation: (sessionId: string) =>
    apiFetch<null>(`/conversations/${enc(sessionId)}`, { method: 'DELETE' }),

  workspaces: () => apiFetch<{ workspaces: Workspace[] }>('/workspaces'),
  workspace: (id: string) => apiFetch<{ workspace: Workspace }>(`/workspaces/${enc(id)}`),
  createWorkspace: (body: { name: string; connection_id: string; business_context?: string }) =>
    apiFetch<{ workspace: Workspace }>('/workspaces', { method: 'POST', body }),
  updateWorkspace: (id: string, body: { name?: string; business_context?: string }) =>
    apiFetch<{ workspace: Workspace }>(`/workspaces/${enc(id)}`, { method: 'PATCH', body }),
  deleteWorkspace: (id: string) => apiFetch<null>(`/workspaces/${enc(id)}`, { method: 'DELETE' }),
  workspaceTables: (id: string) => apiFetch<SchemaGraph>(`/workspaces/${enc(id)}/tables`),

  notes: (id: string) => apiFetch<{ notes: Note[] }>(`/workspaces/${enc(id)}/notes`),
  saveNotes: (id: string, items: { table_name: string; column_name: string; description: string | null }[]) =>
    apiFetch<{ updated: number }>(`/workspaces/${enc(id)}/notes`, { method: 'PUT', body: { items } }),
  definitions: (id: string) => apiFetch<{ definitions: Definition[] }>(`/workspaces/${enc(id)}/definitions`),
  saveDefinitions: (id: string, items: { term: string; definition: string }[]) =>
    apiFetch<{ definitions: Definition[] }>(`/workspaces/${enc(id)}/definitions`, { method: 'PUT', body: { items } }),
  deleteDefinition: (id: string, definitionId: string) =>
    apiFetch<null>(`/workspaces/${enc(id)}/definitions/${enc(definitionId)}`, { method: 'DELETE' }),
  examples: (id: string) => apiFetch<{ examples: Example[] }>(`/workspaces/${enc(id)}/examples`),
  addExample: (id: string, body: { question: string; sql: string }) =>
    apiFetch<{ example_id: string }>(`/workspaces/${enc(id)}/examples`, { method: 'POST', body }),
  removeExample: (id: string, question: string) =>
    apiFetch<{ removed: number }>(`/workspaces/${enc(id)}/examples`, { method: 'DELETE', body: { question } }),
  startDraft: (id: string) => apiFetch<{ job: DraftJob }>(`/workspaces/${enc(id)}/draft`, { method: 'POST' }),
  draftStatus: (id: string) => apiFetch<{ job: DraftJob | null }>(`/workspaces/${enc(id)}/draft`),
  approveWorkspace: (id: string) =>
    apiFetch<{ workspace: Workspace; approved_columns: number; approved_definitions: number }>(
      `/workspaces/${enc(id)}/approve`,
      { method: 'POST' },
    ),
  workspaceFolders: (id: string) => apiFetch<{ folder_ids: string[] }>(`/workspaces/${enc(id)}/folders`),
  setWorkspaceFolders: (id: string, folderIds: string[]) =>
    apiFetch<{ folder_ids: string[] }>(`/workspaces/${enc(id)}/folders`, {
      method: 'PUT',
      body: { folder_ids: folderIds },
    }),

  connections: () => apiFetch<{ connections: Connection[] }>('/connections'),
  createConnection: (body: NewConnection) => apiFetch<ConnectionCheck>('/connections', { method: 'POST', body }),
  setConnectionSchema: (id: string, schemaName: string) =>
    apiFetch<{ connection: Connection }>(`/connections/${enc(id)}/schema`, {
      method: 'PUT',
      body: { schema_name: schemaName },
    }),
  testConnection: (id: string) => apiFetch<ConnectionCheck>(`/connections/${enc(id)}/test`, { method: 'POST' }),
  deleteConnection: (id: string) => apiFetch<null>(`/connections/${enc(id)}`, { method: 'DELETE' }),

  folders: () => apiFetch<{ folders: LibraryFolder[] }>('/folders'),
  createFolder: (name: string) => apiFetch<{ folder: LibraryFolder }>('/folders', { method: 'POST', body: { name } }),
  renameFolder: (id: string, name: string) =>
    apiFetch<{ folder: LibraryFolder }>(`/folders/${enc(id)}`, { method: 'PATCH', body: { name } }),
  deleteFolder: (id: string) => apiFetch<null>(`/folders/${enc(id)}`, { method: 'DELETE' }),
  documents: (folderId: string) => apiFetch<{ documents: LibraryDocument[] }>(`/folders/${enc(folderId)}/documents`),
  uploadDocument: (folderId: string, file: File, contentType: string) =>
    apiFetch<{ document: LibraryDocument }>(`/folders/${enc(folderId)}/documents`, {
      method: 'POST',
      upload: { file, contentType, filename: file.name },
    }),
  deleteDocument: (id: string) => apiFetch<null>(`/documents/${enc(id)}`, { method: 'DELETE' }),
}
