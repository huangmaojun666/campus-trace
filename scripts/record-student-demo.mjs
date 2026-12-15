import { chromium, expect } from '@playwright/test'
import { mkdir, copyFile } from 'node:fs/promises'
import path from 'node:path'

// Start npm run dev:mock first. These recordings exercise the real UI with explicit Mock data.
const baseURL = process.env.DEMO_BASE_URL || 'http://127.0.0.1:5173'
const out = path.resolve('docs/deliverables/videos')
await mkdir(out, { recursive: true })
const browser = await chromium.launch(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH } : {})
try {
  for (const scene of ['normal', 'refused', 'unavailable']) {
    const context = await browser.newContext({ viewport: { width: 1366, height: 768 }, recordVideo: { dir: path.join(out, '.raw'), size: { width: 1366, height: 768 } } })
    await context.addInitScript(value => {
      sessionStorage.setItem('zhiyuan.mock.scenario', value)
      sessionStorage.setItem('zhiyuan.session.mock', JSON.stringify({ access_token: 'mock-student', expires_at: Date.now() + 3600000 }))
    }, scene)
    const page = await context.newPage()
    if (scene === 'unavailable') {
      await page.goto(baseURL + '/#/sources/d1/1?chunk=1')
      await expect(page.getByText('暂不可核验，请恢复服务后重试。')).toBeVisible()
      await page.waitForTimeout(4000)
      await page.getByText('摘要与有效性比对', { exact: true }).scrollIntoViewIfNeeded()
      await page.waitForTimeout(3000)
      await page.getByText('登记事件与交易', { exact: true }).scrollIntoViewIfNeeded()
      await page.waitForTimeout(3000)
    } else {
      await page.goto(baseURL + '/#/ask')
      await expect(page.locator('.suggestion-card').first()).toBeEnabled()
      await page.waitForTimeout(2000)
      await page.getByRole('textbox', { name: '你的问题' }).pressSequentially('奖学金申请条件是什么？', { delay: 110 })
      await page.waitForTimeout(1000)
      await page.getByRole('button', { name: '发送问题', exact: true }).click()
      await expect(page.locator('.answer-body')).toBeVisible()
      await page.locator('.answer-card').scrollIntoViewIfNeeded()
      await page.waitForTimeout(4000)
      if (scene === 'normal') {
        await page.locator('.citation-chip').click()
        await expect(page.getByText('本地校验通过', { exact: true })).toBeVisible()
        await page.waitForTimeout(3000)
        await page.getByText('摘要与有效性比对', { exact: true }).scrollIntoViewIfNeeded()
        await page.waitForTimeout(3000)
        await page.getByText('Merkle 证明路径', { exact: true }).scrollIntoViewIfNeeded()
        await page.waitForTimeout(3000)
        await page.getByText('登记事件与交易', { exact: true }).scrollIntoViewIfNeeded()
        await page.waitForTimeout(3000)
      }
    }
    const video = page.video()
    await context.close()
    const name = scene === 'normal' ? '01-normal-mock.webm' : scene === 'refused' ? '02-refused-mock.webm' : '03-chain-unavailable-mock.webm'
    await copyFile(await video.path(), path.join(out, name))
    console.log('Saved Mock recording:', name)
  }
} finally { await browser.close() }
