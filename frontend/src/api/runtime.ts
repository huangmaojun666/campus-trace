import { request, ApiError } from './request'

export interface RuntimeInfo {
  personal?: boolean
  ledger: 'local' | 'fisco'
  generation: 'extract' | 'configured' | 'incomplete'
  model: string | null
  retrieval: 'keyword' | 'hybrid' | 'bm25'
  embedding_model: string | null
}
export function runtimeFrom(value: unknown): RuntimeInfo {
  const info = value as RuntimeInfo | null
  if (!info || !['local','fisco'].includes(info.ledger) || !['extract','configured','incomplete'].includes(info.generation)
    || !['keyword','hybrid','bm25'].includes(info.retrieval) || !(info.model === null || typeof info.model === 'string')
    || !(info.embedding_model === null || typeof info.embedding_model === 'string')
    || (info.generation === 'configured' && !info.model?.trim()) || (info.retrieval === 'hybrid' && !info.embedding_model?.trim())) {
    throw new ApiError(502, 'INVALID_RUNTIME', '运行配置格式不完整，请联系后端负责人')
  }
  return info
}
export const getRuntime = async (signal?: AbortSignal) => runtimeFrom(await request<unknown>('/runtime', { signal, silent: true, timeout: 8000 }))

export function runtimeSummary(info: RuntimeInfo): string {
  const ledger = info.ledger === 'fisco' ? 'FISCO BCOS' : '本地模拟账本'
  const answer = /rerank|embedding/i.test(info.model || '') ? '请检查生成模型类型'
    : info.generation === 'extract' ? '原文摘录（未启用生成模型）'
    : info.generation === 'incomplete' ? '生成模型配置不完整'
    : `生成模型已配置：${info.model}`
  const retrieval = info.retrieval === 'hybrid' ? `混合检索：${info.embedding_model}` : info.retrieval === 'bm25' ? 'BM25 检索' : '关键词检索'
  return `${ledger} · ${answer} · ${retrieval}`
}
