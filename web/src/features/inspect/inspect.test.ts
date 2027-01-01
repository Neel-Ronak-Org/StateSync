import { describe, expect, it } from 'vitest'

import type { Passage, SchemaGraph, Trace } from '@/api/types'
import {
  costRows, documentsOf, layoutTables, movedIn, rankRows, routeProbabilities, stepsOf, stepTimes, tablesUsed,
} from '@/features/inspect/inspect'

const passage = (id: string, relevance: number | null, searched: number, doc = 'd1'): Passage => ({
  passage_id: id, document_id: doc, title: doc === 'd1' ? 'ACME 2022 10-K' : 'ACME 2021 10-K', page: 3, score: 0.7,
  content: 'text', relevance, rank_searched: searched, by_words: false,
})
const passages = [passage('c', 0.95, 3), passage('a', 0.6, 1, 'd2'), passage('b', 0.1, 2)]

const empty: Trace = {
  verified: false, caveats: [], figures: null, explanation: null, router: {}, database_part: '', documents_part: '',
  samples: [], failures: [], search: null, passages: [], model_calls: [], steps: [],
}
const searched: Trace = {
  ...empty,
  passages,
  router: { probabilities: { sql: 0.1, docs: 0.7, both: 0.15, neither: 0.05 } },
  search: { text: 'q', read: 2, first_round: [], scored: 3, ms: { search: 120, order: 40 } },
  model_calls: [{ role: 'answer', model: 'gpt-oss-120b', tokens_in: 4000, tokens_out: 300, ms: 2500 }],
  steps: [{ name: 'question', ms: 1 }, { name: 'route', ms: 900 }, { name: 'documents', ms: 160 }, { name: 'answer', ms: 2510 }],
}

describe('steps', () => {
  it('lists what ran for each route', () => {
    expect(stepsOf({ route: 'sql', trace: empty })).toEqual(['router', 'database', 'writer'])
    expect(stepsOf({ route: 'docs', trace: searched })).toEqual(['router', 'search', 'order', 'writer'])
    expect(stepsOf({ route: 'neither', trace: empty })).toEqual(['router', 'writer'])
  })
  it('shows the documents when the database could not answer and they were searched instead', () => {
    expect(stepsOf({ route: 'sql', trace: searched })).toEqual(['router', 'database', 'search', 'order', 'writer'])
  })
  it('leaves the ordering out when Jev scored nothing', () => {
    const trace = { ...searched, search: { ...searched.search!, scored: 0 } }
    expect(stepsOf({ route: 'docs', trace })).toEqual(['router', 'search', 'writer'])
  })
  it('adds up the time of each', () => {
    expect(stepTimes(searched)).toEqual({ router: 901, database: 0, search: 120, order: 40, writer: 2510 })
  })
})

describe('passages', () => {
  it('says what the writer reads and how far each passage moved', () => {
    const rows = rankRows(passages, 2)
    expect(rows.map((r) => [r.passage.passage_id, r.place, r.read, r.moved])).toEqual([
      ['c', 1, true, 2], ['a', 2, true, -1], ['b', 3, false, -1],
    ])
    expect(movedIn(rows, 2)).toBe(1)
  })
  it('groups them by document in first-seen order', () => {
    expect(documentsOf(passages)).toEqual([
      { document_id: 'd1', title: 'ACME 2022 10-K', passages: 2 },
      { document_id: 'd2', title: 'ACME 2021 10-K', passages: 1 },
    ])
  })
})

describe('router', () => {
  it('puts the chosen source first', () => {
    expect(routeProbabilities(searched).map((r) => r.label)).toEqual([
      'Documents only', 'Both sources', 'Database only', 'Neither source',
    ])
  })
  it('has nothing to show when Jev was not reached', () => {
    expect(routeProbabilities({ ...empty, router: { unavailable: 'timed out' } })).toEqual([])
  })
})

const graph: SchemaGraph = {
  edges: [],
  tables: [
    { name: 'companies', row_estimate: 31, columns: [{ name: 'ticker', type: 'text', nullable: false, foreign_key: false }] },
    { name: 'annual_metrics', row_estimate: 5000, columns: [
      { name: 'ticker', type: 'text', nullable: false, foreign_key: true }, { name: 'value', type: 'numeric', nullable: true, foreign_key: false }] },
    { name: 'facts', row_estimate: 9, columns: [] },
  ],
}

describe('schema', () => {
  it('finds the tables a statement reads, with schema prefixes and quotes', () => {
    const sql = 'SELECT c.name FROM sec.annual_metrics am JOIN "companies" c ON c.ticker = am.ticker WHERE x IN (SELECT 1 FROM other_table)'
    expect(tablesUsed(sql, graph)).toEqual(['companies', 'annual_metrics'])
    expect(tablesUsed(null, graph)).toEqual([])
    expect(tablesUsed(sql, null)).toEqual([])
  })
  it('lays tables out in balanced columns', () => {
    const { positions, width, height } = layoutTables(graph, 2, 200, 20, 30, 10)
    expect(positions.get('companies')).toEqual({ x: 0, y: 0, height: 50 })
    expect(positions.get('annual_metrics')).toEqual({ x: 210, y: 0, height: 70 })
    expect(positions.get('facts')).toEqual({ x: 0, y: 60, height: 30 })
    expect([width, height]).toEqual([410, 90])
  })
})

describe('cost', () => {
  it("lists Jev's two jobs and every model call", () => {
    expect(costRows(searched).map((r) => [r.step, r.by, r.ms])).toEqual([
      ['Choosing the source', 'Jev', 900], ['Ordering 3 passages', 'Jev', 40], ['Writing the answer', 'gpt-oss-120b', 2500],
    ])
    expect(costRows(empty)).toEqual([])
  })
})
