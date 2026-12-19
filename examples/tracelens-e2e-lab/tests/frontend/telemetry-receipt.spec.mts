import { expect, test } from '../../../../frontend/node_modules/@playwright/test/index.mjs'
import { existsSync, readFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const envPath = resolve(dirname(fileURLToPath(import.meta.url)), '../../.local/observability.env')
const env = existsSync(envPath)
  ? Object.fromEntries(readFileSync(envPath, 'utf8').split(/\r?\n/).filter(line => line.includes('='))
    .map(line => { const index = line.indexOf('='); return [line.slice(0, index), line.slice(index + 1)] })) as Record<string, string>
  : {}

test.skip(!env.TRACELENS_DEMO_PASSWORD, 'requires the isolated local telemetry project')

test('TraceLens discovers and queries persisted project-scoped OTLP signals', async ({ page }) => {
  test.setTimeout(90_000)
  await page.goto('/')
  await page.getByLabel('Organization slug').fill(env.LIVE_LAB_ORG_SLUG)
  await page.getByLabel('Email').fill(env.TRACELENS_DEMO_EMAIL)
  await page.getByLabel('Password').fill(env.TRACELENS_DEMO_PASSWORD)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('heading', { name: 'Overview' })).toBeVisible()
  await page.getByRole('button', { name: 'Observability' }).click()

  const service = page.getByLabel('Telemetry service')
  await expect(service.locator('option').filter({ hasText: 'orders-api' })).toHaveCount(1)
  await expect(service.locator('option').filter({ hasText: 'legacy-worker' })).toHaveCount(1)
  await expect(page.getByText(/Discovered orders-api: \d+ traces · \d+ metrics · \d+ logs/)).toBeVisible()
  await service.selectOption({ label: /orders-api/ })
  await page.getByRole('button', { name: 'Query telemetry sources' }).click()
  const otlp = page.locator('.tl-provider-card').filter({ has: page.getByText('otlp', { exact: true }) })
  await expect(otlp.getByText('connected with data', { exact: true })).toBeVisible()
  await expect(otlp.getByText(/\d+ traces · \d+ metrics · \d+ logs/)).toBeVisible()
  await expect(page.getByText(/orders-api · development/)).toBeVisible()
})
