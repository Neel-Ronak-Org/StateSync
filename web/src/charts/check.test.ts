import { describe, expect, it } from 'vitest'

import { problemsIn, readyToDraw } from '@/charts/check'
import malicious from '@/charts/malicious-charts.json'

const chart = (x: string, type = 'quantitative') => ({
  $schema: 'https://vega.github.io/schema/vega-lite/v5.json',
  mark: 'line',
  title: 'Revenue',
  data: { values: [{ [x]: 2018, revenue: 110 }, { [x]: 2023, revenue: 211 }] },
  encoding: { x: { field: x, type }, y: { field: 'revenue', type: 'quantitative', aggregate: 'sum', title: 'Revenue' } },
})

describe('the check before drawing', () => {
  it('passes a chart as the backend builds it', () => {
    expect(problemsIn(chart('year'))).toEqual([])
  })
  it.each(malicious)('refuses $name, and says where', ({ place, chart: spec }) => {
    expect(problemsIn(spec).some((p) => p.startsWith(`${place}:`))).toBe(true)
  })
  it('refuses what is not a chart, and too many rows', () => {
    expect(problemsIn('<script>')).toHaveLength(1)
    expect(problemsIn({ ...chart('year'), data: { values: Array(5001).fill({ year: 1 }) } })).toEqual([
      'data/values: more than 5000 rows',
    ])
  })
})

describe('what the page adds', () => {
  const axisOfX = (x: string, type?: string) =>
    (readyToDraw(chart(x, type), 600, 260).encoding as Record<string, { axis?: unknown }>).x.axis

  it('gives the chart its size', () => {
    expect(readyToDraw(chart('year'), 600, 260)).toMatchObject({ width: 600, height: 260 })
  })
  it('writes years plainly on a number axis, and leaves every other axis alone', () => {
    expect(axisOfX('fiscal_year')).toEqual({ format: 'd' })
    expect(axisOfX('year', 'ordinal')).toBeUndefined()
    expect(axisOfX('yearly_total')).toBeUndefined()
  })
})
