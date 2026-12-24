import { defineConfig } from '@playwright/test'

const port = Number(process.env.CAMPUS_TEST_PORT || 18089)
if (!Number.isInteger(port) || port < 1 || port > 65535) throw new Error('无效的测试端口')
export default defineConfig({
  testDir:'./frontend/e2e', workers:1, timeout:60000, expect:{ timeout:15000 },
  use:{
    baseURL:'http://127.0.0.1:'+port, viewport:{ width:1366, height:768 },
    trace:'off', video:'off', screenshot:'off',
    launchOptions:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH
      ? { executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH } : {},
  },
  reporter:'list',
})
