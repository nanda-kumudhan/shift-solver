import { expect, test, type Page } from '@playwright/test'
import { readFileSync, writeFileSync } from 'node:fs'
import type { Period, Version, RecoveryVersion } from '../src/api/client'

const browserErrors = new WeakMap<Page, string[]>()
test.afterEach(({ page }) => expect(browserErrors.get(page)).toEqual([]))
const apiURL = process.env.SHIFT_SOLVER_WEB_URL! + '/api'
const evidencePath = process.env.SHIFT_SOLVER_RELEASE_EVIDENCE!
test.beforeEach(async ({ page }) => {
  const errors: string[] = []
  browserErrors.set(page, errors)
  page.on('pageerror', (error) => errors.push(error.message))
  page.on('console', (message) => {
    if (message.type() === 'error') errors.push(message.text())
  })
  await page.goto('/')
  await expect(page.getByText('API ready', { exact: true })).toBeVisible()
})
async function create(
  page: Page,
  preset: 'empty' | 'chain' | 'shortage' = 'empty',
): Promise<Period> {
  await page.getByRole('button', { name: 'New period' }).click()
  const dialog = page.getByRole('dialog', { name: 'Create planning period' })
  await dialog.getByLabel('Starting inputs').selectOption(preset)
  await dialog.getByLabel('Period name').fill(`Browser facilities ${preset}`)
  const response = page.waitForResponse(
    (r) => r.url().endsWith('/planning-periods') && r.request().method() === 'POST',
  )
  await dialog.getByRole('button', { name: 'Create planning period', exact: true }).click()
  const saved = (await (await response).json()) as Period
  await expect(dialog).not.toBeVisible()
  await expect(page.getByRole('heading', { name: saved.name })).toBeVisible()
  return saved
}
async function generate(page: Page, seconds = '10'): Promise<Version> {
  await page.getByRole('link', { name: 'Schedule', exact: true }).click()
  await page.getByRole('button', { name: 'Generate schedule', exact: true }).click()
  await page.getByLabel('Solve budget (seconds)').fill(seconds)
  const response = page.waitForResponse(
    (r) => r.url().endsWith('/schedule-proposals') && r.request().method() === 'POST',
  )
  await page.getByRole('button', { name: 'Generate proposal', exact: true }).click()
  const version = (await (await response).json()) as Version
  await expect(
    page.getByRole('heading', { name: `Version ${version.number}`, exact: true }),
  ).toBeVisible()
  await expect(page.getByText('Unapproved proposal', { exact: true })).toBeVisible()
  return version
}
async function approve(page: Page) {
  await page.getByRole('button', { name: 'Review approval', exact: true }).click()
  const dialog = page.getByRole('dialog', { name: /Approve schedule version/ })
  await expect(dialog).toBeVisible()
  await dialog.getByRole('button', { name: 'Confirm approval', exact: true }).focus()
  await page.keyboard.press('Enter')
  await expect(dialog).not.toBeVisible()
  await expect(page.getByText('Active approved schedule', { exact: true })).toBeVisible()
}
async function recover(page: Page, worker: string, mode = 'partial'): Promise<RecoveryVersion> {
  await page.getByRole('button', { name: 'Report absence', exact: true }).click()
  const dialog = page.getByRole('dialog', { name: 'Report absence or reduced availability' })
  await dialog
    .getByRole('combobox', { name: 'Affected worker 1', exact: true })
    .selectOption(worker)
  await dialog.getByRole('combobox', { name: 'Disruption type 1', exact: true }).selectOption(mode)
  if (mode === 'partial') {
    await dialog.getByLabel('Absence 1 start (UTC)', { exact: true }).fill('2026-12-07T09:00')
    await dialog.getByLabel('Absence 1 end (UTC)', { exact: true }).fill('2026-12-07T12:00')
  }
  const response = page.waitForResponse(
    (r) => r.url().endsWith('/recovery-proposals') && r.request().method() === 'POST',
  )
  await dialog.getByRole('button', { name: 'Generate recovery proposal', exact: true }).click()
  const version = (await (await response).json()) as RecoveryVersion
  await expect(dialog).not.toBeVisible()
  await expect(
    page.getByRole('heading', { name: 'Recovery comparison', exact: true }),
  ).toBeVisible()
  return version
}
async function active(page: Page, id: string): Promise<Version> {
  const response = await page.request.get(`${apiURL}/planning-periods/${id}/active-schedule`)
  expect(response.ok()).toBe(true)
  return response.json()
}

test('container workflow uses the real solver and preserves approval history', async ({ page }) => {
  const period = await create(page, 'chain')
  const original = await generate(page)
  expect(original.result.coverage?.filled_positions).toBe(50)
  expect(original.result.status).toBe('optimal')
  await approve(page)
  const occupied = new Set(
    original.result
      .assignments!.filter((a) => a.shift_id.startsWith('mon-am-'))
      .map((a) => a.worker_id),
  )
  const spare = original.problem.workers.findIndex((w) => !occupied.has(w.id))
  const absent = spare >= 3 ? 'cleaner-1' : 'cleaner-6'
  const revised = await recover(page, absent)
  expect(revised.result.coverage.filled_positions).toBe(50)
  expect(revised.result.changes.displaced.length).toBeGreaterThanOrEqual(2)
  expect(revised.result.coverage_proven_optimal).toBe(true)
  expect(revised.result.retention_proven_optimal).toBe(true)
  expect((await active(page, period.id)).id).toBe(original.id)
  await page.getByRole('heading', { name: 'Recovery comparison' }).scrollIntoViewIfNeeded()
  await page.screenshot({ path: evidencePath + '.png', fullPage: true })
  await approve(page)
  expect((await active(page, period.id)).id).toBe(revised.id)
  const historical = (await (
    await page.request.get(`${apiURL}/schedule-versions/${original.id}`)
  ).json()) as Version
  expect(historical.problem).toEqual(original.problem)
  expect(historical.result).toEqual(original.result)
  await page.goto(`/periods/${period.id}/schedule?version=${original.id}`)
  await page.reload()
  await expect(page.getByText('Historical approved schedule')).toBeVisible()
  const schema = await (await page.request.get(`${apiURL}/openapi.json`)).json()
  expect(schema.info.version).toBe('0.1.0')
  expect(schema.servers).toContainEqual({ url: '/api' })
  const docsSchema = page.waitForResponse((r) => r.url().endsWith('/api/openapi.json'))
  await page.goto('/api/docs')
  expect((await docsSchema).ok()).toBe(true)
  await expect(page.locator('.swagger-ui .info .title')).toContainText('ShiftSolver')
  await expect(page.locator('.opblock-summary-path').first()).toBeVisible()
  writeFileSync(
    evidencePath,
    JSON.stringify({ period, original, revised, absent, unexpected_browser_errors: [] }, null, 2) +
      '\n',
  )
})

test('container restart keeps schedules and direct routes accessible', async ({ page }) => {
  const state = JSON.parse(readFileSync(evidencePath, 'utf8')) as {
    period: Period
    original: Version
    revised: RecoveryVersion
  }
  expect((await active(page, state.period.id)).id).toBe(state.revised.id)
  const historical = (await (
    await page.request.get(`${apiURL}/schedule-versions/${state.original.id}`)
  ).json()) as Version
  expect(historical.result).toEqual(state.original.result)
  expect(historical.problem).toEqual(state.original.problem)
  await page.goto(`/periods/${state.period.id}/history`)
  await page.reload()
  await expect(page.getByText('historical', { exact: true })).toBeVisible()
  await page.goto(`/periods/${state.period.id}/schedule?version=${state.revised.id}`)
  await page.reload()
  await expect(page.getByText('Active approved schedule', { exact: true })).toBeVisible()
  writeFileSync(
    evidencePath,
    JSON.stringify(
      { ...state, persisted_after_container_recreation: true, direct_routes_refreshed: true },
      null,
      2,
    ) + '\n',
  )
})
