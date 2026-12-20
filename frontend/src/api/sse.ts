import { ApiError } from './request'

export interface SSEEvent { event: string; data: string }
export async function* readSSE(stream: ReadableStream<Uint8Array>, signal?: AbortSignal): AsyncGenerator<SSEEvent> {
  const reader = stream.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  const abort = () => { void reader.cancel(signal?.reason).catch(() => {}) }
  signal?.addEventListener('abort', abort, { once: true })
  try {
    while (true) {
      if (signal?.aborted) throw signal.reason || new DOMException('已取消', 'AbortError')
      const { value, done } = await reader.read()
      if (signal?.aborted) throw signal.reason || new DOMException('已取消', 'AbortError')
      buffer += decoder.decode(value, { stream: !done })
      if (buffer.length > 2 * 1024 * 1024) throw new ApiError(502, 'INVALID_STREAM', '流式事件过大，请重试')
      let boundary: RegExpExecArray | null
      while ((boundary = /\r?\n\r?\n|\r\r/.exec(buffer))) {
        const frame = buffer.slice(0, boundary.index)
        buffer = buffer.slice(boundary.index + boundary[0].length)
        let event = 'message'
        const data: string[] = []
        for (const line of frame.split(/\r\n|\r|\n/)) {
          if (line.startsWith(':')) continue
          const colon = line.indexOf(':')
          const key = colon < 0 ? line : line.slice(0, colon)
          const text = colon < 0 ? '' : line.slice(colon + 1).replace(/^ /, '')
          if (key === 'event') event = text
          if (key === 'data') data.push(text)
        }
        if (data.length) yield { event, data: data.join('\n') }
      }
      if (done) return
    }
  } finally {
    signal?.removeEventListener('abort', abort)
    await reader.cancel().catch(() => {})
    reader.releaseLock()
  }
}
