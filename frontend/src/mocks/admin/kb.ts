import type { KB } from '@/types/api'
import { kbs, scenario } from '../fixtures'

const key = () => 'zhiyuan.mock.kb.' + scenario()
export function readBases(): KB[] {
  const saved = localStorage.getItem(key())
  return saved ? JSON.parse(saved) : scenario() === 'empty' ? [] : [...kbs]
}

export function kbMock(url: URL, init: RequestInit, counts: Map<string, number>) {
  const fail = (message: string, status: number) => Response.json({ message, request_id: 'mock-kb' }, { status })
  if (scenario() === 'error') return fail('模拟服务暂不可用', 503)
  const rows = readBases().map(k => ({ ...k, document_count: counts.get(k.id) || 0 }))
  const id = decodeURIComponent(url.pathname.split('/knowledge-bases/')[1] || '')
  const row = rows.find(k => k.id === id)
  const method = init.method || 'GET'
  if (id && !row) return fail('知识库不存在', 404)
  if (method === 'GET') {
    if (row) return Response.json(row)
    const { q, category, org_id, enabled, page, size } = Object.fromEntries(url.searchParams)
    const items = rows.filter(k => (!q || k.name.includes(q)) && (!category || k.category === category)
      && (!org_id || k.org_id === org_id) && (!enabled || String(k.enabled) === enabled))
    const n = Number(page || 1), limit = Number(size || 20)
    return Response.json({ items: items.slice((n - 1) * limit, n * limit), page: n, size: limit, total: items.length })
  }
  const role = new Headers(init.headers).get('Authorization')?.replace('Bearer mock-', '')
  const org = 'student-office'
  if ((role !== 'admin' && role !== 'publisher') || (row && row.org_id !== org)) return fail('无权管理此知识库', 403)
  function save(result: unknown) {
    try { localStorage.setItem(key(), JSON.stringify(rows)) }
    catch { return fail('Mock 存储空间不足', 503) }
    return Response.json(result)
  }
  if (method === 'DELETE' && row) {
    if (role !== 'admin') return fail('仅管理员可删除知识库', 403)
    if (row.document_count) return fail('知识库仍有文档', 409)
    rows.splice(rows.indexOf(row), 1)
    return save({ ok: true })
  }
  const body = JSON.parse(String(init.body))
  const name = (body.name ?? row?.name)?.trim(), category = (body.category ?? row?.category)?.trim()
  if (!name || !category) return fail('名称和类别不能为空', 422)
  if (method === 'PATCH' && row) {
    Object.assign(row, { name, category, enabled: body.enabled ?? row.enabled })
    return save(row)
  }
  if (method !== 'POST' || id) return fail('请求方式错误', 405)
  if (body.org_id !== org) return fail('只能新建本机构知识库', 403)
  const created = { id: crypto.randomUUID(), org_id: org, name, category, enabled: true, document_count: 0 }
  rows.unshift(created)
  return save(created)
}
