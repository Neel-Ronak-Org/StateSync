import { expect, test, type Locator } from '@playwright/test'

import { openApp } from './helpers'

const DB_PASSWORD = 'hunter2-not-for-logs'
const PDF = { name: 'Returns policy.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.4 fake') }

async function fillDatabase(dialog: Locator) {
  await dialog.getByLabel('Name').fill('Shop replica')
  await dialog.getByLabel('Host').fill('db.example.com')
  await dialog.getByLabel('Database').fill('shop')
  await dialog.getByLabel('User').fill('reader')
  await dialog.getByLabel('Password').fill(DB_PASSWORD)
}

test.describe('databases', () => {
  test('connecting one sends the password once and keeps it nowhere', async ({ page }) => {
    const backend = await openApp(page, { hash: '#/library/databases', seed: () => undefined })
    await expect(page.getByRole('heading', { name: 'No databases yet' })).toBeVisible()
    await page.getByRole('button', { name: 'Add database' }).click()
    const dialog = page.getByRole('dialog', { name: 'Add database' })
    await expect(dialog.getByRole('button', { name: 'Connect' })).toBeDisabled()
    await fillDatabase(dialog)

    backend.refuse('POST /connections', 422, 'This login can change data. Use a login that can only read.')
    await dialog.getByRole('button', { name: 'Connect' }).click()
    await expect(dialog.getByRole('alert')).toContainText('Use a login that can only read')
    await dialog.getByRole('button', { name: 'Connect' }).click()
    await expect(dialog).toHaveCount(0)

    const item = page.getByTestId('connection-item')
    await expect(item).toContainText('reader@db.example.com:5432/shop')
    await expect(item).toContainText('Ready')
    expect(backend.bodies('POST /connections')[1]).toEqual({
      name: 'Shop replica', host: 'db.example.com', port: 5432, dbname: 'shop', username: 'reader', password: DB_PASSWORD, sslmode: 'prefer',
    })
    expect(await page.content()).not.toContain(DB_PASSWORD)
    expect(await page.evaluate(() => JSON.stringify([{ ...localStorage }, { ...sessionStorage }]))).not.toContain(DB_PASSWORD)
  })

  test('a login that reads several schemas asks which one', async ({ page }) => {
    const backend = await openApp(page, { hash: '#/library/databases', seed: (b) => void b.addConnection('Warehouse', { schema_name: null }) })
    backend.schemas = ['marketing', 'sales']
    const item = page.getByTestId('connection-item')
    await expect(item).toContainText('use Test again to list the schemas')
    await item.getByRole('button', { name: 'Test again' }).click()
    await item.getByRole('combobox', { name: 'Schema for Warehouse' }).click()
    await page.getByRole('option', { name: 'sales' }).click()
    await expect(item).toContainText('Schema sales')
  })

  test('one in use cannot be deleted, and the dialog says why', async ({ page }) => {
    const backend = await openApp(page, { hash: '#/library/databases', seed: (b) => void b.addWorkspace('Shop') })
    const item = page.getByTestId('connection-item')
    await expect(item).toContainText('Used by 1 workspace')
    await item.getByRole('button', { name: /^Delete connection/ }).click()
    const dialog = page.getByRole('dialog', { name: 'Delete connection' })
    backend.refuse(`DELETE /connections/${backend.connections[0].connection_id}`, 422, '1 workspace uses this connection. Delete it first.')
    await dialog.getByRole('button', { name: 'Delete', exact: true }).click()
    await expect(dialog.getByRole('alert')).toContainText('1 workspace uses this connection')
    await dialog.getByRole('button', { name: 'Delete', exact: true }).click()
    await expect(page.getByRole('heading', { name: 'No databases yet' })).toBeVisible()
  })
})

test.describe('documents', () => {
  test('a folder is created, renamed and deleted', async ({ page }) => {
    const backend = await openApp(page, { hash: '#/library' })
    await page.getByRole('button', { name: 'New folder' }).first().click()
    await page.getByRole('dialog', { name: 'New folder' }).getByLabel('Name').fill('Policies')
    await page.getByRole('button', { name: 'Create' }).click()
    const folder = page.getByTestId('folder-item')
    await expect(folder).toContainText('Policies')

    await page.getByRole('button', { name: 'Folder actions' }).click()
    await page.getByRole('menuitem', { name: 'Rename folder' }).click()
    await page.getByRole('dialog', { name: 'Rename folder' }).getByLabel('Name').fill('Handbooks')
    await page.getByRole('button', { name: 'Save' }).click()
    await expect(folder).toContainText('Handbooks')

    await page.getByRole('button', { name: 'Folder actions' }).click()
    await page.getByRole('menuitem', { name: 'Delete folder' }).click()
    await page.getByRole('dialog', { name: 'Delete folder' }).getByRole('button', { name: 'Delete' }).click()
    await expect(page.getByRole('heading', { name: 'No folders yet' })).toBeVisible()
    expect(backend.folders).toEqual([])
  })

  test('an upload shows as Processing, then Ready once it has been read', async ({ page }) => {
    const backend = await openApp(page, { hash: '#/library', seed: (b) => void b.addFolder('Policies') })
    await page.getByTestId('upload-input').setInputFiles(PDF)
    const document = page.getByTestId('library-document')
    await expect(document).toHaveAttribute('data-status', 'processing')
    backend.documents[0].status = 'ready'
    await expect(document).toHaveAttribute('data-status', 'ready', { timeout: 10_000 })
    const upload = backend.sent.find((s) => s.request.startsWith('POST /folders/'))
    expect(upload?.headers).toMatchObject({ 'content-type': 'application/pdf', 'x-filename': 'Returns%20policy.pdf' })
  })

  test('says why a document failed, and deletes it after asking', async ({ page }) => {
    await openApp(page, {
      hash: '#/library',
      seed: (b) => {
        const folder = b.addFolder('Policies')
        b.addDocument(folder, 'notes.txt')
        b.addDocument(folder, 'scan.pdf', { status: 'failed', error: 'The PDF has no text to read.' })
      },
    })
    await expect(page.getByTestId('library-document').filter({ hasText: 'scan.pdf' })).toContainText('The PDF has no text to read.')
    await page.getByRole('button', { name: 'Delete document scan' }).click()
    await page.getByRole('dialog', { name: 'Delete document' }).getByRole('button', { name: 'Delete' }).click()
    await expect(page.getByTestId('library-document')).toHaveCount(1)
  })

  test('files of the wrong kind or size are refused before they are sent; the rest still go', async ({ page }) => {
    const backend = await openApp(page, { hash: '#/library', seed: (b) => void b.addFolder('Policies') })
    await page.getByTestId('upload-input').setInputFiles([
      { name: 'setup.exe', mimeType: 'application/octet-stream', buffer: Buffer.from('MZ') },
      { name: 'huge.pdf', mimeType: 'application/pdf', buffer: Buffer.alloc(20 * 1024 * 1024 + 1) },
      { name: 'faq.md', mimeType: 'application/octet-stream', buffer: Buffer.from('# FAQ') },
    ])
    await expect(page.getByText('setup.exe: only PDF, text and Markdown files are supported.')).toBeVisible()
    await expect(page.getByText('huge.pdf is larger than 20 MB.')).toBeVisible()
    await expect(page.getByTestId('library-document')).toHaveText(/faq\.md/)
    expect(backend.sent.filter((s) => s.request.startsWith('POST /folders/')).map((s) => s.headers['content-type'])).toEqual(['text/markdown'])
  })
})
