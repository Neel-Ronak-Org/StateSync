import { readFileSync } from 'node:fs'
import path from 'node:path'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { defineConfig } from 'vite'

/** The content policy nginx serves, so the browser tests run under the same one. */
const policy = /Content-Security-Policy "([^"]+)"/.exec(readFileSync('nginx.conf', 'utf8'))![1]

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { '@': path.resolve(__dirname, './src') } },
  server: { proxy: { '/api': process.env.STATESYNC_URL ?? 'http://localhost:3000' } }, // the running stack
  preview: { headers: { 'Content-Security-Policy': policy } },
})
