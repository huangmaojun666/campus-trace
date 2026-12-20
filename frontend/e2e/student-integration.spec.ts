import { test, expect, type Page } from '@playwright/test'
const q = '奖学金申请条件是什么？'
async function login(page: Page) {
  await page.goto('/#/login')
  await page.getByLabel('用户名', { exact: true }).fill('student')
  await page.getByLabel('密码', { exact: true }).fill('mock-only')
  await page.getByRole('button', { name: '登 录', exact: true }).click()
  await expect(page.getByRole('button', { name: '发送问题', exact: true })).toBeEnabled()
}
async function send(page: Page) {
  const checkbox = page.getByRole('checkbox', { name: '流式回答', exact: true })
  if (!await checkbox.isChecked()) { await checkbox.focus(); await checkbox.press('Space') }
  await expect(checkbox).toBeChecked()
  await page.getByLabel('你的问题').fill(q)
  await page.getByRole('button', { name: '发送问题', exact: true }).click()
}
test('Q06 增量结束后显示引用，点击正文编号打开两端共用的版本与证据组件', async ({ page }) => {
  await login(page); await send(page)
  await expect(page.locator('.streaming-answer')).toBeVisible()
  await expect(page.locator('.citation-chip')).toHaveCount(0)
  await expect(page.locator('.answer-card')).toContainText('10%')
  await page.getByRole('button', { name: '查看引用 1', exact: true }).click()
  await expect(page.getByText('本地校验通过', { exact: true })).toBeVisible()
  await expect(page.getByText('本地模拟账本无联盟链交易回执。', { exact: true })).toBeVisible()
})
test('停止流式请求后不保留半条答案或引用，空会话可重新打开', async ({ page }) => {
  await login(page); await send(page)
  await expect(page.locator('.streaming-answer')).toBeVisible()
  await page.getByRole('button', { name: '停止请求', exact: true }).click()
  await expect(page.getByRole('alert')).toContainText('已停止本次请求')
  await expect(page.locator('.answer-card,.streaming-answer,.citation-chip')).toHaveCount(0)
  await page.getByRole('link', { name: '历史会话', exact: true }).click()
  await page.locator('.chat-row-main').filter({ hasText: q }).click()
  await expect(page.getByRole('button', { name: '发送问题', exact: true })).toBeVisible()
  await expect(page.locator('.answer-card')).toHaveCount(0)
})
test('SSE 中途错误显示请求编号并清理增量，切回正常可恢复', async ({ page }) => {
  await login(page)
  await Promise.all([page.waitForEvent('load'), page.getByLabel('演示场景').selectOption('stream-error')])
  await send(page)
  await expect(page.getByRole('alert')).toContainText('mock-stream-error')
  await expect(page.locator('.answer-card,.streaming-answer,.citation-chip')).toHaveCount(0)
  await Promise.all([page.waitForEvent('load'), page.getByLabel('演示场景').selectOption('normal')])
  await send(page)
  await expect(page.locator('.answer-card')).toContainText('10%')
})
test('Markdown 清理模型 HTML，引用编号只在正文中变为合法按钮', async ({ page }) => {
  await login(page)
  const result = await page.evaluate(async () => {
    // Vite 按实际业务模块加载渲染函数，在真实浏览器 DOM 中验证清理行为。
    const { renderAnswer } = await import('/src/utils/markdown.ts')
    const html = renderAnswer('# 标题\n\n**有效条文**[1]，未知引用[99]。\n\n`代码[1]`\n\n<img src=x onerror="window.__bad=1"><script>window.__bad=1</script><a href="javascript:alert(1)" onclick="alert(1)">恶意链接</a>\n\n|项目|要求|\n|---|---|\n|排名|前10%|', 1)
    const root = document.createElement('div'); root.innerHTML = html
    return { heading: root.querySelector('h1')?.textContent, strong: root.querySelector('strong')?.textContent, buttons: root.querySelectorAll('button[data-citation="0"]').length, code: root.querySelector('code')?.textContent, dangerous: root.querySelectorAll('script,img,[onclick],[onerror],a[href^="javascript:"]').length, table: !!root.querySelector('table') }
  })
  expect(result).toEqual({ heading: '标题', strong: '有效条文', buttons: 1, code: '代码[1]', dangerous: 0, table: true })
})
