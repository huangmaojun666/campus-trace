import { request, ApiError } from './request'
import { readSSE } from './sse'
import type { Answer, AskInput } from '@/types/api'

export function answerFrom(value: unknown): Answer {
  const result = value as Answer | null
  const invalid = () => new ApiError(502, 'INVALID_ANSWER', '问答接口返回格式不完整，请联系接口负责人')
  if (!result || typeof result.answer_id !== 'string' || typeof result.answer !== 'string' ||
      !['extract','generated','refused'].includes(result.mode) || !Array.isArray(result.sources) ||
      !Number.isFinite(result.elapsed_ms) || result.elapsed_ms < 0) throw invalid()
  if (result.mode === 'refused') return { ...result, sources: [] }
  for (const source of result.sources) {
    if (!source || typeof source.doc_id !== 'string' || !source.doc_id ||
        !Number.isSafeInteger(source.v) || source.v < 1 || !Number.isSafeInteger(source.chunk) || source.chunk < 1 ||
        typeof source.title !== 'string' || typeof source.org_name !== 'string' || typeof source.text !== 'string' ||
        typeof source.verified !== 'boolean' || !['local','fisco'].includes(source.ledger) || !Number.isFinite(source.score)) throw invalid()
  }
  return result
}

export async function askStream(input: AskInput, onDelta: (text: string) => void, signal?: AbortSignal, progress?: (count: number) => void): Promise<Answer> {
  const controller = new AbortController()
  const abort = () => controller.abort(signal?.reason)
  if (signal?.aborted) abort(); else signal?.addEventListener('abort', abort, { once: true })
  const timer = setTimeout(() => controller.abort(new DOMException('问答超时，请重试', 'TimeoutError')), 60000)
  try {
    const response = await request<Response>('/ask/stream', {
      method: 'POST', body: progress ? { ...input, progress:true } : input, responseType: 'response', signal: controller.signal, timeout: 60000,
      headers: { Accept: 'text/event-stream' },
    })
    const requestId = response.headers.get('X-Request-ID') || ''
    if (!response.headers.get('Content-Type')?.includes('text/event-stream') || !response.body) {
      throw new ApiError(502, 'INVALID_STREAM', '问答服务没有返回约定的流式响应', requestId)
    }
    for await (const event of readSSE(response.body, controller.signal)) {
      if (!['delta','done','error','progress'].includes(event.event)) continue
      let data: Record<string, unknown>
      try { data = JSON.parse(event.data); if (!data || typeof data !== 'object') throw new Error() }
      catch { throw new ApiError(502, 'INVALID_STREAM', '流式响应格式错误，请重新提问', requestId) }
      if (event.event === 'progress') {
        if (typeof data.verified === 'number') progress?.(data.verified)
        continue
      }
      if (event.event === 'error') {
        const code = typeof data.code === 'string' ? data.code : 'STREAM_ERROR'
        const status = /^HTTP_\d{3}$/.test(code) ? Number(code.slice(5)) : code === 'MODEL_ERROR' ? 502 : 503
        throw new ApiError(status, code, typeof data.message === 'string' ? data.message : '回答生成失败', typeof data.request_id === 'string' ? data.request_id : requestId)
      }
      if (event.event === 'done') return answerFrom(data)
      if (typeof data.text !== 'string') throw new ApiError(502, 'INVALID_STREAM', '流式片段缺少文本', requestId)
      onDelta(data.text)
    }
    throw new ApiError(502, 'INCOMPLETE_STREAM', '连接在完整回答到达前中断，请重新提问', requestId)
  } finally {
    clearTimeout(timer)
    signal?.removeEventListener('abort', abort)
  }
}
