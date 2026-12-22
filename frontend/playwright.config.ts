import { defineConfig } from '@playwright/test'
import { resolve } from 'node:path'

const root = resolve(import.meta.dirname, '..')
const port = 8767
const testData = resolve(root, '.local', 'e2e-' + process.pid)

export default defineConfig({
  testDir: '../tests',
  testMatch: '**/*.spec.ts',
  timeout: process.env.READTOPIA_LIVE_TEST === '1' ? 150_000 : 90_000,
  outputDir: '../test-results',
  workers: 1,
  metadata: { testData },
  use: {
    baseURL: 'http://127.0.0.1:' + port,
    channel: process.env.READTOPIA_E2E_CHANNEL ?? (process.platform === 'win32' ? 'msedge' : undefined),
    viewport: { width: 1440, height: 960 },
  },
  webServer: {
    command: (process.platform === 'win32' ? '.venv\\Scripts\\python.exe' : '.venv/bin/python') + ' -m backend.app.main',
    cwd: root,
    env: {
      READTOPIA_PORT: String(port),
      READTOPIA_DATA: testData,
      READTOPIA_OLLAMA: process.env.READTOPIA_LIVE_TEST === '1' ? 'http://127.0.0.1:11434' : 'http://127.0.0.1:11439',
    },
    port,
    reuseExistingServer: false,
  },
})
