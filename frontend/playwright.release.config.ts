import { defineConfig } from '@playwright/test'
import config from './playwright.config'

export default defineConfig({
  ...config,
  testMatch: 'release.spec.ts',
  outputDir: '../.cache/playwright-release-artifacts',
  reporter: [['list'], ['json', { outputFile: '../.cache/ss007-release-playwright.json' }]],
})
