import { request } from '@/api/request'
import { isMock } from '@/config'
import type { Source, Page } from '@/types/api'

export const scenes = { normal: '正常问答', file: '文件篡改', chunk: '片段篡改', version: '版本更新', pending: '新版待审', unknown: '无依据' }
export const methods = { plain: 'A · 普通 RAG', central: 'B · 数据库校验', chain: 'C · 联盟链校验' }
export const statuses = { queued: '排队中', running: '运行中', succeeded: '已完成', failed: '失败' }
export type Scene = keyof typeof scenes
export type Group = keyof typeof methods
const groupOrder = Object.keys(methods) as Group[]
export interface Trial { dataset_id: string; scenes: Scene[]; groups: Group[]; repeats: number; top_k: number; seed: number }
export const defaults: Trial = {
  dataset_id: 'campus-v1', scenes: Object.keys(scenes) as Scene[], groups: isMock ? groupOrder : ['plain', 'central'],
  repeats: 3, top_k: 3, seed: 42,
}
export interface Run {
  id: string; status: keyof typeof statuses; config: Trial; completed: number; total: number; created_at: string; error?: string
}
export interface Metric {
  group: Group; scene: Scene; evaluated: number; invalid_citations: number; citation_count: number
  correct: number; refused: number; mean_ms: number; p95_ms: number
}
export interface Sample {
  case_id: string; group: Group; scene: Scene; repeat: number; answer: string; expected: string
  citations: Source[]; elapsed_ms: number; refused: boolean
}
export interface Result { run: Run; metrics: Metric[]; samples: Sample[] }
const path = (id: string) => '/experiments/' + encodeURIComponent(id)
export const experiments = {
  list: (page = 1) => request<Page<Run>>('/experiments', { query: { page, size: 20 } }),
  start: (config: Trial) => request<Run>('/experiments', {
    method: 'POST', body: { ...config, groups: groupOrder.filter(g => config.groups.includes(g)) },
  }),
  detail: (id: string) => request<Result>(path(id)),
  csv: (id: string) => request<Blob>(path(id) + '/export', { responseType: 'blob' }),
}
