import { expect, test, type Page } from '@playwright/test'

import type { FakeBackend } from './fake-backend'
import { ask, openApp } from './helpers'

/** Open the only workspace on one of its tabs. */
async function openTab(page: Page, tab: string, seed?: (b: FakeBackend) => void) {
  const backend = await openApp(page, { hash: '#/workspaces', seed: seed ?? ((b) => void b.addWorkspace('Shop')) })
  await page.getByTestId('workspace-card').click()
  await page.getByRole('tab', { name: tab }).click()
  return backend
}

const row = (page: Page, column: string) => page.locator(`[data-testid="note-row"][data-column="${column}"]`)

test.describe('the list', () => {
  test('explains itself when empty, and Ask says to make a workspace first', async ({ page }) => {
    await openApp(page, { seed: () => undefined })
    await expect(page.getByText('a question is asked about its database and its documents')).toBeVisible()
    await page.getByRole('button', { name: 'Workspaces', exact: true }).click()
    await expect(page).toHaveURL(/#\/workspaces$/)
    await expect(page.getByRole('heading', { name: 'No workspaces yet' })).toBeVisible()
  })

  test('creates one on a connected database that has a schema', async ({ page }) => {
    const backend = await openApp(page, {
      hash: '#/workspaces',
      seed: (b) => {
        b.addConnection('Half set up', { schema_name: null })
        b.addConnection('Shop replica')
      },
    })
    await page.getByRole('button', { name: 'New workspace' }).click()
    const dialog = page.getByRole('dialog', { name: 'New workspace' })
    await expect(dialog.getByRole('button', { name: 'Create' })).toBeDisabled()
    await dialog.getByLabel('Name').fill('Furniture shop')
    await dialog.getByRole('combobox', { name: 'Database' }).click()
    await expect(page.getByRole('option')).toHaveText(['Shop replica'])
    await page.getByRole('option').click()
    await dialog.getByLabel('About your business').fill('We sell furniture.')

    backend.refuse('POST /workspaces', 422, 'There are already 24 workspaces; the limit is 24.')
    await dialog.getByRole('button', { name: 'Create' }).click()
    await expect(dialog.getByRole('alert')).toContainText('the limit is 24')
    await dialog.getByRole('button', { name: 'Create' }).click()

    await expect(page.getByRole('heading', { name: 'Furniture shop', exact: true })).toBeVisible()
    await expect(page.getByTestId('setup-step').first()).toContainText('Shop replica')
    expect(backend.bodies('POST /workspaces')[1]).toEqual({
      name: 'Furniture shop', connection_id: backend.connections[1].connection_id, business_context: 'We sell furniture.',
    })
  })

  test('an address of a workspace that is gone offers the way back', async ({ page }) => {
    await openApp(page, { hash: '#/workspaces/ws-404' })
    await expect(page.getByText('This workspace does not exist')).toBeVisible()
    await page.getByRole('button', { name: 'All workspaces' }).click()
    await expect(page).toHaveURL(/#\/workspaces$/)
  })
})

test.describe('setting one up', () => {
  test('drafts notes with AI, which the owner edits and approves', async ({ page }) => {
    const backend = await openTab(page, 'Knowledge')
    await page.getByRole('button', { name: 'Draft with AI' }).click()
    await expect(page.getByTestId('draft-progress')).toBeVisible()
    await expect(row(page, 'order_status').getByTestId('source-badge')).toHaveText('AI draft')
    await expect(row(page, 'order_status')).toContainText('delivered')

    await page.getByLabel('Description of orders.order_status').fill('Where the order is in its life.')
    await expect(page.getByRole('button', { name: 'Approve' })).toBeDisabled()
    await page.getByRole('button', { name: 'Save changes' }).click()
    await expect(row(page, 'order_status').getByTestId('source-badge')).toHaveText('Yours')
    const path = `/workspaces/${backend.workspaces[0].workspace_id}/notes`
    expect(backend.bodies(`PUT ${path}`)).toEqual([
      { items: [{ table_name: 'orders', column_name: 'order_status', description: 'Where the order is in its life.' }] },
    ])
    await page.getByRole('button', { name: 'Approve' }).click()
    await expect(row(page, 'order_status')).toHaveAttribute('data-approved', 'true')
  })

  test('business terms can be added and removed', async ({ page }) => {
    const backend = await openTab(page, 'Knowledge')
    await page.getByRole('button', { name: 'Draft with AI' }).click()
    await expect(page.getByTestId('definition-row')).toHaveCount(1)
    await page.getByLabel('Term').fill('GMV')
    await page.getByLabel('Definition', { exact: true }).fill('Price plus freight.')
    await page.getByRole('button', { name: 'Add definition' }).click()
    await expect(page.getByTestId('definition-row')).toHaveCount(2)
    await page.getByRole('button', { name: 'Delete definition Revenue' }).click()
    await expect(page.getByTestId('definition-row')).toHaveCount(1)
    expect(backend.definitions.map((d) => d.term)).toEqual(['GMV'])
  })

  test('the business description is saved', async ({ page }) => {
    const backend = await openTab(page, 'Business')
    await page.getByLabel('About your business').fill('We sell furniture.')
    await page.getByRole('button', { name: 'Save', exact: true }).click()
    await expect.poll(() => backend.workspaces[0].business_context).toBe('We sell furniture.')
  })

  test('approved answers are listed with their SQL, and one can be removed', async ({ page }) => {
    const backend = await openTab(page, 'Approved', (b) => {
      b.addWorkspace('Shop')
      b.examples = [
        { example_id: 'ex-1', question: 'How many orders?', sql_text: 'SELECT count(*) FROM orders' },
        { example_id: 'ex-2', question: 'Revenue by month?', sql_text: 'SELECT 1' },
      ]
    })
    await expect(page.getByTestId('approved-answer').first()).toContainText('SELECT count(*) FROM orders')
    await page.getByRole('button', { name: 'Remove approved answer Revenue by month?' }).click()
    await expect(page.getByTestId('approved-answer')).toHaveCount(1)
    expect(backend.examples.map((e) => e.question)).toEqual(['How many orders?'])
  })

  test('the folders it may search are chosen and saved', async ({ page }) => {
    const backend = await openTab(page, 'Documents', (b) => {
      b.addWorkspace('Shop')
      const policies = b.addFolder('Policies')
      b.addDocument(policies, 'manual.pdf')
      b.addDocument(policies, 'busy.pdf', { status: 'processing' })
      b.addFolder('Manuals')
    })
    const policies = page.getByTestId('workspace-folder').filter({ hasText: 'Policies' })
    await expect(policies).toContainText('1 ready')
    await policies.getByRole('checkbox').check()
    await page.getByRole('button', { name: 'Save', exact: true }).click()
    await expect.poll(() => backend.chosenFolders).toEqual([backend.folders[0].folder_id])
    await page.reload()
    await page.getByRole('tab', { name: 'Documents' }).click()
    await expect(policies.getByRole('checkbox')).toBeChecked()
  })

  test('the schema is drawn with its links', async ({ page }) => {
    await openTab(page, 'Schema')
    await expect(page.getByText('2 tables, 5 columns and 1 link between them.')).toBeVisible()
  })
})

test('"Ask in this workspace" goes to Ask with it chosen, and the choice is remembered', async ({ page }) => {
  const backend = await openApp(page, {
    hash: '#/workspaces',
    seed: (b) => {
      b.addWorkspace('Shop')
      b.addWorkspace('Network')
    },
  })
  await page.getByTestId('workspace-card').filter({ hasText: 'Network' }).click()
  await page.getByRole('button', { name: 'Ask in this workspace' }).click()
  await expect(page).toHaveURL(/#\/ask$/)
  await page.reload()
  await expect(page.getByRole('combobox', { name: 'Workspace' })).toContainText('Network')
  await ask(page, 'How many orders are there?')
  await expect(page.getByTestId('answer-text')).toBeVisible()
  expect(backend.bodies('POST /ask')[0].workspace_id).toBe(backend.workspaces[1].workspace_id)
})

test('deleting one asks first, then Ask moves to another', async ({ page }) => {
  const backend = await openApp(page, {
    hash: '#/workspaces',
    seed: (b) => {
      b.addWorkspace('Old shop')
      b.addWorkspace('Network')
    },
  })
  await page.getByTestId('workspace-card').filter({ hasText: 'Old shop' }).click()
  await page.getByRole('button', { name: 'Workspace actions' }).click()
  await page.getByRole('menuitem', { name: 'Delete workspace' }).click()
  await expect(page.getByRole('dialog')).toContainText('Old shop')
  await page.getByRole('dialog').getByRole('button', { name: 'Delete' }).click()
  await expect(page.getByTestId('workspace-card')).toHaveCount(1)
  expect(backend.workspaces.map((w) => w.name)).toEqual(['Network'])
  await page.getByRole('button', { name: 'Ask', exact: true }).click()
  await expect(page.getByRole('combobox', { name: 'Workspace' })).toContainText('Network')
})

test('the list and the notes fit a phone without sideways scrolling', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 })
  const overflow = () =>
    page.evaluate(() => {
      const scrolls = (el: Element) => el === document.documentElement || /(auto|scroll)/.test(getComputedStyle(el).overflowX)
      return Math.max(...[...document.querySelectorAll('*')].filter(scrolls).map((el) => el.scrollWidth - el.clientWidth))
    })
  await openApp(page, { hash: '#/workspaces', seed: (b) => void b.addWorkspace('A rather long workspace name') })
  await expect(page.getByTestId('workspace-card')).toBeVisible()
  expect(await overflow()).toBeLessThanOrEqual(0)
  await page.getByTestId('workspace-card').click()
  await page.getByRole('tab', { name: 'Knowledge' }).click()
  await page.getByRole('button', { name: 'Draft with AI' }).click()
  await expect(row(page, 'order_status')).toBeVisible()
  expect(await overflow()).toBeLessThanOrEqual(0)
})
