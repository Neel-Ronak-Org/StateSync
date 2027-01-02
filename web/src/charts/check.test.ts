import { describe, expect, it } from 'vitest'

import { problemsIn } from '@/charts/check'
import malicious from '@/charts/malicious-charts.json'

const chart = {
  $schema: 'https://vega.github.io/schema/vega-lite/v5.json',
  mark: 'line',
  data: { values: [{ year: 2018, revenue: 110 }, { year: 2023, revenue: 211 }] },
  encoding: { x: { field: 'year', type: 'ordinal', title: 'Year' }, y: { field: 'revenue', type: 'quantitative', sort: '-x' } },
}

describe('the check before drawing', () => {
  it('passes a chart as the backend builds it', () => {
    expect(problemsIn(chart)).toEqual([])
  })
  it.each(malicious)('refuses $name, and says where', ({ place, chart: spec }) => {
    expect(problemsIn(spec).some((p) => p.startsWith(`${place}:`))).toBe(true)
  })
  it('refuses what is not a chart, and too many rows', () => {
    expect(problemsIn('<script>')).toHaveLength(1)
    expect(problemsIn({ ...chart, data: { values: Array(5001).fill({ year: 1 }) } })).toEqual([
      'data/values: more than 5000 rows',
    ])
  })
})
