// The Inspector's logic: turns an answer's trace into the steps the page shows. Nothing here fetches or renders.

import type { Passage, SchemaGraph, Trace, Turn } from '@/api/types'

export type StepId = 'router' | 'database' | 'search' | 'order' | 'writer'

/** The steps that ran for this answer, in order. */
export function stepsOf({ route, trace }: Pick<Turn, 'route' | 'trace'>): StepId[] {
  const steps: StepId[] = ['router']
  if (route === 'sql' || route === 'hybrid') steps.push('database')
  if (trace.search) steps.push('search')
  if (trace.search?.scored) steps.push('order')
  return [...steps, 'writer']
}

/** How long each step took. Completing and splitting the question belong to choosing the source. */
export function stepTimes(trace: Trace): Partial<Record<StepId, number>> {
  const sum = (...names: string[]) =>
    trace.steps.filter((s) => names.includes(s.name)).reduce((total, s) => total + s.ms, 0)
  return {
    router: sum('question', 'route', 'split'),
    database: sum('database'),
    search: trace.search?.ms.search,
    order: trace.search?.ms.order,
    writer: sum('answer'),
  }
}

export interface RankRow {
  passage: Passage
  /** Its place in the order the writer is given, from 1. */
  place: number
  /** Among the passages the answer writer reads. */
  read: boolean
  /** Places gained (positive) or lost against the order the search returned. */
  moved: number
}

export function rankRows(passages: Passage[], read: number): RankRow[] {
  return passages.map((passage, i) => ({
    passage,
    place: i + 1,
    read: i < read,
    moved: passage.rank_searched - (i + 1),
  }))
}

/** How many of the passages that are read were not among the first `read` of the search. */
export function movedIn(rows: RankRow[], read: number): number {
  return rows.filter((r) => r.read && r.passage.rank_searched > read).length
}

export interface FoundDocument {
  document_id: string
  title: string
  passages: number
}

/** The documents the passages come from, in first-seen order, with how many passages each has. */
export function documentsOf(passages: Passage[]): FoundDocument[] {
  const seen = new Map<string, FoundDocument>()
  for (const p of passages) {
    const cur = seen.get(p.document_id)
    if (cur) {
      cur.passages += 1
    } else {
      seen.set(p.document_id, { document_id: p.document_id, title: p.title, passages: 1 })
    }
  }
  return [...seen.values()]
}

const ROUTE_OPTION: Record<string, string> = {
  sql: 'Database only',
  docs: 'Documents only',
  both: 'Both sources',
  neither: 'Neither source',
}

/** Jev's probability for each source, highest first; the first is the route taken. */
export function routeProbabilities(trace: Trace): { option: string; label: string; p: number }[] {
  return Object.entries(trace.router.probabilities ?? {})
    .map(([option, p]) => ({ option, label: ROUTE_OPTION[option] ?? option, p }))
    .sort((a, b) => b.p - a.p)
}

/** The tables a SQL statement reads, among those the schema has (FROM and JOIN targets; schema prefix and quotes ignored). */
export function tablesUsed(sql: string | null | undefined, graph: SchemaGraph | null | undefined): string[] {
  if (!sql || !graph) return []
  const known = new Map(graph.tables.map((t) => [t.name.toLowerCase(), t.name]))
  const found = new Set<string>()
  const re = /\b(?:from|join)\s+((?:"[^"]+"|[\w$]+)(?:\s*\.\s*(?:"[^"]+"|[\w$]+))?)/gi
  let m: RegExpExecArray | null
  while ((m = re.exec(sql)) !== null) {
    const last = m[1].split('.').pop() ?? ''
    const name = known.get(last.trim().replace(/^"|"$/g, '').toLowerCase())
    if (name) found.add(name)
  }
  return graph.tables.map((t) => t.name).filter((n) => found.has(n))
}

const ROLE: Record<string, string> = {
  'follow-up': 'Completing the question',
  split: 'Splitting the question',
  sql: 'Writing the query',
  answer: 'Writing the answer',
}

export interface CostRow {
  step: string
  by: string
  ms: number
  tokensIn?: number
  tokensOut?: number
  failed?: boolean
}

/** Every model that worked on the answer: Jev's two jobs, then each call to a language model. */
export function costRows(trace: Trace): CostRow[] {
  const rows: CostRow[] = []
  if (trace.router.probabilities) {
    rows.push({ step: 'Choosing the source', by: 'Jev', ms: trace.steps.find((s) => s.name === 'route')?.ms ?? 0 })
  }
  if (trace.search?.scored) {
    rows.push({ step: `Ordering ${trace.search.scored} passages`, by: 'Jev', ms: trace.search.ms.order })
  }
  for (const c of trace.model_calls) {
    rows.push({
      step: ROLE[c.role] ?? c.role,
      by: c.model,
      ms: c.ms,
      tokensIn: c.tokens_in,
      tokensOut: c.tokens_out,
      failed: Boolean(c.error),
    })
  }
  return rows
}

/** Lays tables out in columns of roughly equal height: returns each table's column and its y offset, plus the canvas size. */
export function layoutTables(
  graph: SchemaGraph, columns: number, tableWidth: number, rowHeight: number, headerHeight: number, gap: number,
): { positions: Map<string, { x: number; y: number; height: number }>; width: number; height: number } {
  const cols = Math.max(1, columns)
  const heights = new Array<number>(cols).fill(0)
  const positions = new Map<string, { x: number; y: number; height: number }>()
  for (const t of graph.tables) {
    const h = headerHeight + t.columns.length * rowHeight
    let col = 0
    for (let i = 1; i < cols; i += 1) if (heights[i] < heights[col]) col = i
    positions.set(t.name, { x: col * (tableWidth + gap), y: heights[col], height: h })
    heights[col] += h + gap
  }
  return { positions, width: cols * tableWidth + (cols - 1) * gap, height: Math.max(0, ...heights) - gap }
}
