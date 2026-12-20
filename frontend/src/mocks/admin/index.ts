import type { Audit, Org } from '@/api/admin'
import type { User } from '@/types/api'
import { experimentMock } from './experiments'
import { scenario } from '../fixtures'
import { kbMock, readBases } from './kb'
import { documentMock, documentCounts } from './documents'

const orgs: Org[] = [
  { id: 'student-office', name: '学生处', enabled: true },
  { id: 'academic', name: '教务处', enabled: true },
  { id: 'cs', name: '计算机学院', enabled: true },
  { id: 'library', name: '图书馆', enabled: true },
]
const accounts: User[] = [
  { id: 'mock-admin', username: 'admin', display_name: '管理端开发者', role: 'admin', org_id: 'student-office', enabled: true },
  { id: 'mock-reviewer', username: 'reviewer', display_name: '审核员', role: 'reviewer', org_id: 'academic', enabled: true },
]
const history: Audit[] = []
function record(action: string, target: string) {
  const id = String(history.length + 1)
  history.unshift({ id, action, target, actor_id: 'mock-admin', created_at: new Date().toISOString(), result: 'ok', request_id: 'mock-request-' + id })
}
record('login', 'mock-admin')

export async function adminMock(raw: string, init: RequestInit): Promise<Response | null> {
  const url = new URL(raw, 'http://mock.local')
  const path = url.pathname.replace('/api/v1/', '')
  if (path === 'experiments' || path.startsWith('experiments/')) return experimentMock(path, init)
  if (path === 'knowledge-bases' || path.startsWith('knowledge-bases/')) return kbMock(url, init, documentCounts())
  if (path === 'ask' && init.body) {
    const { kb_ids } = JSON.parse(String(init.body))
    if (readBases().some(k => !k.enabled && kb_ids.includes(k.id))) {
      return Response.json({ message: '知识库已停用，请重新选择', request_id: 'mock-kb' }, { status: 409 })
    }
  }
  if (path === 'ask' || path === 'documents' || path.startsWith('documents/')) return documentMock(url, path, init)
  if (!/^(dashboard|chain\/(nodes|overview|blocks|transactions)|audit-logs|users|orgs)(\/[^/]+)?$/.test(path)) return null
  const fail = (message: string, status = 409) => Response.json({ message, request_id: 'mock-request' }, { status })
  if (scenario() === 'unavailable' && path.startsWith('chain/')) {
    return Response.json({ code: 'CHAIN_UNAVAILABLE', message: '模拟服务暂不可用，请检查链连接后重试', request_id: 'mock-request' }, { status: 503 })
  }
  if (scenario() === 'error') return fail('模拟服务暂不可用，请检查链连接后重试', 503)
  const params = Object.fromEntries(url.searchParams)
  const empty = scenario() === 'empty'
  function page<T>(rows: T[]) {
    const n = Number(params.page || 1), size = Number(params.size || 20)
    return Response.json({ items: rows.slice((n - 1) * size, n * size), total: rows.length, page: n, size })
  }
  if (path === 'dashboard') {
    const days = Number(params.days || 7)
    const daily = Array.from({ length: days }, (_, i) => ({
      date: new Date(Date.now() - (days - i - 1) * 86400000).toISOString().slice(0, 10),
      questions: empty ? 0 : [25, 42, 30, 64, 48, 52, 38][i % 7], blocked: empty ? 0 : i % 5, documents: 0,
    }))
    const questions = daily.reduce((sum, d) => sum + d.questions, 0)
    const blocked = daily.reduce((sum, d) => sum + d.blocked, 0)
    const by_org = empty ? [] : orgs.slice(0, 3).map((o, i) => ({ org_name: o.name, count: [18, 12, 6][i] }))
    return Response.json({ daily, by_org, documents: empty ? 0 : 36, chunks: empty ? 0 : 245,
      questions, blocked, checks: questions * 2, verified: questions * 2 - blocked })
  }
  if (path === 'chain/nodes') return page(empty ? [] : orgs.slice(0, 3).map((o, i) => ({
    id: 'mock-node-' + i, org_name: o.name, height: i === 2 ? -1 : 125,
    online: i !== 2, peers: i === 2 ? [] : ['mock-node-' + (1 - i)],
  })))
  if (path.startsWith('chain/')) {
    const contract = '0x' + 'ab'.repeat(20)
    const hashes = ['0x' + '1a'.repeat(32), '0x' + '2b'.repeat(32)]
    if (path === 'chain/overview') return Response.json({
      ledger: 'fisco', chain_id: 'mock-chain', group_id: '1', contract,
      height: empty ? 0 : 125, nodes_online: empty ? 0 : 2, tx_count: empty ? 0 : hashes.length,
    })
    const rows = Array.from({ length: empty ? 0 : 126 }, (_, i) => ({
      number: 125 - i, hash: '0x' + (126 - i).toString(16).padStart(64, '0'),
      timestamp: new Date(Date.UTC(2026, 5, 1, 8, -i)).toISOString(),
      tx_hashes: hashes[i] ? [hashes[i]] : [],
    }))
    if (path === 'chain/blocks') return page(params.number === undefined ? rows : rows.filter(b => b.number === Number(params.number)))
    const hash = decodeURIComponent(path.slice('chain/transactions/'.length)).toLowerCase()
    const block = rows.find(b => b.tx_hashes.includes(hash))
    if (!block) return fail('未找到对应的交易回执', 404)
    const actor = '0x' + 'cd'.repeat(20), success = hash === hashes[0]
    const event = (v: number, action: string) => ({
      action, actor, occurred_at: block.timestamp, v, ledger: 'fisco', tx_hash: hash, block_number: block.number,
    })
    const events = scenario() === 'revised' ? [event(1, '已替换'), event(2, '通过')] : [event(1, '登记')]
    return Response.json({ hash, contract, actor, block_number: block.number, success, events: success ? events : [] })
  }
  if (path === 'audit-logs') return page(empty ? [] : history.filter(r =>
    (!params.actor_id || r.actor_id === params.actor_id) && (!params.target || r.target === params.target)
    && (!params.since || r.created_at >= params.since) && (!params.until || r.created_at < params.until)))
  const [resource, id] = path.split('/')
  const isOrg = resource === 'orgs'
  if (!isOrg && new Headers(init.headers).get('Authorization') !== 'Bearer mock-admin') return fail('仅管理员可管理账号', 403)
  if (init.method === 'POST' || init.method === 'PATCH') {
    const body = JSON.parse(String(init.body))
    delete body.password
    if (!isOrg && 'account' in body) {
      if (!body.account?.trim()) return fail('请提供有效的链账户地址', 400)
      if (accounts.some(u => u.id !== id && u.account === body.account)) return fail('链账户地址已使用')
    }
    const rows = isOrg ? orgs : accounts
    if (id) {
      const row = rows.find(r => r.id === id)
      if (!row) return fail('记录不存在', 404)
      Object.assign(row, body)
      record(isOrg ? 'org.update' : 'user.update', id)
      return Response.json(row)
    }
    if (isOrg ? orgs.some(o => o.name === body.name) : accounts.some(u => u.username === body.username)) return fail('名称已存在')
    const row = { ...body, id: 'mock-' + resource + rows.length, enabled: true }
    rows.push(row)
    record(isOrg ? 'org.create' : 'user.create', row.id)
    return Response.json(row)
  }
  if (isOrg) return page(orgs)
  return page(empty ? [] : accounts.filter(u => (!params.q || u.username.includes(params.q) || u.display_name.includes(params.q))
    && (!params.role || u.role === params.role) && (!params.org_id || u.org_id === params.org_id)))
}
