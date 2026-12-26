import { request } from '@/api/request'
import { allPages } from '@/api/student'
import type { Document, KB, Page, Preview, Status, Version } from '@/types/api'

const versionsPath = (id: string) => '/documents/' + encodeURIComponent(id) + '/versions'
export const versions = (id: string) => allPages<Version>(versionsPath(id))
export const preview = (id: string, v: number) => request<Preview>(versionsPath(id) + '/' + v)
export interface LineChange { line: number; before: string; after: string }
interface VersionDiff { from_v: number; to_v: number; changes: LineChange[] }
export async function compareVersions(id: string, from_v: number, to_v: number) {
  const result = await request<VersionDiff>('/documents/' + encodeURIComponent(id) + '/diff', { query: { from_v, to_v } })
  if (result.from_v !== from_v || result.to_v !== to_v || !Array.isArray(result.changes))
    throw new Error('返回的差异与所选版本不符，请刷新后重试')
  return result.changes
}

export const enabledBases = async (org_id: string) =>
  (await allPages<KB>('/knowledge-bases', { org_id, enabled: true })).filter(k => k.enabled && k.org_id === org_id)

export async function documents(query: { q: string; status: Status | ''; page: number; size: number; org_id?: string }) {
  const page = await request<Page<Document>>('/documents', { query: {...query, summary:true} })
  const items = page.items.map(doc => {
    if (!doc.summary?.length) throw new Error('缺少文档版本摘要，请刷新后重试')
    const history = doc.summary
    // 后端按文档锁定写操作，任一版本尚未对账都不能继续换版或审核。
    const unconfirmed = history.find(v => v.sync !== 'confirmed')
    return { ...doc, history, unconfirmed, latest: history.find(v => v.v === doc.latest_v),
      active: history.find(v => v.v === doc.active_v) }
  })
  return { ...page, items }
}

export function upload(file: File, target: Document | { kb_id: string; title: string }) {
  const body = new FormData()
  body.set('file', file)
  if ('id' in target) {
    body.set('base_v', String(target.latest_v))
    return request<Version>(versionsPath(target.id), { method: 'POST', body })
  }
  body.set('kb_id', target.kb_id)
  body.set('title', target.title.trim())
  return request<Version>('/documents', { method: 'POST', body })
}

export type Action = 'approve' | 'reject' | 'revoke'
export function review(version: Version, action: Action, comment: string) {
  return request<Version>(versionsPath(version.doc_id) + '/' + version.v + '/review', {
    method: 'POST', body: { action, comment: comment.trim() },
  })
}

export type UploadPreview = {
  chunks:string[]; digest:string; duplicate?:{title:string; v:number}; base_v?:number; previous:string[]
}
export async function inspectUpload(file:File, id?:string) {
  const body = new FormData()
  body.set('file', file)
  if (id) body.set('doc_id', id)
  return request<UploadPreview>('/documents/preview', { method:'POST', body })
}
export function publicationSummary() {
  return request<Record<'active'|'pending'|'rejected'|'processing'|'failed'|'revoked',number>>('/documents/publication-summary')
}
export function reviewQueue() {
  return request<{pending:number; today:number; rejected:number; failed:number}>('/documents/queue')
}
