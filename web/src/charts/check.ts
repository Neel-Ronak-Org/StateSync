/**
 * The last check on a chart before it is drawn.
 *
 * Vega-Lite can fetch data and evaluate expressions, and a chart's shape was chosen by a language model. The backend
 * builds every chart from a short list of known properties (pipeline/write_answer.py, build_chart); this checks the
 * result against the same list, without relying on it. Anything else is refused, never repaired: the answer is shown
 * without its chart.
 */

const MARKS = ['bar', 'line', 'point', 'area', 'tick', 'rect', 'arc']
const TYPES = ['quantitative', 'nominal', 'ordinal', 'temporal']
const AGGREGATES = ['sum', 'mean', 'count', 'min', 'max', 'median']
const TOP_LEVEL = ['$schema', 'mark', 'data', 'encoding', 'title']
const CHANNEL = ['field', 'type', 'aggregate', 'title', 'sort']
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
  check(spec.title === undefined || typeof spec.title === 'string', 'title', 'must be text')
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
    check(
      channel.aggregate === undefined || AGGREGATES.includes(channel.aggregate as string),
      `${place}/aggregate`,
      `must be one of ${AGGREGATES.join(', ')}`,
    )
  }
  return problems
}

// A column named like a year: the theme's compact number format would turn 2023 into "2.023k".
const YEAR_FIELD = /(^|_)(year|yr|fy)(_|$)/i

/** A checked chart with what the page decides added: its size, and plain numbers on a year axis. */
export function readyToDraw(chart: Json, width: number, height: number): Json {
  const encoding = Object.fromEntries(
    Object.entries(chart.encoding as Record<string, Json>).map(([name, channel]) => {
      const years = (name === 'x' || name === 'y') && channel.type === 'quantitative' && YEAR_FIELD.test(String(channel.field))
      return [name, years ? { ...channel, axis: { format: 'd' } } : channel]
    }),
  )
  return { ...chart, encoding, width, height }
}
