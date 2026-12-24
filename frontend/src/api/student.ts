import { request, errorText, type RequestOptions } from './request'
import { downloadFilename } from '@/utils/download'
import { answerFrom } from './qa'
import type { KB, Document, Page, Preview, Answer, AskInput, Check, Proof, ChainEvent, SourceDetail, SourceRef } from '@/types/api'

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
export async function getKBs(): Promise<KB[]> {
  return (await allPages<KB>('/knowledge-bases', { enabled: true })).filter(kb => kb.enabled)
}
export const getOrganizations = () => allPages<{ id: string; name: string; enabled: boolean }>('/orgs')
export async function getKB(id: string): Promise<KB> {
  return request<KB>(`/knowledge-bases/${encode(id)}`)
}
export async function getDocuments(kb_id?: string, q?: string, suggest?: boolean): Promise<Document[]> {
  return (await allPages<Document>('/documents', { kb_id, q, suggest, status: 'active' })).filter(d => !!d.active_v)
}
export async function ask(input: AskInput, signal?: AbortSignal): Promise<Answer> {
  return answerFrom(await request<Answer>('/ask', { method: 'POST', body: input, signal, timeout: 60000 }))
}
export async function getSourceDetail(ref: SourceRef): Promise<SourceDetail> {
  const result: SourceDetail = { preview: null, check: null, proof: null, events: [], tx: null, notices: [] }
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
  // 交易由两端共用的 TxDetail 按当前核验模式获取，避免重复请求 B04。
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
