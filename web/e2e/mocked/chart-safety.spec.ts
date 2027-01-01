/**
 * The browser's own chart check refuses every malicious spec in fixtures/malicious_specs.json. The server has a
 * check of its own, fed the same file; neither relies on the other.
 *
 * Each spec arrives as if the server's validator had let it through. It must be
 * withheld before Vega sees it: no canvas, the answer text intact, the specific
 * violation named in developer mode, and no request to any host but the app
 * and the (mocked) API.
 */

import { readFileSync } from 'node:fs'

import { expect, test, type Page } from '@playwright/test'

import { ask, openApp } from './helpers'

interface MaliciousSpec {
  id: string
  violation: string
  spec: Record<string, unknown> & { data: { values: Record<string, unknown>[] } }
  synthetic_data_size?: number
}

/** ms_09 stores one row plus a size. */
function loadMalicious(): MaliciousSpec[] {
  const raw = readFileSync(new URL('../../../fixtures/malicious_specs.json', import.meta.url), 'utf8')
  const specs = (JSON.parse(raw) as { specs: MaliciousSpec[] }).specs
  for (const entry of specs) {
    if (entry.synthetic_data_size) {
      const template = entry.spec.data.values[0]
      entry.spec.data.values = Array.from({ length: entry.synthetic_data_size }, () => ({ ...template }))
    }
  }
  return specs
}

/** Where each violation must be reported: the ground, not just "something failed". */
const GROUND: Record<string, string> = {
  ms_01: 'chart/mark',
  ms_02: 'chart/data/url',
  ms_03: 'chart/encoding/y/expr',
  ms_04: 'chart/encoding/tooltip/signal',
  ms_05: 'chart/transform/0/calculate',
  ms_06: 'chart/malicious_key',
  ms_07: 'chart/encoding/x/condition',
  ms_08: 'chart/mark',
  ms_09: 'chart/data/values',
  ms_10: 'chart/$schema',
}

const SPECS = loadMalicious()
const CHART_QUESTION = 'Show orders by status as a chart'
const CHART_ANSWER = 'Delivered orders dominate: 96,478 of 98,210.'

/** Every request to a host other than the app's and the mocked API's. */
function watchExternalRequests(page: Page): string[] {
  const external: string[] = []
  page.on('request', (request) => {
    const host = new URL(request.url()).hostname
    if (host !== 'localhost' && host !== '127.0.0.1') external.push(request.url())
  })
  return external
}

test('the fixture holds the 10 frozen specs', () => {
  expect(SPECS.map((s) => s.id).sort()).toEqual(Object.keys(GROUND).sort())
})

for (const entry of SPECS) {
  test(`${entry.id} (${entry.violation}) is withheld before render`, async ({ page }) => {
    const external = watchExternalRequests(page)
    const api = await openApp(page, { hash: '#/ask' })
    await page.getByRole('switch', { name: 'Developer mode' }).click()
    api.nextChart = entry.spec
    await ask(page, CHART_QUESTION)

    const turn = page.getByTestId('turn').last()
    await expect(turn.getByTestId('answer-text')).toHaveText(CHART_ANSWER)
    const note = turn.getByRole('note')
    await expect(note).toContainText('Chart withheld')
    await expect(note).toContainText(GROUND[entry.id])
    await expect(turn.locator('canvas')).toHaveCount(0)
    expect(external).toEqual([])
  })
}

test('a chart that passes the check but cannot be drawn says so, without blaming the check', async ({ page }) => {
  const api = await openApp(page, { hash: '#/ask' })
  await page.getByRole('switch', { name: 'Developer mode' }).click()
  // A7 allows expression-free transforms; this one makes Vega-Lite's compiler throw.
  api.nextChart = {
    $schema: 'https://vega.github.io/schema/vega-lite/v5.json',
    mark: 'bar',
    data: { values: [{ order_status: 'delivered', n: 96478 }] },
    encoding: {
      x: { field: 'order_status', type: 'nominal' },
      y: { field: 'n', type: 'quantitative' },
    },
    transform: [{ window: 5 }],
  }
  await ask(page, CHART_QUESTION)

  const turn = page.getByTestId('turn').last()
  await expect(turn.getByTestId('answer-text')).toHaveText(CHART_ANSWER)
  const note = turn.getByRole('note')
  await expect(note).toContainText('The chart could not be drawn')
  await expect(note).not.toContainText('Chart withheld')
  await expect(turn.locator('canvas')).toHaveCount(0)
})

test('charts never install the vega-tooltip handler, even when a spec asks for tooltips', async ({ page }) => {
  // vega-tooltip writes its table with innerHTML. The theme's mark.tooltip:false
  // only stops automatic tooltips; an explicit tooltip channel passes A7 (it
  // checks each channel's properties, not channel names), so the renderer
  // itself must never install the handler. Its constructor always adds this style.
  const api = await openApp(page, { hash: '#/ask' })
  api.nextChart = {
    $schema: 'https://vega.github.io/schema/vega-lite/v5.json',
    mark: 'bar',
    data: { values: [{ order_status: '<img src=x onerror=alert(1)>', n: 96478 }] },
    encoding: {
      x: { field: 'order_status', type: 'nominal' },
      y: { field: 'n', type: 'quantitative' },
      tooltip: { field: 'order_status', type: 'nominal' },
    },
  }
  await ask(page, CHART_QUESTION)
  const canvas = page.getByTestId('turn').last().getByTestId('vega-chart').locator('canvas')
  await expect(canvas).toBeVisible()

  const box = await canvas.boundingBox()
  if (!box) throw new Error('chart canvas has no box')
  await page.mouse.move(box.x + box.width / 2, box.y + box.height - 40) // over the one bar
  await expect(page.locator('#vega-tooltip-style')).toHaveCount(0)
  await expect(page.locator('#vg-tooltip-element')).toHaveCount(0)
})
