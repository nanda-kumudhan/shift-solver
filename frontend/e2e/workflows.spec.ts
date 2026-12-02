import { expect, test, type Page } from '@playwright/test'
import { mkdirSync, writeFileSync } from 'node:fs'
import { resolve } from 'node:path'
import type { Period, Version, RecoveryVersion } from '../src/api/client'

const evidence: unknown[] = []
const evidenceDirectory = resolve(process.env.SHIFT_SOLVER_BROWSER_EVIDENCE_DIR || '../docs')
const screenshots = resolve(evidenceDirectory, 'screenshots')
const apiURL = process.env.SHIFT_SOLVER_HTTP_URL!
const browserErrors = new WeakMap<Page, string[]>()
const expectedHttpErrors = new WeakMap<Page, Set<number>>()
test.afterEach(({ page }) =>
  expect(browserErrors.get(page), 'unexpected browser errors').toEqual([]),
)
test.afterAll(() => {
  mkdirSync(evidenceDirectory, { recursive: true })
  writeFileSync(
    resolve(evidenceDirectory, 'ss005-browser-results.json'),
    JSON.stringify({ recorded_at: new Date().toISOString(), workflows: evidence }, null, 2) + '\n',
  )
})
test.beforeEach(async ({ page }) => {
  const errors: string[] = []
  browserErrors.set(page, errors)
  expectedHttpErrors.set(page, new Set())
  page.on('pageerror', (error) => errors.push(error.message))
  page.on('console', (message) => {
    const status = /server responded with a status of (\d+)/.exec(message.text())
    // Only the negative test that triggers a particular HTTP failure allows it.
    if (
      message.type() === 'error' &&
      !(status && expectedHttpErrors.get(page)?.has(Number(status[1])))
    )
      errors.push(message.text())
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
async function screenshot(page: Page, name: string) {
  mkdirSync(screenshots, { recursive: true })
  if (name === 'recovery') {
    await page
      .locator('section')
      .filter({ has: page.getByRole('heading', { name: 'Recovery comparison' }) })
      .screenshot({ path: resolve(screenshots, name + '.png') })
  } else if (name === 'schedule') {
    const viewport = page.viewportSize()!
    await page.setViewportSize({ width: 1440, height: 1400 })
    await page.screenshot({ path: resolve(screenshots, name + '.png') })
    await page.setViewportSize(viewport)
  } else {
    await page.screenshot({
      path: resolve(screenshots, name + '.png'),
      fullPage: name === 'workers',
    })
  }
}

test('manage inputs, approve schedules, recover and inspect persisted historical snapshots', async ({
  page,
}) => {
  const period = await create(page)
  await page.getByRole('link', { name: 'Workers', exact: true }).click()
  await expect(page.getByText('No workers yet.', { exact: false })).toBeVisible()
  for (const id of ['cleaner-alpha', 'cleaner-beta']) {
    await page.getByRole('button', { name: 'Add worker', exact: true }).click()
    const dialog = page.getByRole('dialog', { name: 'Add worker', exact: true })
    await dialog.getByLabel('Worker identifier').fill(id)
    await dialog.getByLabel('Skills (comma-separated)', { exact: true }).fill('floor')
    await dialog.getByLabel('Maximum working minutes for this period').fill('480')
    await dialog.getByLabel('Availability 1 start (UTC)').fill('2026-12-07T08:00')
    await dialog.getByLabel('Availability 1 end (UTC)').fill('2026-12-08T08:00')
    await dialog.getByRole('button', { name: 'Add availability interval' }).click()
    await dialog.getByLabel('Availability 2 start (UTC)').fill('2026-12-09T08:00')
    await dialog.getByLabel('Availability 2 end (UTC)').fill('2026-12-09T17:00')
    await dialog.getByRole('button', { name: 'Save worker' }).click()
    await expect(dialog).not.toBeVisible()
  }
  await page.getByRole('button', { name: 'Add worker', exact: true }).click()
  await page.getByLabel('Worker identifier').fill('cleaner-alpha')
  await page.getByRole('button', { name: 'Save worker' }).click()
  await expect(page.getByRole('alert')).toContainText('already in use')
  await page.getByRole('button', { name: 'Cancel', exact: true }).click()
  await page.getByRole('link', { name: 'Shifts', exact: true }).click()
  for (const [id, start, end] of [
    ['morning-floor', '2026-12-07T09:00', '2026-12-07T12:00'],
    ['overnight-floor', '2026-12-07T23:00', '2026-12-08T02:00'],
  ]) {
    await page.getByRole('button', { name: 'Add shift', exact: true }).click()
    const dialog = page.getByRole('dialog', { name: 'Add shift', exact: true })
    await dialog.getByLabel('Shift identifier').fill(id)
    await dialog.getByLabel('Start (UTC)', { exact: true }).fill(start)
    await dialog.getByLabel('End (UTC)', { exact: true }).fill('2026-12-07T08:00')
    await dialog.getByRole('button', { name: 'Save shift' }).click()
    await expect(dialog.getByRole('alert')).toContainText('end must be after')
    await dialog.getByLabel('End (UTC)', { exact: true }).fill(end)
    await dialog.getByLabel('Required skills (comma-separated)').fill('floor')
    await dialog.getByRole('button', { name: 'Save shift' }).click()
    await expect(dialog).not.toBeVisible()
  }
  const original = await generate(page)
  expect(original.result.coverage?.filled_positions).toBe(2)
  expect(original.problem.shifts[0].start).toBe('2026-12-07T09:00:00Z')
  await expect(page.getByText('23:00–24:00', { exact: true })).toBeVisible()
  await expect(page.getByText('00:00–02:00', { exact: true })).toBeVisible()
  await expect(page.getByText('Continues next day')).toBeVisible()
  await approve(page)
  const absent = original.result.assignments!.find((a) => a.shift_id === 'morning-floor')!.worker_id
  const revised = await recover(page, absent)
  expect(revised.result.coverage.filled_positions).toBe(2)
  expect(revised.result.changes.directly_lost).toHaveLength(1)
  expect(revised.result.changes.removed).toHaveLength(1)
  expect(revised.result.changes.added).toHaveLength(1)
  expect((await active(page, period.id)).id).toBe(original.id)
  await approve(page)
  expect((await active(page, period.id)).id).toBe(revised.id)
  await page.getByRole('link', { name: 'History', exact: true }).click()
  await expect(page.getByText('historical', { exact: true })).toBeVisible()
  await page.getByRole('rowheader').getByRole('link', { name: 'Version 1', exact: true }).click()
  await page.getByRole('button', { name: 'Assignment table' }).click()
  await expect(
    page.getByRole('table', { name: 'Assignments from version 1 snapshot' }),
  ).toContainText(absent)
  await page.reload()
  await expect(page.getByText('Historical approved schedule')).toBeVisible()
  const historical = (await (
    await page.request.get(`${apiURL}/schedule-versions/${original.id}`)
  ).json()) as Version
  expect(historical.problem).toEqual(original.problem)
  expect(historical.result.assignments).toEqual(original.result.assignments)
  // Rename current inputs; the old version must continue showing the original identifier.
  await page.getByRole('link', { name: 'Workers', exact: true }).click()
  await page.getByRole('button', { name: 'Edit cleaner-alpha', exact: true }).click()
  await page.getByLabel('Worker identifier').fill('cleaner-renamed')
  await page.getByRole('button', { name: 'Save worker' }).click()
  await expect(page.getByRole('dialog')).not.toBeVisible()
  await page.goto(`/periods/${period.id}/schedule?version=${original.id}`)
  await page.getByRole('button', { name: 'Assignment table' }).click()
  const table = page.getByRole('table', { name: 'Assignments from version 1 snapshot' })
  await expect(table).not.toContainText('cleaner-renamed')
  await page.getByRole('link', { name: 'Workers', exact: true }).click()
  await page.getByRole('button', { name: 'Remove cleaner-renamed', exact: true }).click()
  await page.getByRole('button', { name: 'Confirm removal', exact: true }).click()
  await expect(page.getByRole('dialog')).not.toBeVisible()
  await expect(
    page.getByRole('rowheader', { name: 'cleaner-renamed', exact: true }),
  ).not.toBeVisible()
  await page.getByRole('link', { name: 'Shifts', exact: true }).click()
  await page.getByRole('button', { name: 'Remove overnight-floor', exact: true }).click()
  await page.getByRole('button', { name: 'Confirm removal', exact: true }).click()
  await expect(page.getByRole('dialog')).not.toBeVisible()
  await page.getByRole('button', { name: 'Edit morning-floor', exact: true }).click()
  await expect(page.getByRole('dialog', { name: 'Edit shift', exact: true })).toBeVisible()
  await page.goBack()
  await expect(page.getByRole('heading', { name: 'Workers', exact: true })).toBeVisible()
  await expect(page.getByRole('dialog')).not.toBeVisible()
  const afterRemoval = (await (
    await page.request.get(`${apiURL}/schedule-versions/${original.id}`)
  ).json()) as Version
  expect(afterRemoval.problem).toEqual(original.problem)
  expect(afterRemoval.result.assignments).toEqual(original.result.assignments)
  evidence.push({
    scenario: 'browser input management and recovery',
    original,
    revised,
    historical_inputs_unchanged: true,
    active_before_approval: original.id,
    active_after_approval: revised.id,
  })
})

test('facilities chain preserves coverage with several reassignments and renders real screenshots', async ({
  page,
}) => {
  const period = await create(page, 'chain')
  const original = await generate(page)
  expect(original.result.coverage?.filled_positions).toBe(50)
  await approve(page)
  const calendar = page.getByRole('region', { name: 'Weekly schedule', exact: true })
  await expect(calendar.getByRole('row')).toHaveCount(7)
  await expect(calendar.getByRole('row', { name: /cleaner-1/ })).toContainText('mon-am-floor')
  await screenshot(page, 'schedule')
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
  await page.getByRole('button', { name: 'Assignment table' }).click()
  await page.getByRole('heading', { name: 'Recovery comparison' }).scrollIntoViewIfNeeded()
  await screenshot(page, 'recovery')
  await approve(page)
  await page.getByRole('link', { name: 'Overview', exact: true }).click()
  await expect(page.getByText('Active · v2', { exact: true })).toBeVisible()
  await screenshot(page, 'overview')
  await page.getByRole('link', { name: 'Workers', exact: true }).click()
  await expect(page.getByRole('heading', { name: '6 workers', exact: true })).toBeVisible()
  await screenshot(page, 'workers')
  await page.getByRole('link', { name: 'Schedule', exact: true }).click()
  await page.getByRole('button', { name: 'Week view' }).click()
  await page.getByRole('link', { name: 'History', exact: true }).click()
  await expect(page.getByText('historical', { exact: true })).toBeVisible()
  await screenshot(page, 'history')
  await page.setViewportSize({ width: 390, height: 844 })
  await page.getByRole('link', { name: 'Schedule', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Schedule', exact: true })).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
  const mobileCalendar = page.getByRole('region', { name: 'Weekly schedule', exact: true })
  const worker = mobileCalendar.getByRole('rowheader', { name: /cleaner-1/ })
  const x = (await worker.boundingBox())!.x
  await mobileCalendar.evaluate((element) => {
    element.scrollLeft = element.scrollWidth
  })
  expect((await worker.boundingBox())!.x).toBeCloseTo(x, 0)
  await mobileCalendar.evaluate((element) => {
    element.scrollLeft = 0
  })
  await screenshot(page, 'mobile')
  await page.reload()
  await expect(page.getByText('Active approved schedule', { exact: true })).toBeVisible()
  evidence.push({
    scenario: 'facilities chain',
    absent,
    original,
    revised,
    active_preserved_before_approval: true,
    persisted_after_refresh: true,
  })
})

test('qualified shortage is a valid proposal and supports complete absences', async ({ page }) => {
  const period = await create(page, 'shortage')
  const original = await generate(page)
  expect(original.result.coverage?.filled_positions).toBe(40)
  await approve(page)
  const revised = await recover(page, 'cleaner-4', 'complete')
  expect(revised.result.coverage).toEqual({
    required_positions: 40,
    filled_positions: 30,
    uncovered_positions: 10,
  })
  expect(revised.result.changes.directly_lost).toHaveLength(10)
  await expect(page.getByText('30 / 40 positions filled').first()).toBeVisible()
  await expect(page.getByText('10 unfilled', { exact: true }).first()).toBeVisible()
  await expect(page.getByRole('button', { name: 'Review approval', exact: true })).toBeEnabled()
  expect((await active(page, period.id)).id).toBe(original.id)
  evidence.push({ scenario: 'unavoidable qualified shortage', original, revised })
})

test('multiple absences and reduced availability use real disruption contracts', async ({
  page,
}) => {
  await create(page, 'chain')
  const original = await generate(page)
  await approve(page)
  await page.getByRole('button', { name: 'Report absence' }).click()
  const dialog = page.getByRole('dialog', { name: 'Report absence or reduced availability' })
  await dialog
    .getByRole('combobox', { name: 'Affected worker 1', exact: true })
    .selectOption('cleaner-1')
  await dialog.getByRole('button', { name: 'Add another disruption' }).click()
  await dialog
    .getByRole('combobox', { name: 'Affected worker 2', exact: true })
    .selectOption('cleaner-2')
  await dialog
    .getByRole('combobox', { name: 'Disruption type 2', exact: true })
    .selectOption('reduced')
  await dialog.getByLabel('Remaining 1 start (UTC)').fill('2026-12-07T12:00')
  await dialog.getByRole('button', { name: 'Add another disruption' }).click()
  await dialog
    .getByRole('combobox', { name: 'Affected worker 3', exact: true })
    .selectOption('cleaner-6')
  const response = page.waitForResponse(
    (r) => r.url().endsWith('/recovery-proposals') && r.request().method() === 'POST',
  )
  await dialog.getByRole('button', { name: 'Generate recovery proposal' }).click()
  const revised = (await (await response).json()) as RecoveryVersion
  await expect(page.getByRole('heading', { name: 'Recovery comparison' })).toBeVisible()
  expect(revised.result.coverage.uncovered_positions).toBe(2)
  const unavailable = new Set(['cleaner-1', 'cleaner-2', 'cleaner-6'])
  expect(
    revised.result.assignments.filter(
      (a) => a.shift_id.startsWith('mon-am-') && unavailable.has(a.worker_id),
    ),
  ).toEqual([])
  evidence.push({ scenario: 'multiple absences and reduced availability', original, revised })
})

test('conflicting input revisions and stale approvals are never silently retried', async ({
  page,
}) => {
  expectedHttpErrors.get(page)!.add(409)
  const created = await create(page, 'shortage')
  await page.getByRole('link', { name: 'Workers', exact: true }).click()
  await page.getByRole('button', { name: 'Edit cleaner-1', exact: true }).click()
  const changed = await page.request.put(`${apiURL}/planning-periods/${created.id}/inputs`, {
    data: { expected_input_revision: created.input_revision, problem: created.problem },
  })
  expect(changed.ok()).toBe(true)
  await page.getByRole('button', { name: 'Save worker' }).click()
  await expect(page.getByRole('alert')).toContainText('revision_conflict')
  await page.getByRole('dialog').getByRole('button', { name: 'Refresh current state' }).click()
  const original = await generate(page)
  await page.getByRole('button', { name: 'Review approval' }).click()
  const competitor = (await (
    await page.request.post(`${apiURL}/planning-periods/${created.id}/schedule-proposals`, {
      data: { expected_input_revision: original.input_revision, time_limit_seconds: 10 },
    })
  ).json()) as Version
  const approval = await page.request.post(
    `${apiURL}/schedule-versions/${competitor.id}/approval`,
    {
      data: {
        expected_input_revision: competitor.input_revision,
        expected_approval_revision: competitor.base_approval_revision,
      },
    },
  )
  expect(approval.ok()).toBe(true)
  await page.getByRole('button', { name: 'Confirm approval', exact: true }).click()
  await expect(page.getByRole('alert')).toContainText('stale_proposal')
  await expect(page.getByRole('button', { name: 'Confirm approval', exact: true })).toBeDisabled()
  expect((await active(page, created.id)).id).toBe(competitor.id)
  await page.getByRole('dialog').getByRole('button', { name: 'Refresh current state' }).click()
  await expect(
    page.getByText('Stale proposal · refresh and generate a new proposal.'),
  ).toBeVisible()
  evidence.push({
    scenario: 'revision and approval conflicts',
    revision_conflict: true,
    stale_approval: true,
    active_preserved: competitor.id,
  })
})

test('zero solve budget shows unknown without fabricated coverage or approval', async ({
  page,
}) => {
  await create(page, 'chain')
  const version = await generate(page, '0')
  expect(version.result.status).toBe('unknown')
  expect(version.result.assignments).toBeNull()
  await expect(page.getByText('Unknown · no solution returned', { exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Review approval', exact: true })).toBeDisabled()
  await expect(page.getByText(/The solver returned no feasible schedule/)).toBeVisible()
  await expect(page.getByRole('table')).not.toBeVisible()
  evidence.push({ scenario: 'unknown solve outcome', version })
})

test('essential actions work by keyboard and backend loss is visible', async ({ page }) => {
  await page.getByRole('button', { name: 'New period' }).focus()
  await page.keyboard.press('Enter')
  await expect(page.getByLabel('Period name')).toBeFocused()
  await page.keyboard.press('Tab')
  await expect(page.getByLabel('Starting inputs')).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(page.getByRole('dialog')).not.toBeVisible()
  // The runner supplies only the PID it owns; no existing development service is stopped.
  if (!process.env.SHIFT_SOLVER_API_PID)
    throw new Error('use scripts/test_frontend.py for isolated backend-loss verification')
  expectedHttpErrors.get(page)!.add(502)
  process.kill(Number(process.env.SHIFT_SOLVER_API_PID), 'SIGTERM')
  await expect
    .poll(async () => {
      try {
        // Do not keep the dying server alive by reusing its draining HTTP connection.
        return (
          await page.request.get(apiURL + '/health', {
            timeout: 1000,
            headers: { Connection: 'close' },
          })
        ).ok()
      } catch {
        return false
      }
    })
    .toBe(false)
  await page.getByRole('button', { name: 'Refresh current state', exact: true }).click()
  await expect(page.getByText('API unavailable', { exact: true })).toBeVisible()
  await expect(page.getByRole('alert')).toContainText('Refresh before submitting again')
  evidence.push({ scenario: 'keyboard and stopped backend', error_visible: true })
})
