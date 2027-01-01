import { defineConfig, devices } from '@playwright/test'

/** The built app in a real browser, under the content policy nginx serves, with the backend faked (e2e/fake-backend.ts). */
export default defineConfig({
  testDir: './e2e',
  fullyParallel: true,
  reporter: [['list']],
  use: { baseURL: 'http://localhost:4173', trace: 'retain-on-failure' },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: {
    command: 'npm run build && npm run preview',
    url: 'http://localhost:4173',
    reuseExistingServer: false, // one left running would serve an older build
    timeout: 180_000,
  },
})
