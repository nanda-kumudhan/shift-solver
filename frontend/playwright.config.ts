import { defineConfig, devices } from '@playwright/test'

export default defineConfig({
  testDir: './e2e',
  testMatch: 'workflows.spec.ts',
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 60_000,
  reporter: [['list'], ['json', { outputFile: 'test-results/results.json' }]],
  use: {
    ...devices['Desktop Chrome'],
    baseURL: process.env.SHIFT_SOLVER_WEB_URL || 'http://127.0.0.1:5173',
    viewport: { width: 1440, height: 1000 },
    timezoneId: 'Pacific/Auckland', // UTC form values must survive a non-UTC browser timezone.
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
})
