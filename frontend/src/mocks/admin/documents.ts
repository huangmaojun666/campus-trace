import type { ChainEvent, Preview, Role, Version } from '@/types/api'
import { activeVersion, hashes, preview, scenario } from '../fixtures'

import { readBases } from './kb'

const org = 'student-office'
const fail = (message: string, status: number) => Response.json({
  message, code: status === 409 ? 'VERSION_CONFLICT' : 'MOCK_ERROR', request_id: 'mock-request',
}, { status })
const denied = () => fail('无权操作此版本', 403)
const conflict = () => fail('版本已变化或已有待审稿', 409)
const active = (p: Preview) => p.version.status === 'active' && p.version.sync === 'confirmed'
type MockDocument = Preview & { filename?: string }

// 示例按行比较，跳过相同的结尾并对齐中间的单行增删。正式环境以 D07 返回的差异为准。
function diffLines(before: string, after: string) {
  const lines = (s: string) => s.replace(/^\uFEFF/, '').replace(/(\r\n?|\n)$/, '').split(/\r\n?|\n/)
  const a = lines(before), b = lines(after)
  while (a.length && a.at(-1) === b.at(-1)) {
    a.pop()
    b.pop()
  }
  const changes = []
  let i = 0, j = 0
  while (i < a.length || j < b.length) {
    if (a[i] === b[j]) { i++; j++; continue }
    if (j === b.length || a[i + 1] === b[j]) changes.push({ line: i + 1, before: a[i++], after: '' })
    else if (i === a.length || b[j + 1] === a[i]) changes.push({ line: j + 1, before: '', after: b[j++] })
    else changes.push({ line: j + 1, before: a[i++], after: b[j++] })
  }
  return changes
}

// 同源标签页共享文档，身份仍由各自的 sessionStorage 决定。不同演示场景互不覆盖。
function read(key: string): MockDocument[] {
  const saved = localStorage.getItem(key)
  if (saved) return JSON.parse(saved)
  if (scenario() === 'empty') return []
  const rows = ['d1','d2','d3'].map(id => preview(id, 1))
  if (activeVersion() === 2) {
    const next = preview('d1', 2)
    next.version.reviewed_at = '2026-12-10T03:00:00Z'
    rows.push(next)
  }
  return rows
}

export function documentCounts() {
  const docs = new Map<string, string>()
  for (const { version } of read('zhiyuan.mock.documents.' + scenario())) docs.set(version.doc_id, version.kb_id)
  const counts = new Map<string, number>()
  for (const id of docs.values()) counts.set(id, (counts.get(id) || 0) + 1)
  return counts
}

function save(key: string, rows: MockDocument[], version: Version) {
  try { localStorage.setItem(key, JSON.stringify(rows)) }
  catch { return fail('Mock 存储空间不足，未保存本次操作', 503) }
  return Response.json(version)
}

export async function documentMock(url: URL, path: string, init: RequestInit) {
  const role = new Headers(init.headers).get('Authorization')?.replace('Bearer mock-', '') as Role
  const actor = 'mock-' + role
  const student = role === 'student'
  const key = 'zhiyuan.mock.documents.' + scenario()
  if (student && path.endsWith('/diff')) return denied()
  if (student && !localStorage.getItem(key) && (path === 'ask' || (!init.body && !path.endsWith('/versions')))) return null
  if (scenario() === 'error') return fail('模拟服务暂不可用', 503)
  const write = init.method === 'POST'
  const form = init.body instanceof FormData ? init.body : null
  const file = form?.get('file')
  let text = ''
  if (form) {
    if (role !== 'publisher') return denied()
    if (!(file instanceof File) || !/\.(txt|md|pdf|docx)$/i.test(file.name)) return fail('文件类型不支持', 415)
    if (file.size > 2097152) return fail('文件超过 2 MiB', 413)
    if (/\.(txt|md)$/i.test(file.name)) {
      // 保留 UTF-8 文件头、换行和空白，供原件下载使用。
      try { text = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(await file.arrayBuffer()) }
      catch { return fail('请上传 UTF-8 文本', 422) }
      if (!text.trim()) return fail('正文为空', 422)
    }
  }
  const rows = read(key)
  const params = Object.fromEntries(url.searchParams)
  function page<T>(items: T[]) {
    const n = Number(params.page || 1), size = Number(params.size || 20)
    return Response.json({ items: items.slice((n - 1) * size, n * size), page: n, size, total: items.length })
  }
  if (path === 'ask') {
    const { question, kb_ids } = JSON.parse(String(init.body))
    if (scenario() !== 'normal' || /请假|实验室/.test(question) || !/奖学金|申请|材料/.test(question) || !kb_ids.includes('kb-student')) return null
    const item = rows.find(p => p.version.doc_id === 'd1' && active(p))
    if (item?.version.v === 1) return null
    const answer_id = crypto.randomUUID()
    if (!item) return Response.json({ answer_id, mode: 'refused', answer: '当前没有生效的奖学金制度。', sources: [], elapsed_ms: 220 })
    const { doc_id, v, title, org_name } = item.version
    const excerpt = item.text.trim().split('\n')[0]
    return Response.json({ answer_id, mode: 'extract', answer: '根据《' + title + '》：' + excerpt + ' [1]', elapsed_ms: 220,
      sources: [{ doc_id, v, title, org_name, chunk: 1, text: excerpt, score: 0.87, verified: true, ledger: 'local' }] })
  }
  const [, id, resource, rawV, suffix] = path.split('/')
  const visible = rows.filter(p => student || role === 'admin' || p.version.org_id === org)
  if (!id && !write) {
    const docs = []
    for (const doc_id of new Set(visible.map(p => p.version.doc_id))) {
      const list = visible.filter(p => p.version.doc_id === doc_id && (!student || active(p)))
      const last = list.at(-1)?.version
      if (!last || (params.status && !list.some(p => p.version.status === params.status))) continue
      const { title, kb_id, org_id, v } = last
      if ((params.kb_id && kb_id !== params.kb_id) || (params.org_id && org_id !== params.org_id) || !title.includes(params.q || '')) continue
      docs.push({ id: doc_id, title, kb_id, org_id, latest_v: v, active_v: list.find(active)?.version.v })
    }
    return page(docs.reverse())
  }
  const history = visible.filter(p => p.version.doc_id === id)
  const last = history.at(-1)?.version
  if (id && !last) return fail('文档不存在或不可见', 404)
  if (write && scenario() === 'unavailable') return fail('链服务暂不可用，未登记', 503)
  if (write && (!id || (resource === 'versions' && !rawV))) {
    if (role !== 'publisher' || !form) return denied()
    if (last && (Number(form.get('base_v')) !== last.v || history.some(p => p.version.status === 'pending' || p.version.sync === 'processing'))) return conflict()
    const title = last?.title || String(form.get('title') || '').trim()
    const base = readBases().find(k => k.id === (last?.kb_id || form.get('kb_id')) && k.enabled && k.org_id === org)
    if (!base || !title) return fail('请检查标题和所属知识库', 422)
    const version: Version = {
      doc_id: id || crypto.randomUUID(), v: (last?.v || 0) + 1, title, kb_id: base.id, org_id: org, org_name: '学生处',
      author_id: actor, status: 'pending', sync: scenario() === 'processing' ? 'processing' : 'confirmed',
      file_hash: hashes.file, merkle_root: hashes.root, meta_hash: hashes.meta, created_at: new Date().toISOString(),
    }
    rows.push({ version, text, filename: file instanceof File ? file.name : undefined,
      chunk_count: text ? text.trim().split('\n').length : 0 })
    return save(key, rows, version)
  }
  if (resource === 'diff') {
    const from_v = Number(params.from_v), to_v = Number(params.to_v)
    if (![from_v, to_v].every(v => Number.isInteger(v) && v >= 1)) return fail('版本号无效', 422)
    if (from_v === to_v) return fail('请选择两个不同版本', 400)
    const first = history.find(p => p.version.v === from_v)
    const second = history.find(p => p.version.v === to_v)
    if (!first || !second) return fail('文档版本不存在或不可见', 404)
    if (!first.text || !second.text) return fail('Mock 仅支持比较 TXT 和 MD 正文', 422)
    return Response.json({ from_v, to_v, changes: diffLines(first.text, second.text) })
  }
  if (resource === 'events' && !student) {
    if (scenario() === 'unavailable') return fail('链服务暂不可用', 503)
    const events: ChainEvent[] = []
    for (const { version } of history) {
      const { v, status, author_id, created_at, reviewer_id, reviewed_at } = version
      if (version.sync !== 'confirmed') continue
      events.push({ v, action: '登记', actor: author_id, occurred_at: created_at, ledger: 'local' })
      if (reviewer_id && reviewed_at) {
        const action = status === 'rejected' ? '驳回' : status === 'revoked' ? '废止' : '通过'
        events.push({ v, action, actor: reviewer_id, occurred_at: reviewed_at, ledger: 'local' })
      }
      if (status === 'expired') {
        const next = history.find(p => p.version.v > v && ['expired','active','revoked'].includes(p.version.status))?.version
        if (next?.reviewed_at && next.reviewer_id)
          events.push({ v, action: '已替换', actor: next.reviewer_id, occurred_at: next.reviewed_at, ledger: 'local' })
      }
    }
    return page(events.filter(e => !params.v || e.v === Number(params.v)).reverse()
      .sort((a,b) => Date.parse(b.occurred_at) - Date.parse(a.occurred_at)))
  }
  if (resource !== 'versions') return null
  if (!rawV) return student ? denied() : page(history.map(p => p.version))
  const item = history.find(p => p.version.v === Number(rawV))
  if (!item) return fail('版本不存在', 404)
  const version = item.version
  if (suffix === 'review' && write) {
    if (role !== 'reviewer' || version.org_id !== org || version.author_id === actor) return denied()
    const { action, comment } = JSON.parse(String(init.body))
    if (!['approve','reject','revoke'].includes(action) || !comment?.trim()) return fail('请检查审核操作和意见', 422)
    if (version.sync !== 'confirmed' || version.status !== (action === 'revoke' ? 'active' : 'pending')) return conflict()
    const old = history.find(active)
    if (action === 'approve' && old) old.version.status = 'expired'
    version.status = action === 'approve' ? 'active' : action === 'reject' ? 'rejected' : 'revoked'
    Object.assign(version, { reviewer_id: actor, comment, reviewed_at: new Date().toISOString() })
    return save(key, rows, version)
  }
  if (student && !active(item)) return denied()
  if (!suffix) return Response.json({ version, text: item.text.trim(), chunk_count: item.chunk_count })
  if (scenario() === 'unavailable') return fail('链服务暂不可用', 503)
  if (suffix === 'verification') return Response.json({
    doc_id: id, v: version.v, ledger: 'local', status: version.status, eligible: active(item),
    approved: ['active','expired','revoked'].includes(version.status),
    file_ok: true, root_ok: true, metadata_ok: true, issuer_ok: true, checked_at: new Date().toISOString(), reasons: active(item) ? [] : ['inactive'],
  })
  if (suffix === 'file') {
    if (!item.text) return fail('Mock 未保存 PDF 或 DOCX 原件，请在真实环境下载', 422)
    const filename = item.filename || id + '-v' + rawV + '.txt'
    return new Response(item.text, { headers: {
      'Content-Type': /\.md$/i.test(filename) ? 'text/markdown;charset=utf-8' : 'text/plain;charset=utf-8',
      'Content-Disposition': "attachment; filename*=UTF-8''" + encodeURIComponent(filename),
    } })
  }
  if (suffix === 'chunks') {
    const chunk = Number(path.split('/')[5])
    if (!Number.isInteger(chunk) || chunk < 1 || chunk > item.chunk_count) return fail('片段不存在', 404)
    return Response.json({ doc_id: id, v: version.v, chunk, leaf: hashes.leaf,
      path: item.chunk_count === 1 ? [] : [{ side: chunk % 2 ? 'right' : 'left', hash: hashes.meta }],
      root: hashes.root, proof_ok: true })
  }
  return null
}
