import { defineConfig, devices } from '@playwright/test'

const apiOrigin = process.env.E2E_API_ORIGIN ?? 'http://127.0.0.1:8001'
const webOrigin = process.env.E2E_WEB_ORIGIN ?? 'http://localhost:4173'

export default defineConfig({
  testDir: './e2e',
  fullyParallel: false,
  retries: 0,
  reporter: 'list',
  use: { ...devices['Desktop Chrome'], baseURL: webOrigin, trace: 'retain-on-failure' },
  webServer: [
    { command: '.venv-linux/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8001',
      cwd: '..', url: `${apiOrigin}/api/v1/health`, reuseExistingServer: !process.env.CI, timeout: 30_000,
      env: { CORS_ORIGINS: 'http://localhost:4173' } },
    { command: 'npm run build && npm run preview -- --host 0.0.0.0 --port 4173', url: webOrigin,
      reuseExistingServer: !process.env.CI, timeout: 30_000,
      env: { VITE_API_BASE_URL: 'http://localhost:8001' } },
  ],
})
