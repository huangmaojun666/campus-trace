import { defineConfig } from '@playwright/test'
const port = Number(process.env.CAMPUS_TEST_PORT || 4177)
if (!Number.isInteger(port) || port < 1 || port > 65535) throw new Error('CAMPUS_TEST_PORT 必须是合法端口号')
const baseURL = `http://127.0.0.1:${port}`
export default defineConfig({
  testDir: './frontend/e2e', fullyParallel: false, workers: 1,
  timeout: 45000, expect: { timeout: 10000 },
  use: { baseURL, viewport: { width: 1366, height: 768 }, video: { mode: 'on', size: { width: 1366, height: 768 } }, screenshot: 'only-on-failure', trace: 'retain-on-failure', launchOptions: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH } : {} },
  reporter: [['list'], ['html', { open: 'never' }]],
  webServer: { command: `node node_modules/vite/bin/vite.js frontend --mode mock --host 127.0.0.1 --port ${port} --strictPort`, url: baseURL, reuseExistingServer: false },
})
