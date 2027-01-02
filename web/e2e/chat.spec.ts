import { readFileSync } from 'node:fs'

import { expect, test } from '@playwright/test'

import { BY_STATUS, FROM_DOCUMENT, PASSWORD, type FakeBackend } from './fake-backend'
import { ask, openApp } from './helpers'

const COUNT = 'How many orders are there?'

test.describe('signing in', () => {
  test('refuses a wrong password in words, and lets the right one in', async ({ page }) => {
    const backend = await openApp(page, { signedIn: false })
    await expect(page.getByRole('heading', { name: 'Sign in to StateSync' })).toBeVisible()
    await page.getByLabel('Password').fill('wrong')
    await page.getByRole('button', { name: 'Sign in' }).click()
    await expect(page.getByRole('alert')).toHaveText('That password is not right.')

    await page.getByLabel('Password').fill(PASSWORD)
    await page.getByRole('button', { name: 'Sign in' }).click()
    await expect(page.getByLabel('Ask a question')).toBeVisible()
    // The password is nowhere in the browser, and every request carries the header another site cannot send.
    expect(await page.evaluate(() => JSON.stringify([{ ...localStorage }, { ...sessionStorage }]))).not.toContain(PASSWORD)
    expect(backend.sent.every((s) => s.headers['x-statesync'] === '1')).toBe(true)
  })

  test('signing out ends the session for good', async ({ page }) => {
    const backend = await openApp(page)
    await page.getByRole('button', { name: 'Sign out' }).click()
    await expect(page.getByRole('heading', { name: 'Sign in to StateSync' })).toBeVisible()
    await expect.poll(() => backend.signedIn).toBe(false)
    await page.reload()
    await expect(page.getByRole('heading', { name: 'Sign in to StateSync' })).toBeVisible()
  })

  test('a session that ends while working returns to sign-in and says why', async ({ page }) => {
    const backend = await openApp(page)
    await expect(page.getByText('Ask about your data')).toBeVisible()
    backend.signedIn = false
    await ask(page, COUNT)
    await expect(page.getByRole('alert')).toContainText('Your session has ended')
  })
})

test.describe('asking', () => {
  test('sends the question to the workspace and shows the answer with its result', async ({ page }) => {
    const backend = await openApp(page)
    await ask(page, COUNT)
    const turn = page.getByTestId('turn')
    await expect(turn.getByTestId('answer-text')).toHaveText('There are 550 orders in total.')
    await expect(turn.getByRole('table')).toContainText('550')
    expect(backend.bodies('POST /ask')[0]).toMatchObject({ question: COUNT, workspace_id: backend.workspaces[0].workspace_id })
  })

  test('Enter sends, Shift+Enter makes a new line', async ({ page }) => {
    const backend = await openApp(page)
    const box = page.getByLabel('Ask a question')
    await box.fill('first line')
    await box.press('Shift+Enter')
    await box.pressSequentially('second line')
    await expect(box).toHaveValue('first line\nsecond line')
    expect(backend.bodies('POST /ask')).toHaveLength(0)
    await box.press('Enter')
    await expect(page.getByTestId('turn')).toHaveCount(1)
    await expect(box).toHaveValue('')
  })

  test('offers the workspace\'s own questions on an empty chat', async ({ page }) => {
    const backend = await openApp(page, { seed: (b) => void b.addWorkspace('Filings', { suggestions: ['What was the revenue?'] }) })
    await page.getByRole('button', { name: 'What was the revenue?' }).click()
    await expect(page.getByTestId('answer-text')).toBeVisible()
    expect(backend.bodies('POST /ask')[0].question).toBe('What was the revenue?')
  })

  test('draws a chart as wide as the answer, within the content policy', async ({ page }) => {
    const blocked: string[] = []
    page.on('console', (message) => {
      if (/Content Security Policy/i.test(message.text())) blocked.push(message.text())
    })
    const backend = await openApp(page)
    backend.reply(BY_STATUS)
    await ask(page, 'Orders by status as a chart')
    const canvas = page.getByTestId('vega-chart').locator('canvas')
    await expect(canvas).toBeVisible()
    const [chart, turn] = await Promise.all([canvas.boundingBox(), page.getByTestId('turn').boundingBox()])
    expect(chart!.width).toBeGreaterThan(turn!.width * 0.6)
    expect(blocked).toEqual([])
  })

  test('shows an answer without its chart when the chart fails the safety check', async ({ page }) => {
    const backend = await openApp(page)
    backend.reply({ ...BY_STATUS, chart: { ...BY_STATUS.chart, transform: [{ calculate: 'datum.n * 2', as: 'double' }] } })
    await ask(page, 'Orders by status as a chart')
    await expect(page.getByTestId('answer-text')).toContainText('Delivered orders dominate')
    await expect(page.getByRole('note')).toContainText('did not pass the safety check')
    await expect(page.locator('canvas')).toHaveCount(0)
  })

  test('marks where each figure came from, and one the data lacks', async ({ page }) => {
    const backend = await openApp(page)
    backend.reply({
      ...BY_STATUS,
      answer: '**Delivered** orders dominate: 96,478 of 98,210, up 12% on last year.',
      trace: {
        figures: {
          figures: [
            { text: '96,478', matched: true, source: { kind: 'cell', row: 0, column: 'n' } },
            { text: '98,210', matched: true, source: { kind: 'aggregate', aggregate: 'sum', column: 'n' } },
            { text: '12%', matched: false, source: null },
          ],
          matched: 2,
          unmatched: ['12%'],
        },
        caveats: ['The explanation mentions a figure not found in the result (12%).'],
      },
    })
    await ask(page, 'Which status is most common?')
    const figures = page.getByTestId('figure')
    await expect(figures).toHaveText(['96,478', '98,210', '12%'])
    await expect(figures.nth(0)).toHaveAttribute('title', 'From the result: row 1, n')
    await expect(figures.nth(1)).toHaveAttribute('title', 'Total of n in the result')
    await expect(figures.nth(2)).toHaveAttribute('data-matched', 'false')
    await expect(page.getByTestId('answer-text').locator('strong')).toHaveText('Delivered')
    await expect(page.getByTestId('answer-caveat')).toContainText('(12%)')
    await expect(page.getByTestId('figures-check')).toHaveCount(0)
  })

  test('a document answer names its source by title and page, opens its text, and has no table', async ({ page }) => {
    const backend = await openApp(page)
    backend.reply(FROM_DOCUMENT)
    await ask(page, 'How fast are refunds issued?')
    await expect(page.getByTestId('citations')).toContainText('1Refund policy, p. 3')
    await expect(page.getByTestId('answer-text')).toHaveText('Refunds are issued within 7 business days1.')
    await page.getByRole('button', { name: 'Source 1: Refund policy, p. 3' }).click()
    await expect(page.getByTestId('page-text')).toHaveText('We pay refunds within 7 business days.')
    await page.keyboard.press('Escape')
    await expect(page.getByRole('table')).toHaveCount(0)
    await expect(page.getByRole('button', { name: 'How I got this' })).toHaveCount(0)
    await expect(page.getByTestId('query-chip')).toHaveCount(0)
  })

  test('"How I got this" explains the query, and Details shows it', async ({ page }) => {
    await openApp(page)
    await ask(page, COUNT)
    await page.getByRole('button', { name: 'How I got this' }).click()
    await expect(page.getByTestId('how-i-got-this')).toHaveText('Counted the rows of orders.')
    await page.getByRole('button', { name: 'Details' }).click()
    const details = page.getByRole('dialog', { name: 'Answer details' })
    await expect(details).toContainText('SELECT count(*) AS total_orders FROM orders')
    await expect(details).toContainText('2,800 / 160')
  })

  test('the result downloads as CSV', async ({ page }) => {
    const backend = await openApp(page)
    backend.reply(BY_STATUS)
    await ask(page, 'Orders by status')
    const download = page.waitForEvent('download')
    await page.getByRole('button', { name: 'Download CSV' }).click()
    const file = await download
    expect(file.suggestedFilename()).toBe('statesync-1.csv')
    expect(readFileSync(await file.path(), 'utf8').split('\n').slice(0, 2)).toEqual(['order_status,n', 'delivered,96478'])
  })

  test('says when to try again after too many questions, and can retry', async ({ page }) => {
    const backend = await openApp(page)
    backend.refuse('POST /ask', 429, 'Too many questions.', { 'Retry-After': '17' })
    await ask(page, COUNT)
    await expect(page.getByText('Try again in 17 seconds')).toBeVisible()
    await page.getByRole('button', { name: 'Retry' }).click()
    await expect(page.getByTestId('answer-text')).toHaveText('There are 550 orders in total.')
    await expect(page.getByTestId('turn')).toHaveCount(1)
  })
})

test.describe('approving an answer', () => {
  test('a thumbs-up on a new query saves it for the workspace', async ({ page }) => {
    const backend = await openApp(page)
    await ask(page, COUNT)
    await expect(page.getByTestId('query-chip')).toHaveText('New query')
    await expect(page.getByRole('button', { name: 'Mark answer wrong' })).toHaveCount(0)
    await page.getByRole('button', { name: 'Mark answer correct' }).click()
    await expect(page.getByText('Saved as an approved answer for this workspace')).toBeVisible()
    await expect(page.getByRole('button', { name: 'Mark answer correct' })).toBeDisabled()
    expect(backend.examples).toMatchObject([{ question: COUNT, sql_text: 'SELECT count(*) AS total_orders FROM orders' }])
  })

  test('a thumbs-down on a verified answer withdraws the approval', async ({ page }) => {
    const backend = await openApp(page)
    backend.examples = [{ example_id: 'ex-1', question: COUNT, sql_text: 'SELECT 1' }]
    backend.reply({ trace: { verified: true } })
    await ask(page, COUNT)
    await expect(page.getByTestId('query-chip')).toHaveText('Verified')
    await page.getByRole('button', { name: 'Mark answer wrong' }).click()
    await expect(page.getByText('Removed the approved answer')).toBeVisible()
    expect(backend.examples).toEqual([])
  })
})

test.describe('conversations', () => {
  const twoWorkspaces = (b: FakeBackend) => {
    const shop = b.addWorkspace('Shop')
    b.addWorkspace('Network')
    b.addConversation(shop, [
      { question: 'How many orders were there in May?' },
      { question: 'And by city?', columns: ['n'], rows: Array.from({ length: 160 }, (_, n) => ({ n })) },
    ])
  }

  test('follow-ups stay in one conversation; New chat starts another', async ({ page }) => {
    const backend = await openApp(page)
    await ask(page, COUNT)
    await expect(page.getByTestId('answer-text')).toHaveCount(1)
    await ask(page, 'And last year?')
    await expect(page.getByTestId('answer-text')).toHaveCount(2)
    await page.getByRole('button', { name: 'New chat' }).click()
    await expect(page.getByTestId('turn')).toHaveCount(0)
    await ask(page, COUNT)
    await expect(page.getByTestId('answer-text')).toHaveCount(1)
    const [first, second, third] = backend.bodies('POST /ask').map((b) => b.session_id)
    expect(second).toBe(first)
    expect(third).not.toBe(first)
  })

  test('a past one opens in its own workspace, and its long result loads in full', async ({ page }) => {
    const backend = await openApp(page, { seed: twoWorkspaces })
    await page.getByRole('combobox', { name: 'Workspace' }).click()
    await page.getByRole('option', { name: 'Network' }).click()
    await page.getByRole('navigation', { name: 'Conversations' }).getByRole('button', { name: 'How many orders were there in May?' }).click()
    await expect(page.getByTestId('turn')).toHaveCount(2)
    await expect(page.getByRole('combobox', { name: 'Workspace' })).toContainText('Shop')

    const long = page.getByTestId('turn').nth(1)
    await expect(long.getByText('Showing 100 of 160 rows')).toBeVisible()
    await long.getByRole('button', { name: 'Load full result' }).click()
    await expect(long.getByText('160 rows', { exact: true })).toBeVisible()

    await ask(page, 'And in June?')
    await expect(page.getByTestId('answer-text')).toHaveCount(3)
    expect(backend.bodies('POST /ask')[0]).toMatchObject({
      session_id: [...backend.conversations.keys()][0],
      workspace_id: backend.workspaces[0].workspace_id,
    })
  })

  test('switching workspace starts a new conversation there', async ({ page }) => {
    const backend = await openApp(page, { seed: twoWorkspaces })
    await ask(page, COUNT)
    await expect(page.getByTestId('turn')).toHaveCount(1)
    await page.getByRole('combobox', { name: 'Workspace' }).click()
    await page.getByRole('option', { name: 'Network' }).click()
    await expect(page.getByTestId('turn')).toHaveCount(0)
    await ask(page, COUNT)
    await expect(page.getByTestId('answer-text')).toHaveCount(1)
    const [first, second] = backend.bodies('POST /ask')
    expect(second.workspace_id).toBe(backend.workspaces[1].workspace_id)
    expect(second.session_id).not.toBe(first.session_id)
  })

  test('the one on the screen survives a reload; a deleted one leaves the list', async ({ page }) => {
    const backend = await openApp(page)
    await ask(page, COUNT)
    await expect(page.getByTestId('answer-text')).toBeVisible()
    await page.reload()
    await expect(page.getByTestId('answer-text')).toHaveText('There are 550 orders in total.')
    await page.getByRole('navigation', { name: 'Conversations' }).getByRole('button', { name: /^Delete/ }).click()
    await page.getByRole('dialog').getByRole('button', { name: 'Delete' }).click()
    await expect.poll(() => backend.conversations.size).toBe(0)
    await expect(page.getByTestId('turn')).toHaveCount(0)
  })
})

test('the dark theme applies and is remembered', async ({ page }) => {
  await openApp(page)
  await page.getByRole('button', { name: 'Theme' }).click()
  await page.getByRole('menuitemradio', { name: 'Dark' }).click()
  await expect(page.locator('html')).toHaveClass(/dark/)
  await page.reload()
  await expect(page.locator('html')).toHaveClass(/dark/)
})

test('developer mode adds every model call and the whole trace to Details', async ({ page }) => {
  await openApp(page)
  await ask(page, COUNT)
  await page.getByRole('button', { name: 'Details' }).click()
  await expect(page.getByTestId('model-calls')).toHaveCount(0)
  await page.keyboard.press('Escape')
  await page.getByRole('switch', { name: 'Developer mode' }).click()
  await page.getByRole('button', { name: 'Details' }).click()
  await expect(page.getByTestId('model-call')).toHaveCount(2)
  await expect(page.getByTestId('model-calls-total')).toContainText('2,800')
  await expect(page.getByTestId('trace')).toContainText('"verified": false')
})
