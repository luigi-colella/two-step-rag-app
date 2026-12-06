import { defineConfig, devices } from '@playwright/test'

// End-to-end tests run against the compose stack (ADR-0025): start it first, then run
// `npm run e2e`. E2E_BASE_URL points them at another address.
export default defineConfig({
  testDir: 'e2e',
  // One Library is shared by every test: they run one at a time.
  workers: 1,
  forbidOnly: Boolean(process.env.CI),
  reporter: process.env.CI ? [['github'], ['html', { open: 'never' }]] : 'list',
  timeout: 60_000,
  use: {
    baseURL: process.env.E2E_BASE_URL ?? 'http://localhost',
    trace: 'retain-on-failure',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
})
