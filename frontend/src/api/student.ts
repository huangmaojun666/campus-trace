import { isLegacy } from '@/config'
import { request, errorText, ApiError, type RequestOptions } from './request'
import { downloadFilename } from '@/utils/download'
import type { KB, Document, Page, LegacyRecord, Preview, Answer, AskInput, Source, Check, Proof, ChainEvent, Tx, SourceDetail, SourceRef } from '@/types/api'

const encode = encodeURIComponent
export async function allPages<T>(path: string, query: Record<string, string | number | boolean | undefined> = {}, options: Pick<RequestOptions, 'silent'> = {}): Promise<T[]> {
  const items: T[] = []
  let page = 1
  while (true) {
    const result = await request<Page<T>>(path, { ...options, query: { ...query, page, size: 100 } })
    items.push(...result.items)
    if (items.length >= result.total || !result.items.length) return items
    if (++page > 100) throw new Error('数据超过 10000 条，请缩小筛选范围')
  }
}
async function legacyList() { return request<{ ledger: 'local' | 'fisco'; items: LegacyRecord[] }>('/documents', { prefix: '/api' }) }
function legacyPreview(row: LegacyRecord): Preview {
  return { text: row.preview || '', chunk_count: (row.preview || '').split('\n').filter(Boolean).length, version: {
    doc_id: row.id, v: row.v, title: row.title, kb_id: 'legacy', org_id: '', org_name: row.org,
    author_id: row.author, status: row.status, sync: 'confirmed', file_hash: row.file_hash,
    merkle_root: row.merkle, meta_hash: row.meta_hash, created_at: row.created.replace(' ', 'T') + 'Z', reviewer_id: row.reviewer || undefined,
  } }
}
export async function getKBs(): Promise<KB[]> {
  if (!isLegacy) return (await allPages<KB>('/knowledge-bases', { enabled: true })).filter(kb => kb.enabled)
  const data = await legacyList()
  return [{ id: 'legacy', name: '校园制度库', category: '全部制度', org_id: '', enabled: true, document_count: data.items.filter(d => d.status === 'active' && d.valid).length }]
}
export async function getKB(id: string): Promise<KB> {
  if (!isLegacy) return request<KB>(`/knowledge-bases/${encode(id)}`)
  const kb = (await getKBs()).find(k => k.id === id)
  if (!kb) throw new ApiError(404, 'NOT_FOUND', '知识库不存在')
  return kb
}
export async function getDocuments(kb_id?: string, q?: string): Promise<Document[]> {
  if (!isLegacy) return (await allPages<Document>('/documents', { kb_id, q, status: 'active' })).filter(d => !!d.active_v)
  const data = await legacyList()
  return data.items.filter(d => d.status === 'active' && d.valid && (!q || d.title.includes(q))).map(d => ({ id: d.id, kb_id: 'legacy', title: d.title, org_id: d.org, latest_v: d.v, active_v: d.v }))
}
export async function ask(input: AskInput, signal?: AbortSignal): Promise<Answer> {
  if (!isLegacy) return request<Answer>('/ask', { method: 'POST', body: input, signal, timeout: 60000 })
  const start = performance.now()
  const data = await request<{ mode: string; answer: string; sources: LegacyRecord[] }>('/ask', { prefix: '/api', method: 'POST', body: { question: input.question }, signal, timeout: 60000 })
  const sources: Source[] = data.sources.map(s => ({ doc_id: s.id, v: s.v, chunk: s.chunk || 1, title: s.title, org_name: s.org, text: s.text || '', score: s.score || 0, verified: s.valid && s.status === 'active', ledger: 'local' }))
  return { answer_id: crypto.randomUUID(), mode: data.mode === '拒答' ? 'refused' : data.mode === '模型生成' ? 'generated' : 'extract', answer: data.answer, sources: data.mode === '拒答' ? [] : sources, elapsed_ms: Math.round(performance.now() - start) }
}
export async function getSourceDetail(ref: SourceRef): Promise<SourceDetail> {
  const result: SourceDetail = { preview: null, check: null, proof: null, events: [], tx: null, notices: [] }
  if (isLegacy) {
    const data = await legacyList()
    const row = data.items.find(d => d.id === ref.doc_id && d.v === ref.v)
    if (!row || row.status !== 'active' || !row.valid) throw new ApiError(404, 'NOT_VISIBLE', '该版本已失效、不可见或不再通过校验；请重新提问获取当前依据')
    result.preview = legacyPreview(row)
    result.check = { doc_id: row.id, v: row.v, ledger: data.ledger, status: row.status, eligible: row.valid && row.status === 'active', file_ok: row.actual_hash === row.file_hash, root_ok: row.actual_root === row.merkle, metadata_ok: row.valid, issuer_ok: !!row.author, approved: !!row.reviewer, checked_at: new Date().toISOString(), reasons: [] }
    result.notices = ['当前 v0 接口只返回摘要比对结果，不提供独立身份核验、Merkle 证明路径、事件及链上回执。', '本地模拟账本与业务数据共用数据库，不代表联盟链共识。']
    return result
  }
  const path = `/documents/${encode(ref.doc_id)}/versions/${ref.v}`
  const responses = await Promise.allSettled([
    request<Preview>(path, { silent: true }),
    request<Check>(`${path}/verification`, { silent: true }),
    request<Proof>(`${path}/chunks/${ref.chunk || 1}/proof`, { silent: true }),
    allPages<ChainEvent>(`/documents/${encode(ref.doc_id)}/events`, { v: ref.v }, { silent: true }),
  ])
  const [preview, check, proof, events] = responses
  if (preview.status === 'fulfilled') result.preview = preview.value
  if (check.status === 'fulfilled') result.check = check.value
  if (proof.status === 'fulfilled') result.proof = proof.value
  if (events.status === 'fulfilled') result.events = events.value
  responses.forEach((r, i) => { if (r.status === 'rejected') result.notices.push(`${['正文','当前核验','证明路径','事件记录'][i]}：${errorText(r.reason)}`) })
  const hash = result.check?.tx_hash || result.preview?.version.tx_hash
  if (hash && result.check?.ledger === 'fisco') {
    try { result.tx = await request<Tx>(`/chain/transactions/${encode(hash)}`, { silent: true }) }
    catch (error) { result.notices.push(`交易回执：${errorText(error)}`) }
  }
  return result
}
export async function downloadSource(ref: SourceRef) {
  const response = await request<Response>(`/documents/${encode(ref.doc_id)}/versions/${ref.v}/file`, { responseType: 'response' })
  const blob = await response.blob()
  const url = URL.createObjectURL(blob)
  const fallback = `${ref.doc_id}-v${ref.v}${blob.type.includes('pdf') ? '.pdf' : blob.type.startsWith('text/') ? '.txt' : ''}`
  const link = document.createElement('a'); link.href = url; link.download = downloadFilename(response.headers.get('Content-Disposition'), fallback); link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
