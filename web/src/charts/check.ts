/**
 * The last check on a chart before it is drawn.
 *
 * Vega-Lite can fetch data and evaluate expressions. The backend makes every chart from a few known properties
 * (pipeline/chart.py); this checks the result against the same list, without relying on it. Anything else is refused,
 * never repaired: the answer is shown without its chart.
 */

const MARKS = ['bar', 'line']
const TYPES = ['quantitative', 'nominal', 'ordinal', 'temporal']
const TOP_LEVEL = ['$schema', 'mark', 'data', 'encoding']
const CHANNEL = ['field', 'type', 'title', 'sort']
const SCHEMA = 'https://vega.github.io/schema/vega-lite/v5.json'
const MAX_ROWS = 5000

type Json = Record<string, unknown>

function asObject(value: unknown): Json | null {
  return value !== null && typeof value === 'object' && !Array.isArray(value) ? (value as Json) : null
}

/** What is wrong with a chart, each with its place in it. Only a chart with nothing wrong may be drawn. */
export function problemsIn(chart: unknown): string[] {
  const spec = asObject(chart)
  if (!spec) return ['chart: not an object']
  const problems: string[] = []
  const check = (ok: boolean, place: string, problem: string) => {
    if (!ok) problems.push(`${place}: ${problem}`)
  }

  for (const key of Object.keys(spec)) check(TOP_LEVEL.includes(key), key, 'not allowed')
  check(spec.$schema === undefined || spec.$schema === SCHEMA, '$schema', `must be ${SCHEMA}`)
  check(MARKS.includes(spec.mark as string), 'mark', `must be one of ${MARKS.join(', ')}`)

  const data = asObject(spec.data) ?? {}
  for (const key of Object.keys(data)) check(key === 'values', `data/${key}`, 'not allowed')
  check(Array.isArray(data.values), 'data/values', 'must be the rows themselves')
  check(!Array.isArray(data.values) || data.values.length <= MAX_ROWS, 'data/values', `more than ${MAX_ROWS} rows`)

  const encoding = asObject(spec.encoding)
  check(encoding !== null, 'encoding', 'must be an object')
  for (const [name, value] of Object.entries(encoding ?? {})) {
    const channel = asObject(value)
    const place = `encoding/${name}`
    if (!channel) {
      problems.push(`${place}: must be an object`)
      continue
    }
    for (const [key, setting] of Object.entries(channel)) {
      check(CHANNEL.includes(key), `${place}/${key}`, 'not allowed')
      check(typeof setting === 'string', `${place}/${key}`, 'must be text')
    }
    check(TYPES.includes(channel.type as string), `${place}/type`, `must be one of ${TYPES.join(', ')}`)
  }
  return problems
}
