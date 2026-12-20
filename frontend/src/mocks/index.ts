import { adminMock } from './admin'
import { activeVersion, scenario, kbs, preview, check, source, hashes, seedChat, seedTurns } from './fixtures'
import type { Answer, Chat, Turn, Role } from '@/types/api'
const json = (value: unknown, status = 200) => new Response(JSON.stringify(value), { status, headers: { 'Content-Type': 'application/json', 'X-Request-ID': 'mock-request' } })
const failure = (message: string, status = 503, code = 'MOCK_ERROR') => json({ code, message, request_id: 'mock-request' }, status)
let chats: (Chat & { turns: Turn[] })[] = [{ ...seedChat, turns: [...seedTurns] }]
function mockUser(role: Role, username = role) { return { id: `mock-${role}`, username, display_name: role === 'student' ? username : '管理端开发者', role, org_id: 'student-office', enabled: true } }
function saveTurn(body: { chat_id?: string; question: string }, result: Answer) {
  const chat = chats.find(c => c.id === body.chat_id)
  if (chat) { chat.turns.push({ question: body.question, result, created_at: new Date().toISOString() }); chat.updated_at = new Date().toISOString() }
}
async function delay(signal?: AbortSignal | null) {
  return new Promise<void>((resolve, reject) => {
    const abort = () => { clearTimeout(timer); reject(new DOMException('已取消', 'AbortError')) }
    const timer = setTimeout(() => { signal?.removeEventListener('abort', abort); resolve() }, 220)
    if (signal?.aborted) abort(); else signal?.addEventListener('abort', abort, { once: true })
  })
}
export async function mockFetch(raw: string, init: RequestInit): Promise<Response> {
  await delay(init.signal)
  const url = new URL(raw, 'http://mock.local')
  const path = url.pathname.replace('/api/v1', '')
  const method = init.method || 'GET'
  const body = typeof init.body === 'string' ? JSON.parse(init.body) : {}
  if (path === '/auth/login' || path === '/auth/register') {
    if (Object.keys(body).some(key => !['username','password'].includes(key)) || typeof body.username !== 'string' || !body.username.trim() || body.username.trim().length > 120 || typeof body.password !== 'string' || !body.password || body.password.length > 256 || path.endsWith('register') && body.password.length < 8) return failure('请检查用户名和密码格式；注册不接收姓名等额外字段', 422, 'VALIDATION_ERROR')
    body.username = body.username.trim()
    if (path.endsWith('register') && body.username.toLowerCase() === 'admin') return failure('admin 为初始化保留账号', 409, 'CONFLICT')
    const role: Role = path.endsWith('register') ? 'student' : ['admin','publisher','reviewer'].includes(body.username) ? body.username : 'student'
    const user = mockUser(role, body.username)
    sessionStorage.setItem('zhiyuan.mock.identity', JSON.stringify(user))
    return json({ access_token: `mock-${role}`, token_type: 'Bearer', expires_in: 28800, user })
  }
  const authorization = new Headers(init.headers).get('Authorization')
  if (!authorization?.startsWith('Bearer mock-')) return failure('请先登录 Mock 账号', 401, 'UNAUTHORIZED')
  if (path === '/auth/me') {
    const user = JSON.parse(sessionStorage.getItem('zhiyuan.mock.identity') || 'null')
    const role = authorization.replace('Bearer mock-', '') as Role
    return json(user?.role === role ? user : mockUser(role))
  }
  if (path === '/auth/logout') { sessionStorage.removeItem('zhiyuan.mock.identity'); return json({ ok: true }) }
  if (path === '/ask/stream') {
    const headers = new Headers(init.headers); headers.set('X-Mock-Defer-Save', '1')
    const response = await mockFetch('/api/v1/ask', { ...init, headers })
    if (!response.ok) return response
    const answer = await response.json() as Answer
    let cancelled = false
    const encoder = new TextEncoder()
    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        const send = (event: string, value: unknown) => controller.enqueue(encoder.encode(`event: ${event}\ndata: ${JSON.stringify(value)}\n\n`))
        void (async () => {
          for (let offset = 0; offset < answer.answer.length; offset += 8) {
            await new Promise(resolve => setTimeout(resolve, 80))
            if (cancelled) return
            send('delta', { text: answer.answer.slice(offset, offset + 8) })
            if (scenario() === 'stream-error') {
              send('error', { code: 'MODEL_ERROR', message: '模拟流式生成失败，请重新提问', request_id: 'mock-stream-error' })
              controller.close(); return
            }
          }
          if (cancelled) return
          saveTurn(body, answer); send('done', answer); controller.close()
        })().catch(error => { if (!cancelled) controller.error(error) })
      },
      cancel() { cancelled = true },
    })
    return new Response(stream, { headers: { 'Content-Type': 'text/event-stream', 'X-Request-ID': 'mock-stream' } })
  }
  const admin = await adminMock(raw, init)
  if (admin) {
    if (path === '/ask' && admin.ok && !new Headers(init.headers).has('X-Mock-Defer-Save')) saveTurn(body, await admin.clone().json() as Answer)
    return admin
  }
  if (scenario() === 'error') return failure('Mock 服务故障，请切回正常场景后重试')
  const page = <T>(items: T[]) => {
    const n = Number(url.searchParams.get('page') || 1), size = Number(url.searchParams.get('size') || 20)
    return json({ items: items.slice((n - 1) * size, n * size), page: n, size, total: items.length })
  }
  if (path === '/knowledge-bases') return page(scenario() === 'empty' ? [] : kbs)
  if (path.startsWith('/knowledge-bases/')) {
    const kb = kbs.find(k => k.id === decodeURIComponent(path.split('/').at(-1)!))
    return kb ? json(kb) : failure('知识库不存在', 404)
  }
  if (path === '/documents') {
    const kb = url.searchParams.get('kb_id'), q = url.searchParams.get('q') || ''
    return page(scenario() === 'empty' ? [] : ['d1','d2','d3'].map(id => preview(id, id === 'd1' ? activeVersion() : 1).version).filter(d => (!kb || d.kb_id === kb) && d.title.includes(q)).map(d => ({ id: d.doc_id, kb_id: d.kb_id, title: d.title, org_id: d.org_id, latest_v: d.v, active_v: d.v })))
  }
  if (path === '/chats' && method === 'GET') return page(scenario() === 'empty' ? [] : chats.filter(c => c.title.includes(url.searchParams.get('q') || '')).map(({ turns: _, ...c }) => c))
  if (path === '/chats' && method === 'POST') {
    const chat = { id: crypto.randomUUID(), title: body.title, kb_ids: body.kb_ids, updated_at: new Date().toISOString(), turns: [] }
    chats.unshift(chat); return json(chat)
  }
  const chatMatch = path.match(/^\/chats\/([^/]+)(\/turns)?$/)
  if (chatMatch) {
    const chat = chats.find(c => c.id === chatMatch[1])
    if (!chat) return failure('会话不存在', 404)
    if (method === 'DELETE') { chats = chats.filter(c => c.id !== chat.id); return json({ ok: true }) }
    return page(chat.turns)
  }
  if (path === '/ask') {
    if (scenario() === 'unavailable') return failure('链服务暂不可用，未生成可信回答', 503, 'CHAIN_UNAVAILABLE')
    const id = /请假/.test(body.question) ? 'd2' : /实验室/.test(body.question) ? 'd3' : 'd1'
    const matchingKB = id === 'd1' ? 'kb-student' : id === 'd2' ? 'kb-academic' : 'kb-campus'
    const refused = ['refused','empty','processing'].includes(scenario()) || !body.kb_ids.includes(matchingKB) || !/奖学金|申请|材料|请假|实验室/.test(body.question)
    const s = source(id, id === 'd1' ? activeVersion() : 1)
    const answer = { answer_id: crypto.randomUUID(), mode: refused ? 'refused' : 'extract', answer: refused ? '在所选知识库中没有找到通过核验且与问题匹配的有效条文，暂时无法回答。请调整问题或联系相关部门。' : `根据《${s.title}》：\n${s.text} [1]\n\n请以发布部门的现行通知为准。`, sources: refused ? [] : [s], elapsed_ms: 420 }
    if (!new Headers(init.headers).has('X-Mock-Defer-Save')) saveTurn(body, answer as Answer)
    return json(answer)
  }
  const versionMatch = path.match(/^\/documents\/([^/]+)\/versions\/(\d+)(.*)$/)
  if (versionMatch) {
    const [, id, rawV, suffix] = versionMatch, v = Number(rawV)
    if (!['d1','d2','d3'].includes(id) || v < 1 || v > (id === 'd1' ? 2 : 1)) return failure('版本不存在', 404)
    const current = preview(id, v)
    if (suffix === '/verification') return scenario() === 'unavailable' ? failure('链服务暂不可用', 503, 'CHAIN_UNAVAILABLE') : json(check(id, v))
    if (suffix.includes('/proof')) return scenario() === 'unavailable' ? failure('证明服务暂不可用') : json({ doc_id: id, v, chunk: 1, leaf: hashes.leaf, path: [{ side: 'right', hash: hashes.meta }], root: hashes.root, proof_ok: true })
    if (current.version.status !== 'active') return failure('已失效或待审核版本的原文不可见，请查看当前生效版', 403, 'FORBIDDEN')
    if (suffix === '/file') return new Response(current.text, { headers: { 'Content-Type': 'text/plain;charset=utf-8', 'Content-Disposition': `attachment; filename="${id}-v${v}.txt"` } })
    return json(current)
  }
  if (/\/events$/.test(path)) return page([{ action: '发布并审核', actor: '学生处（示例）', occurred_at: '2026-12-01T03:00:00Z', v: Number(url.searchParams.get('v')), ledger: 'local' }])
  return failure(`Mock 尚未提供此接口：${method} ${path}`, 501, 'NOT_IMPLEMENTED')
}
