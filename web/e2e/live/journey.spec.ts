/** The main journeys through the real pipeline, one at a time. The conversations stay in the history. */

import { expect, test } from '@playwright/test'

import { askLive, signIn, watchCsp } from './helpers'

const COUNT_QUESTION = 'How many orders are there in total?'
const CHART_QUESTION = 'Show orders by city as a bar chart'

test('a database answer shows its text and its result table', async ({ page }) => {
  await signIn(page)
  const turn = await askLive(page, COUNT_QUESTION)
  await expect(turn.getByTestId('answer-text')).not.toBeEmpty()
  await expect(turn.getByRole('table')).toBeVisible()
})

test('a chart answer is drawn under the served CSP, with no violation', async ({ page }) => {
  const violations = await watchCsp(page)
  await signIn(page)
  const turn = await askLive(page, CHART_QUESTION)

  const chart = turn.getByTestId('vega-chart')
  expect(await chart.count(), `the pipeline returned no chart for "${CHART_QUESTION}"`).toBe(1)
  // Both validators must agree: a spec the server sent must pass the browser's check too.
  await expect(turn.getByText('Chart withheld')).toHaveCount(0)
  await expect(chart.locator('canvas')).toBeVisible()
  expect(await violations()).toEqual([])
})
