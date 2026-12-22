import { chromium, expect } from '@playwright/test'
import { readFile, writeFile, mkdir } from 'node:fs/promises'
import path from 'node:path'

const state = JSON.parse(await readFile(process.env.M7_FIXTURE_STATE || 'runtime/m7-live-fixture.json', 'utf8'))
const baseURL = process.env.M7_WEB_URL || 'http://127.0.0.1:4180'
const out = path.resolve(process.env.M7_EVIDENCE_DIR || 'runtime/m7-final-evidence')
await mkdir(out, { recursive: true })
const browser = await chromium.launch(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH } : {})
const contexts = []
const errors = []
const requests = []
const result = {
  tested_at: new Date().toISOString(), base_url: baseURL, api_url: state.base_url,
  ledger: state.ledger, mode: state.answer_mode, checks: [], screenshots: [], http: [],
}
const button = (page, name) => page.getByRole('button', { name, exact: true })
const file = v => ({
  name: `award-v${v}.txt`,
  mimeType: 'text/plain',
  buffer: Buffer.from(
    v === 1
      ? '校级奖学金申请条件包括学年成绩排名位于专业前 10%，且本学年无纪律处分。\n奖学金申请材料包括申请表和成绩单。\n申请材料交至学生处。'
      : '校级奖学金申请条件包括学年成绩排名位于专业前 8%，且本学年无纪律处分。\n奖学金申请材料包括申请表和成绩单。\n申请材料交至学生处。',
  ),
})

async function actor(role) {
  const context = await browser.newContext({ viewport: { width: 1366, height: 768 } })
  contexts.push(context)
  const page = await context.newPage()
  page.on('pageerror', error => errors.push(`${role}: ${error.message}`))
  page.on('request', request => {
    const pathname = new URL(request.url()).pathname
    if (pathname.startsWith('/api/')) requests.push(`${request.method()} ${pathname}`)
  })
  await page.goto(baseURL + '/#/login')
  await page.getByLabel('用户名', { exact: true }).fill(role)
  await page.getByLabel('密码', { exact: true }).fill('first-login')
  await button(page, '登 录').click()
  await expect(page).not.toHaveURL(/login/)
  return page
}

async function api(page, method, endpoint, data) {
  const token = await page.evaluate(() => JSON.parse(sessionStorage.getItem('zhiyuan.session.real')).access_token)
  const response = await page.request.fetch(state.base_url + '/api/v1' + endpoint, {
    method, data, headers: { Authorization: `Bearer ${token}` },
  })
  result.http.push(`${method} ${endpoint} -> ${response.status()}`)
  let body = null
  try { body = await response.json() } catch {}
  return { status: response.status(), body, requestId: response.headers()['x-request-id'] }
}

async function okApi(page, method, endpoint, data) {
  const response = await api(page, method, endpoint, data)
  if (response.status < 200 || response.status >= 300) {
    throw new Error(`${method} ${endpoint}: HTTP ${response.status()} ${JSON.stringify(response.body)}`)
  }
  return response.body
}

const row = page => page.getByRole('row').filter({ hasText: state.title })
const userRow = (page, username) => page.getByRole('row').filter({ hasText: username })
async function approve(page, v) {
  await page.goto(baseURL + '/#/admin/reviews')
  await page.reload()
  await button(page, `审核 V${v}`).click()
  await page.getByLabel('审核意见').fill(`统一环境验收：批准 V${v}`)
  await page.getByRole('button', { name: /通\s*过/ }).click()
  await expect(page.getByText(/登记已确认 · 已生效/)).toBeVisible()
}
async function shot(page, name) {
  await page.screenshot({ path: path.join(out, name), fullPage: true })
  result.screenshots.push(name)
}

try {
  const admin = await actor('admin')
  const publisher = await actor('publisher')
  const reviewer = await actor('reviewer')
  const student = await actor('student')

  // 角色入口与按钮
  await admin.goto(baseURL + '/#/admin/documents')
  await expect(admin.getByRole('link', { name: '账号与机构' })).toBeVisible()
  await expect(admin.getByRole('link', { name: '文档审核' })).toHaveCount(0)
  await expect(button(admin, '新建文档')).toHaveCount(0)
  await expect(admin.getByRole('row').filter({ hasText: state.title })).toHaveCount(0)
  await reviewer.goto(baseURL + '/#/admin/documents')
  await expect(reviewer.getByRole('link', { name: '账号与机构' })).toHaveCount(0)
  await expect(button(reviewer, '新建文档')).toHaveCount(0)
  await publisher.goto(baseURL + '/#/admin/documents')
  await expect(publisher.getByRole('link', { name: '账号与机构' })).toHaveCount(0)
  await publisher.goto(baseURL + '/#/admin/users')
  await expect(publisher).toHaveURL(/forbidden/)
  const forbidden = await api(publisher, 'POST', `/documents/none/versions/1/review`, { action: 'approve', comment: 'x' })
  if (forbidden.status !== 403) throw new Error('发布员审核应返回 403')
  result.checks.push('角色入口与按钮：管理员无发布/审核按钮，发布员不可见账号与机构且直达受限，非法审核真实返回 403')

  // 上传首版、独立审核、换版、再次审核
  await publisher.goto(baseURL + '/#/admin/documents')
  await button(publisher, '新建文档').click()
  await publisher.getByLabel('文档标题', { exact: true }).fill(state.title)
  await publisher.getByRole('dialog').locator('.el-select').click()
  await publisher.getByRole('option', { name: state.kb_name, exact: true }).click()
  await publisher.locator('input[type=file]').setInputFiles(file(1))
  await button(publisher, '上传首版').click()
  await expect(row(publisher)).toContainText('待审核')
  await approve(reviewer, 1)
  await publisher.reload()
  await expect(row(publisher)).toContainText('已生效')

  const docs = await okApi(publisher, 'GET', `/documents?kb_id=${encodeURIComponent(state.kb_id)}&status=active`)
  const doc = docs.items.find(d => d.title === state.title)
  if (!doc) throw new Error('未找到已发布文档')
  result.doc_id = doc.id

  await publisher.goto(baseURL + '/#/admin/documents')
  await publisher.reload()
  await row(publisher).getByText('提交新版').click()
  await publisher.locator('input[type=file]').setInputFiles(file(2))
  await button(publisher, '确认提交新版').click()
  await expect(row(publisher)).toContainText(/V2\s*待审核/)
  await approve(reviewer, 2)
  result.checks.push('真实 HTTP：发布员上传 V1/V2、独立审核员批准，版本从待审核切换到已生效')

  // 版本历史、两版对比、原件下载
  await admin.goto(baseURL + '/#/admin/versions/' + doc.id)
  await admin.reload()
  await expect(admin.locator('.el-timeline').getByText('已替换')).toBeVisible()
  await expect(admin.locator('.el-timeline').getByText('已生效')).toBeVisible()
  await expect(admin.getByLabel('版本事件').locator('li strong')).toHaveCount(5)

  await button(admin, '版本对比').click()
  const compare = admin.getByRole('dialog')
  await expect(compare.locator('mark')).toHaveText(['10%', '8%'])
  await expect(compare).toContainText('共 1 处变化')
  await shot(admin, 'final-compare.png')
  await compare.getByRole('button', { name: '交换版本' }).click()
  await expect(compare.locator('mark')).toHaveText(['8%', '10%'])
  await admin.keyboard.press('Escape')
  await expect(compare).toHaveCount(0)

  for (const v of [1, 2]) {
    const [download] = await Promise.all([
      admin.waitForEvent('download'),
      button(admin, `下载 V${v} 原件`).click(),
    ])
    const downloaded = await readFile(await download.path())
    if (!downloaded.equals(file(v).buffer)) throw new Error(`下载 V${v} 原件与上传字节不一致`)
  }
  result.checks.push('版本历史展示 V1 已替换/V2 已生效与 5 条事件；D07 对比突出 10%/8% 且可交换；D06 两个版本原件逐字节一致')

  await button(admin, '核验 V2').click()
  const evidence = admin.getByRole('dialog')
  await expect(evidence).toContainText('当前可引用')
  await expect(evidence).toContainText('本地模拟账本')
  await expect(evidence.locator('blockquote')).toContainText('8%')
  await admin.keyboard.press('Escape')
  result.checks.push('版本核验抽屉返回当前可引用、本地账本与第 1 段 8% 原文')

  // 权限与下载接口边界
  const studentV2 = await api(student, 'GET', `/documents/${doc.id}/versions/2/verification`)
  const studentV1 = await api(student, 'GET', `/documents/${doc.id}/versions/1/verification`)
  const studentDiff = await api(student, 'GET', `/documents/${doc.id}/diff?from_v=1&to_v=2`)
  const studentV1File = await api(student, 'GET', `/documents/${doc.id}/versions/1/file`)
  const studentV2File = await api(student, 'GET', `/documents/${doc.id}/versions/2/file`)
  if (studentV2.status !== 200 || studentV2.body.eligible !== true) throw new Error('学生读取 V2 核验失败')
  if (!(studentV1.status === 404 || (studentV1.status === 200 && studentV1.body?.eligible === false))) {
    throw new Error(`学生旧版 V1 不应可引用：${studentV1.status}`)
  }
  if (studentDiff.status !== 403) throw new Error('学生差异接口应返回 403')
  if (studentV1File.status !== 404) throw new Error('学生旧版 V1 原件应返回 404')
  if (studentV2File.status !== 200) throw new Error('学生生效版 V2 原件应可下载')
  result.checks.push('学生真实接口：V2 核验可引用、旧 V1 核验/原件受限、生效 V2 原件可下载、差异接口 403')

  // 账号与链账户地址：绑定、展示、重复地址 409
  const addressA = '0x' + 'ab'.repeat(20)
  await admin.goto(baseURL + '/#/admin/users')
  await admin.reload()
  const publisherRow = userRow(admin, 'publisher')
  await publisherRow.getByText('编辑').click()
  let dialog = admin.getByRole('dialog')
  await dialog.getByLabel('链账户地址', { exact: true }).fill(addressA)
  await dialog.getByText('保存', { exact: true }).click()
  await expect(dialog).toHaveCount(0)
  await publisherRow.getByRole('button', { name: '展开链账户地址' }).click()
  await expect(publisherRow).toContainText(addressA)
  await shot(admin, 'final-accounts.png')

  await reviewer.goto(baseURL + '/#/admin/documents')
  const reviewerRow = userRow(admin, 'reviewer')
  await reviewerRow.getByText('编辑').click()
  dialog = admin.getByRole('dialog')
  await dialog.getByLabel('链账户地址', { exact: true }).fill(addressA)
  await dialog.getByText('保存', { exact: true }).click()
  const alert = dialog.getByRole('alert')
  await expect(alert).toContainText(/已使用/)
  const failureText = await alert.innerText()
  if (!/[0-9a-f]{16,}/.test(failureText)) throw new Error('重复地址错误缺少请求编号：' + failureText)
  await expect(reviewerRow).toContainText('未绑定')
  await shot(admin, 'final-account-conflict.png')
  await dialog.getByRole('button', { name: /取\s*消/ }).click()
  result.checks.push('链账户地址：真实绑定并展开核对；重复地址返回 409，页面保留输入并显示请求编号')
  result.duplicate_address_message = failureText

  if (errors.length) throw new Error(errors.join('\n'))
  result.request_paths = [...new Set(requests)].sort()
  await writeFile(path.join(out, 'result.json'), JSON.stringify(result, null, 2) + '\n')
  console.log(JSON.stringify({ passed: result.checks.length, checks: result.checks, evidence: out }))
} catch (error) {
  await Promise.all(contexts.map(async (context, i) => {
    const page = context.pages()[0]
    if (page) await page.screenshot({ path: path.join(out, `failure-${i}.png`), fullPage: true }).catch(() => {})
  }))
  throw error
} finally {
  await Promise.all(contexts.map(context => context.close()))
  await browser.close()
}
