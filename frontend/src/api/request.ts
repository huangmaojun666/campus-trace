import { sessionKey } from '@/config'

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public request_id = '') { super(message); this.name = 'ApiError' }
}
export interface RequestOptions extends Omit<RequestInit, 'body'> {
  body?: unknown; query?: Record<string, string | number | boolean | undefined>;
  responseType?: 'json' | 'blob' | 'response'; prefix?: '/api/v1' | '/api'; timeout?: number; silent?: boolean
}
let handlers: { unauthorized?: () => void; forbidden?: (error: ApiError) => void } = {}
export function configureRequest(value: typeof handlers) { handlers = value }
export function token(): string {
  try {
    const value = JSON.parse(sessionStorage.getItem(sessionKey) || 'null')
    return value && value.expires_at > Date.now() ? value.access_token : ''
  } catch { return '' }
}
export function errorText(error: unknown) {
  if (error instanceof ApiError) {
    const generic404 = error.status === 404 && /^(not found|请求失败（404）)$/i.test(error.message.trim())
    const message = generic404
      ? '未找到接口或资源（404）。后端可能尚未实现或部署此接口，请确认服务版本和请求地址后重试。'
      : error.message
    return message + (error.request_id ? `（请求编号：${error.request_id}）` : '')
  }
  return error instanceof Error ? error.message : '操作失败，请稍后重试'
}
export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { body, query, responseType = 'json', prefix = '/api/v1', timeout = 20000, silent, ...init } = options
  const url = new URL(prefix + path, window.location.origin)
  Object.entries(query || {}).forEach(([key, value]) => { if (value !== undefined && value !== '') url.searchParams.set(key, String(value)) })
  const headers = new Headers(init.headers)
  if (token()) headers.set('Authorization', `Bearer ${token()}`)
  const form = body instanceof FormData
  if (body !== undefined && !form) headers.set('Content-Type', 'application/json')
  const controller = new AbortController()
  const abort = () => controller.abort(init.signal?.reason)
  if (init.signal?.aborted) abort()
  else init.signal?.addEventListener('abort', abort, { once: true })
  const timer = setTimeout(() => controller.abort(new DOMException('请求超时，请重试', 'TimeoutError')), timeout)
  try {
    const input: RequestInit = { ...init, headers, body: body === undefined ? undefined : form ? body : JSON.stringify(body), signal: controller.signal }
    const response = import.meta.env.VITE_MOCK === 'true'
      ? await (await import('@/mocks')).mockFetch(url.pathname + url.search, input)
      : await fetch(url, input)
    if (!response.ok) {
      const data = await response.json().catch(() => ({}))
      const error = new ApiError(response.status, data.code || `HTTP_${response.status}`, data.message || data.detail || `请求失败（${response.status}）`, data.request_id || response.headers.get('X-Request-ID') || '')
      if (error.status === 401 && !path.startsWith('/auth/')) handlers.unauthorized?.()
      if (error.status === 403 && !silent) handlers.forbidden?.(error)
      throw error
    }
    if (responseType === 'response') return response as T
    if (responseType === 'blob') return await response.blob() as T
    if (response.status === 204) return undefined as T
    return await response.json() as T
  } catch (error) {
    if (error instanceof ApiError || controller.signal.aborted) throw error
    throw new ApiError(0, 'NETWORK_ERROR', '无法连接服务，请检查后端是否启动后重试')
  } finally {
    clearTimeout(timer)
    init.signal?.removeEventListener('abort', abort)
  }
}
