import type { Page } from '@playwright/test'

import { FakeBackend } from './fake-backend'

/** Open the app on a fake backend, signed in and with one workspace, "Demo", unless the test says otherwise. */
export async function openApp(
  page: Page,
  { hash = '#/ask', signedIn = true, seed }: { hash?: string; signedIn?: boolean; seed?: (backend: FakeBackend) => void } = {},
): Promise<FakeBackend> {
  const backend = new FakeBackend()
  if (seed) seed(backend)
  else backend.addWorkspace('Demo')
  backend.signedIn = signedIn
  await backend.install(page)
  if (signedIn) {
    // Once per tab, so that signing out and reloading still shows the sign-in screen.
    await page.addInitScript(() => {
      if (window.sessionStorage.getItem('seeded')) return
      window.sessionStorage.setItem('seeded', '1')
      window.localStorage.setItem('statesync.signedIn', 'yes')
    })
  }
  await page.goto(`/${hash}`)
  return backend
}

export async function ask(page: Page, question: string): Promise<void> {
  const box = page.getByLabel('Ask a question')
  await box.fill(question)
  await box.press('Enter')
}
