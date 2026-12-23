import { chromium, expect } from '@playwright/test'
import { readFile, writeFile, mkdir, unlink, copyFile } from 'node:fs/promises'
import path from 'node:path'

const state = JSON.parse(await readFile(process.env.M6_FIXTURE_STATE || 'runtime/m6-live-fixture.json', 'utf8'))
const baseURL = process.env.M6_WEB_URL || state.base_url
const out = path.resolve(process.env.M6_EVIDENCE_DIR || 'runtime/m6-live-evidence')
await mkdir(out, { recursive: true })
const browser = await chromium.launch(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH } : {})
const contexts = []
const errors = []
const requests = []
let ownFaultFlag = false
let studentVideo = null
const result = { tested_at: new Date().toISOString(), base_url: baseURL, ledger: state.ledger, mode: state.answer_mode, checks: [], screenshots: [] }
const button = (page, name) => page.getByRole('button', { name, exact: true })
async function actor(role) {
  const context = await browser.newContext({ viewport: { width: 1366, height: 768 },
    ...(role === 'student' && process.env.M6_RECORD_VIDEO === '1' ? { recordVideo: { dir: path.join(out, '.video'), size: { width: 1366, height: 768 } } } : {}) }); contexts.push(context)
  const page = await context.newPage()
  if (role === 'student') studentVideo = page.video()
  page.on('pageerror', error => errors.push(error.message))
  page.on('request', request => { const pathname = new URL(request.url()).pathname; if (pathname.startsWith('/api/')) requests.push(pathname) })
  await page.goto(baseURL + '/#/login')
  await page.getByLabel('用户名', { exact: true }).fill(role)
  await page.getByLabel('密码', { exact: true }).fill('first-login')
  await button(page, '登 录').click()
  await expect(page).not.toHaveURL(/login/)
  return page
}
async function api(page, method, endpoint, data) {
  const token = await page.evaluate(() => JSON.parse(sessionStorage.getItem('zhiyuan.session.real')).access_token)
  const response = await page.request.fetch(state.base_url + '/api/v1' + endpoint, { method, data, headers: { Authorization: `Bearer ${token}` } })
  if (!response.ok()) throw new Error(`${method} ${endpoint}: HTTP ${response.status()} ${await response.text()}`)
  return response.json()
}
const row = page => page.getByRole('row').filter({ hasText: state.title })
const file = v => ({ name: `award-v${v}.txt`, mimeType: 'text/plain', buffer: Buffer.from(`校级奖学金申请条件包括学年成绩排名位于专业前 ${v === 1 ? 10 : 8}%，且本学年无纪律处分。\n奖学金申请材料包括申请表和成绩单。\n申请材料交至学生处。`) })
async function approve(page, v) {
  await page.goto(baseURL + '/#/admin/reviews')
  await page.reload()
  await button(page, `审核 V${v}`).click()
  await page.getByLabel('审核意见').fill(`联合验收：批准V${v}`)
  await page.getByRole('button', { name: /通\s*过/ }).click()
  await expect(page.getByText(/登记已确认 · 已生效/)).toBeVisible({ timeout: 30000 })
}
async function ask(page, version) {
  await page.getByLabel('你的问题').fill('奖学金申请条件是什么？')
  await button(page, '发送问题').click()
  await expect(page.locator('.answer-card')).toContainText(version === 1 ? '10%' : '8%', { timeout: 20000 })
  await expect(page.locator('.citation-chip').first()).toContainText('V' + version)
}
async function shot(page, name) {
  await page.screenshot({ path: path.join(out, name), fullPage: true })
  result.screenshots.push(name)
}
try {
  const publisher = await actor('publisher')
  await button(publisher, '新建文档').click()
  await publisher.getByLabel('文档标题', { exact: true }).fill(state.title)
  await publisher.getByRole('dialog').locator('.el-select').click()
  await publisher.getByRole('option', { name: state.kb_name, exact: true }).click()
  await publisher.locator('input[type=file]').setInputFiles(file(1))
  await button(publisher, '上传首版').click()
  await expect(row(publisher)).toContainText('待审核')
  const reviewer = await actor('reviewer')
  await approve(reviewer, 1)
  const student = await actor('student')
  const runtime = await api(student, 'GET', '/runtime')
  if (runtime.ledger !== state.ledger || runtime.generation !== 'extract') throw new Error('Unexpected runtime configuration')
  await expect(student.getByTestId('runtime-summary')).toContainText(state.ledger === 'fisco' ? 'FISCO BCOS' : '本地模拟账本')
  await expect(student.getByTestId('runtime-summary')).toContainText('原文摘录（未启用生成模型）')
  if (state.ledger === 'fisco') await expect(student.locator('.environment-bar')).not.toContainText('本地模拟')
  result.runtime = runtime
  await expect(student.getByRole('button', { name: '发送问题', exact: true })).toBeEnabled()
  await student.locator('.composer-scope .el-select').click()
  const otherBases = student.getByRole('option', { selected: true }).filter({ hasNotText: state.kb_name })
  while (await otherBases.count()) await otherBases.first().click()
  await student.getByRole('combobox', { name: '检索知识库' }).press('Escape')
  await ask(student, 1)
  result.checks.push('真实发布与独立审核后，Q01/Q05 引用 V1')
  const docs = await api(student, 'GET', `/documents?kb_id=${encodeURIComponent(state.kb_id)}&status=active`)
  const doc = docs.items.find(d => d.title === state.title); if (!doc) throw new Error('Missing published document')
  result.doc_id = doc.id
  await student.getByRole('button', { name: '查看引用 1', exact: true }).click()
  await expect(student.getByText(state.ledger === 'fisco' ? '当前核验通过' : '本地校验通过', { exact: true })).toBeVisible()
  await expect(student.locator('.source-text')).toContainText('10%')
  await shot(student, 'v1-source.png')
  if (state.ledger === 'fisco') {
    await expect(student.getByText(/区块 #\d+ · 交易成功/)).toBeVisible({ timeout: 15000 })
    const check = await api(student, 'GET', `/documents/${doc.id}/versions/1/verification`)
    const receipt = await api(student, 'GET', `/chain/transactions/${check.tx_hash}`)
    if (!receipt.success || receipt.contract !== state.contract) throw new Error('Receipt does not match Registry')
    result.chain = { contract: receipt.contract, tx_hash: receipt.hash, block_number: receipt.block_number }
    await student.getByText(/区块 #\d+ · 交易成功/).scrollIntoViewIfNeeded()
    await shot(student, 'v1-transaction.png')
    result.checks.push('浏览器引用的真实审核交易与 B04、Registry 合约一致')
  }
  await student.getByRole('button', { name: 'Close this dialog' }).click()
  await publisher.goto(baseURL + '/#/admin/documents')
  await publisher.reload()
  await row(publisher).getByText('提交新版').click()
  await publisher.locator('input[type=file]').setInputFiles(file(2))
  await button(publisher, '确认提交新版').click()
  await expect(row(publisher)).toContainText(/V2\s*待审核/)
  await ask(student, 1)
  result.checks.push('V2 待审核时学生继续引用 V1')
  await approve(reviewer, 2)
  await ask(student, 2)
  result.checks.push('独立审核 V2 后重新问答只引用 V2')
  const checkbox = student.getByRole('checkbox', { name: '流式回答', exact: true })
  await checkbox.focus(); await checkbox.press('Space')
  await expect(checkbox).toBeChecked()
  const streamBefore = requests.filter(p => p.endsWith('/ask/stream')).length
  const plainBefore = requests.filter(p => p.endsWith('/ask')).length
  await ask(student, 2)
  if (requests.filter(p => p.endsWith('/ask/stream')).length !== streamBefore + 1 || requests.filter(p => p.endsWith('/ask')).length !== plainBefore) throw new Error('SSE duplicated or fell back to Q05')
  result.checks.push('真实 Q06 完整结束，未补发 Q05')
  await shot(student, 'v2-answer.png')
  await student.setViewportSize({ width: 390, height: 844 })
  await expect.poll(() => student.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
  await shot(student, 'student-mobile.png')
  await student.setViewportSize({ width: 1366, height: 768 })
  result.checks.push('390px 学生问答与引用无整页横向溢出')
  await student.goto(baseURL + `/#/sources/${doc.id}/1?chunk=1&historical=1`)
  await expect(student.getByText('暂不可作为当前可信依据', { exact: true })).toBeVisible()
  await expect(student.locator('.source-text')).toHaveCount(0)
  result.checks.push('V1 失效后核验不标绿，原文不重放')
  const chats = await api(student, 'GET', '/chats?size=100')
  await student.goto(baseURL + '/#/ask?chat=' + chats.items[0].id)
  await expect(student.getByText('历史回答快照', { exact: true })).toBeVisible()
  const turnCount = (await api(student, 'GET', `/chats/${chats.items[0].id}/turns?size=100`)).total
  if (turnCount !== 4) throw new Error(`Expected exactly 4 completed turns, received ${turnCount}`)
  result.checks.push('Q02/Q03 恢复真实会话，完成4轮且没有流式重复保存')
  if (state.ledger === 'fisco' && process.env.M6_CHAIN_FAULT_FLAG) {
    await student.getByRole('button', { name: '查看引用 1', exact: true }).click()
    await expect(student.getByText('当前核验通过', { exact: true })).toBeVisible()
    const endpoint = `/api/v1/documents/${doc.id}/versions/2/verification`
    const status = () => student.evaluate(async endpoint => {
      const token = JSON.parse(sessionStorage.getItem('zhiyuan.session.real')).access_token
      return (await fetch(endpoint, { headers: { Authorization: `Bearer ${token}` } })).status
    }, endpoint)
    await writeFile(process.env.M6_CHAIN_FAULT_FLAG, 'isolated student acceptance only', { flag: 'wx' }); ownFaultFlag = true
    await expect.poll(status, { timeout: 15000 }).toBe(503)
    await button(student, '重新核验').click()
    await expect(student.getByText('暂不可作为当前可信依据', { exact: true })).toBeVisible()
    await expect(student.locator('.source-text')).toHaveCount(0)
    await expect(student.getByText(/区块 #\d+ · 交易成功/)).toHaveCount(0)
    await student.getByText('暂不可作为当前可信依据', { exact: true }).scrollIntoViewIfNeeded()
    await shot(student, 'chain-unavailable.png')
    await unlink(process.env.M6_CHAIN_FAULT_FLAG); ownFaultFlag = false
    await expect.poll(status, { timeout: 15000 }).toBe(200)
    await button(student, '重新核验').click()
    await expect(student.getByText('当前核验通过', { exact: true })).toBeVisible()
    await expect(student.getByText(/区块 #\d+ · 交易成功/)).toBeVisible()
    await student.getByText('当前核验通过', { exact: true }).scrollIntoViewIfNeeded()
    await shot(student, 'chain-recovered.png')
    await student.getByRole('button', { name: 'Close this dialog' }).click()
    result.checks.push('真实链证书不可用返回503，清除旧通过/正文/回执；恢复后重新核验成功')
  }
  await api(publisher, 'PATCH', `/knowledge-bases/${state.kb_id}`, { enabled: false })
  await student.evaluate(() => window.dispatchEvent(new Event('focus')))
  await expect(student.getByText('会话中的知识库已停用或不可见，请开启新问答并选择可用知识库。')).toBeVisible()
  await expect.poll(async () => await button(student, '发送问题').count() === 0 || await button(student, '发送问题').isDisabled()).toBe(true)
  result.checks.push('另一角色停用知识库后，学生返回页面会刷新范围并阻止继续提问')
  // 同一真实网页验证配置读取失败及重试，不沿用旧配置制造服务可用的印象。
  await student.route('**/api/v1/runtime', route => route.fulfill({ status: 503, json: { code: 'SERVICE_UNAVAILABLE', message: '运行配置不可读', request_id: 'runtime-retry-check' } }))
  await button(student, '刷新运行配置').click()
  await expect(student.locator('.environment-bar')).toContainText('runtime-retry-check')
  await expect(student.getByTestId('runtime-summary')).toHaveCount(0)
  await student.unroute('**/api/v1/runtime')
  await button(student, '刷新运行配置').click()
  await expect(student.getByTestId('runtime-summary')).toContainText(state.ledger === 'fisco' ? 'FISCO BCOS' : '本地模拟账本')
  result.checks.push('运行配置失败清除旧状态并保留请求编号，重试恢复真实模式')
  if (requests.some(p => p === '/api/ask' || p === '/api/documents')) throw new Error('Default frontend used legacy API')
  result.checks.push('默认 npm run dev 的学生业务全部使用 v1')
  if (errors.length) throw new Error(errors.join('\n'))
  result.request_paths = [...new Set(requests)].sort()
  if (studentVideo) result.video = 'student-workflow.webm'
  await writeFile(path.join(out, 'result.json'), JSON.stringify(result, null, 2))
  console.log(JSON.stringify({ passed: result.checks.length, checks: result.checks, evidence: out }))
} catch (error) {
  await Promise.all(contexts.map(async (context, i) => {
    const page = context.pages()[0]
    if (page) await page.screenshot({ path: path.join(out, `failure-${i}.png`), fullPage: true }).catch(() => {})
  }))
  throw error
} finally {
  if (ownFaultFlag) await unlink(process.env.M6_CHAIN_FAULT_FLAG).catch(() => {})
  await Promise.all(contexts.map(context => context.close()))
  if (studentVideo) await copyFile(await studentVideo.path(), path.join(out, 'student-workflow.webm'))
  await browser.close()
}
