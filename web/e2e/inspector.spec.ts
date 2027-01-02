import { expect, test } from '@playwright/test'

import type { Passage } from '../src/api/types'
import { ask, openApp } from './helpers'

const passage = (n: number, searched: number, relevance: number): Passage => ({
  passage_id: `p-${n}`, document_id: 'd-1', title: 'Annual report 2022', page: n, content: `The text of page ${n}.`,
  score: 0.7, relevance, rank_searched: searched, by_words: n === 2,
})

test('shows every step behind an answer from both sources', async ({ page }) => {
  const backend = await openApp(page)
  backend.reply({
    route: 'hybrid',
    answer: 'Acme had the highest revenue, and blames its suppliers.',
    sql: 'SELECT customer_state FROM customers',
    columns: ['company'],
    rows: [{ company: 'Acme' }],
    latency_ms: 9000,
    trace: {
      router: {
        card: 'customers: customer_id, customer_state',
        documents: [{ title: 'Annual report 2022', score: 0.71 }],
        probabilities: { sql: 0.02, docs: 0.03, both: 0.94, neither: 0.01 },
      },
      database_part: 'Which company had the highest revenue?',
      documents_part: 'What does Acme blame?',
      samples: [{ table: 'customers', rows: [{ customer_id: 'a1' }] }],
      failures: [{ sql: 'SELECT state FROM customers', category: 'undefined_column', message: 'column "state" does not exist' }],
      search: { text: 'What does Acme blame?', read: 2, first_round: [passage(1, 1, 0.1)], scored: 3, ms: { search: 120, order: 400 } },
      passages: [passage(3, 3, 0.97), passage(1, 1, 0.4), passage(2, 2, 0.1)],
      steps: [{ name: 'route', ms: 700 }, { name: 'split', ms: 800 }, { name: 'database', ms: 4000 }, { name: 'answer', ms: 2000 }],
    },
  })
  await ask(page, 'Which company had the highest revenue, and what does it blame?')
  await page.getByRole('button', { name: 'Inspect pipeline' }).click()

  const inspector = page.getByTestId('inspector')
  await expect(inspector).toContainText('Route taken: Database + documents')
  await expect(inspector.getByTestId('route-probabilities')).toContainText('Both sources0.94')
  await expect(inspector.getByTestId('inspect-step-router')).toContainText('1.5 s')
  await expect(inspector.getByTestId('split')).toContainText('Documents part: What does Acme blame?')

  const database = inspector.getByTestId('inspect-step-database')
  await expect(database).toContainText('the table this query read (customers)')
  await expect(database.getByTestId('failed-attempt')).toContainText('Attempt 1: undefined column')
  await expect(database).toContainText('Query that ran (attempt 2)')

  const rows = inspector.getByTestId('rank-row')
  await expect(rows).toHaveCount(3)
  await expect(rows.nth(0)).toContainText('Annual report 2022, p. 3')
  await expect(rows.nth(2)).toHaveAttribute('data-read', 'false')
  await expect(rows.nth(2)).toContainText('#2 (words)')
  await expect(inspector.getByTestId('inspect-step-order')).toContainText('Jev moved 1 passage into them')
  await rows.nth(0).click()
  await expect(inspector).toContainText('The text of page 3.')

  await expect(inspector.getByTestId('cost-table')).toContainText('Ordering 3 passages')
})

test('says so when Jev was not reached, and still opens after a reload', async ({ page }) => {
  const backend = await openApp(page)
  backend.reply({ route: 'hybrid', trace: { router: { unavailable: 'timed out' } } })
  await ask(page, 'How many orders are there?')
  await expect(page.getByTestId('answer-text')).toBeVisible()
  await page.reload()
  await page.getByRole('button', { name: 'Inspect pipeline' }).click()
  await expect(page.getByTestId('inspect-step-router')).toContainText('Jev could not be reached (timed out), so both sources were searched.')
})
