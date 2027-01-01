import path from 'node:path'
import { defineConfig } from 'vitest/config'

// Unit tests for everything that needs no page (src/**/*.test.ts). The browser tests are Playwright's (e2e/).
export default defineConfig({
  resolve: {
    alias: { '@': path.resolve(__dirname, './src') },
  },
  test: {
    include: ['src/**/*.test.ts'],
    environment: 'node',
  },
})
