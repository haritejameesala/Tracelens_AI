import { defineConfig, devices } from '../../../../frontend/node_modules/@playwright/test/index.mjs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const labFrontendDir = dirname(fileURLToPath(import.meta.url))
const labRoot = resolve(labFrontendDir, '../..')
const repoRoot = resolve(labFrontendDir, '../../../..')
const apiOrigin = process.env.E2E_API_ORIGIN ?? 'http://127.0.0.1:8001'
const webPort = process.env.E2E_WEB_PORT ?? '4173'
const webOrigin = process.env.E2E_WEB_ORIGIN ?? `http://localhost:${webPort}`

export default defineConfig({
  testDir: '.',
  fullyParallel: false,
  retries: 0,
  reporter: 'list',
  use: { ...devices['Desktop Chrome'], baseURL: webOrigin, trace: 'retain-on-failure' },
  webServer: [
    { command: '.venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8001',
      cwd: labRoot, url: `${apiOrigin}/api/v1/health`, reuseExistingServer: !process.env.CI, timeout: 30_000,
      env: { PYTHONPATH: repoRoot,
        DATABASE_URL: process.env.LAB_DATABASE_URL ?? 'postgresql+psycopg://lab:local-lab-only@127.0.0.1:55433/lab',
        CORS_ORIGINS: 'http://localhost:4173' } },
    { command: `npm --prefix frontend run build && npm --prefix frontend run preview -- --host 0.0.0.0 --port ${webPort}`,
      cwd: repoRoot, url: webOrigin, reuseExistingServer: !process.env.CI, timeout: 30_000,
      env: { VITE_API_BASE_URL: apiOrigin, CORS_ORIGINS: webOrigin } },
  ],
})
