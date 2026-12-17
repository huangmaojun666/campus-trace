import { expect, test, type Page } from '@playwright/test'
import { readFile } from 'node:fs/promises'

async function enter(page: Page) {
  await page.goto('/#/login')
  await page.getByLabel('用户名', { exact: true }).fill('admin')
  await page.getByLabel('密码', { exact: true }).fill('mock-only')
  await page.getByRole('button', { name: '登 录' }).click()
  await page.getByText('实验对比').click()
  await expect(page).toHaveTitle(/实验对比/)
  await expect(page.getByRole('table')).toBeVisible()
}

test('三组同题同轮、CSV 统计、预览返回和窄屏', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', e => errors.push(e.message))
  page.on('console', msg => { if (['error','warning'].includes(msg.type())) errors.push(msg.text()) })
  await enter(page)
  await page.getByLabel('统计场景').selectOption('version')
  await page.getByLabel('题号').selectOption('V01')
  await page.getByLabel('轮次').selectOption('2')
  const answers = page.getByRole('article')
  await expect(answers).toHaveCount(3)
  await expect(answers.first()).toContainText('前10%')
  await expect(answers.first()).toContainText('V1')
  for (const i of [1,2]) {
    await expect(answers.nth(i)).toContainText('前8%')
    await expect(answers.nth(i)).toContainText('V2')
  }
  if (process.env.QA_DIR) await page.screenshot({ path: process.env.QA_DIR + '/experiments.png', fullPage: true })
  const pending = page.waitForEvent('download')
  await page.getByText('导出全部 CSV').click()
  const csv = await readFile(await (await pending).path(), 'utf8')
  const [header, ...lines] = csv.trim().split(/\r?\n/)
  expect(header).toBe((await readFile('experiments/results-template.csv','utf8')).trim())
  expect(lines).toHaveLength(324)
  const rows = lines.map(line => line.split(/,(?=(?:[^"]*"[^"]*")*[^"]*$)/))
  for (const scene of ['normal','version','pending','chunk','file','unknown']) {
    await page.getByLabel('统计场景').selectOption(scene)
    for (const [index, group] of ['plain','central','chain'].entries()) {
      const data = rows.filter(row => row[1] === scene && row[2] === group)
      const cells = page.locator('tbody tr').nth(index).getByRole('cell')
      const sum = (i: number) => data.reduce((n,row) => n + Number(row[i]), 0)
      await expect(cells.nth(1)).toContainText(data.filter(row => row[21] === 'true').length + ' / ' + data.length)
      await expect(cells.nth(2)).toContainText(data.filter(row => row[20] === 'true').length + ' / ' + data.length)
      await expect(cells.nth(3)).toContainText(sum(17) + ' / ' + sum(18))
      await expect(cells.nth(4)).toContainText(String(sum(22) / data.length))
    }
  }
  await page.getByText('学生端预览').click()
  await page.getByText('历史会话', { exact: true }).first().click()
  await page.reload()
  await page.getByRole('button', { name: /返回实验对比/ }).click()
  await expect(page).toHaveURL(/admin\/experiments/)
  await expect(page.getByRole('table')).toBeVisible()
  await page.setViewportSize({ width: 390, height: 844 })
  if (process.env.QA_DIR) await page.screenshot({ path: process.env.QA_DIR + '/mobile.png', fullPage: true })
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
  expect(errors).toEqual([])
})

test('修改配置后启动、轮询完成、断链失败', async ({ page }) => {
  await enter(page)
  await page.getByText('新建实验').click()
  await page.getByText('文件篡改', { exact: true }).last().click()
  await page.getByText('B · 数据库校验', { exact: true }).last().click()
  await page.getByRole('spinbutton').fill('2')
  await page.getByText('启动实验').click()
  await expect(page.getByRole('progressbar')).toBeVisible()
  await expect(page.getByText('已完成 · 120 / 120')).toBeVisible()
  await expect(page.getByRole('article')).toHaveCount(2)
  await page.getByLabel('演示场景').selectOption('unavailable')
  await page.getByText('新建实验').click()
  await page.getByText('启动实验').click()
  await expect(page.getByRole('alert')).toContainText('模拟链服务不可用')
  await expect(page.getByText('导出全部 CSV')).toHaveCount(0)
})
