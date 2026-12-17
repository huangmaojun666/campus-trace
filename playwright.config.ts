import { defineConfig } from '@playwright/test'
export default defineConfig({
  testDir: './frontend/e2e', fullyParallel: false, workers: 1,
  timeout: 45000, expect: { timeout: 10000 },
  use: { baseURL: 'http://127.0.0.1:5173', viewport: { width: 1366, height: 768 }, video: { mode: 'on', size: { width: 1366, height: 768 } }, screenshot: 'only-on-failure', trace: 'retain-on-failure', launchOptions: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH } : {} },
  reporter: [['list'], ['html', { open: 'never' }]],
  webServer: { command: 'node node_modules/vite/bin/vite.js frontend --mode mock --host 127.0.0.1 --port 5173 --strictPort', url: 'http://127.0.0.1:5173', reuseExistingServer: !process.env.CI },
})
