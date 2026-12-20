import { beforeEach, describe, expect, it, vi } from 'vitest'
vi.mock('../src/api/request', async importOriginal => ({ ...await importOriginal<typeof import('../src/api/request')>(), request: vi.fn() }))
import { request } from '../src/api/request'
import { readSSE } from '../src/api/sse'
import { answerFrom, askStream } from '../src/api/qa'
const answer = { answer_id: 'a1', mode: 'generated', answer: '完整回答[1]', sources: [{ doc_id: 'd1', v: 1, chunk: 3, title: '奖学金办法', org_name: '学生处', text: '材料交学生处', score: .8, verified: true, ledger: 'local' }], elapsed_ms: 20 }
const input = { question: '材料交到哪里？', kb_ids: ['kb1'] }
function response(text: string) { return new Response(text, { headers: { 'Content-Type': 'text/event-stream', 'X-Request-ID': 'r-sse' } }) }
beforeEach(() => { vi.mocked(request).mockReset() })
describe('Q06 流式协议与结束状态', () => {
  it('任意字节切分的中文、CRLF、多行 data 和注释均能正确解码', async () => {
    const bytes = new TextEncoder().encode(': heartbeat\r\nevent: delta\r\ndata: {"text":"中文"}\r\n\r\nevent: done\ndata: {"line":\ndata: 2}\n\n')
    const stream = new ReadableStream<Uint8Array>({ start(c) { for (const byte of bytes) c.enqueue(new Uint8Array([byte])); c.close() } })
    const events = []
    for await (const event of readSSE(stream)) events.push(event)
    expect(events.map(e => [e.event, JSON.parse(e.data)])).toEqual([['delta',{ text: '中文' }], ['done',{ line: 2 }]])
  })
  it('以 done 中的完整 Answer 替换增量，保留真实段号，且不补发 Q05', async () => {
    vi.mocked(request).mockResolvedValue(response(`event: delta\ndata: {"text":"增量"}\n\nevent: done\ndata: ${JSON.stringify(answer)}\n\n`))
    const delta = vi.fn()
    expect(await askStream(input, delta)).toEqual(answer)
    expect(delta).toHaveBeenCalledWith('增量')
    expect(request).toHaveBeenCalledTimes(1)
    expect(vi.mocked(request).mock.calls[0][0]).toBe('/ask/stream')
  })
  it('流中错误保留 request_id，部分文字和断开的连接不能算完整答案', async () => {
    vi.mocked(request).mockResolvedValue(response('event: delta\ndata: {"text":"片段"}\n\nevent: error\ndata: {"code":"MODEL_ERROR","message":"模型失败","request_id":"r-model"}\n\n'))
    await expect(askStream(input, vi.fn())).rejects.toMatchObject({ status: 502, request_id: 'r-model', message: '模型失败' })
    vi.mocked(request).mockResolvedValue(response('event: delta\ndata: {"text":"仅片段"}\n\n'))
    await expect(askStream(input, vi.fn())).rejects.toMatchObject({ code: 'INCOMPLETE_STREAM' })
  })
  it('取消会中止读取并关闭流，不能继续得到 done', async () => {
    const cancelled = vi.fn(), controller = new AbortController()
    const stream = new ReadableStream<Uint8Array>({ start(c) { c.enqueue(new TextEncoder().encode('event: delta\ndata: {"text":"一段"}\n\n')) }, cancel: cancelled })
    vi.mocked(request).mockResolvedValue(new Response(stream, { headers: { 'Content-Type': 'text/event-stream' } }))
    await expect(askStream(input, () => controller.abort(), controller.signal)).rejects.toMatchObject({ name: 'AbortError' })
    expect(cancelled).toHaveBeenCalled()
    expect(request).toHaveBeenCalledTimes(1)
  })
  it('拒答清空引用；成功 JSON 或畸形 SSE 不会静默改走 Q05', async () => {
    expect(answerFrom({ ...answer, mode: 'refused' }).sources).toEqual([])
    expect(() => answerFrom({ ...answer, sources: [{ ...answer.sources[0], chunk: 0 }] })).toThrow()
    vi.mocked(request).mockResolvedValue(new Response(JSON.stringify(answer), { headers: { 'Content-Type': 'application/json' } }))
    await expect(askStream(input, vi.fn())).rejects.toMatchObject({ code: 'INVALID_STREAM' })
    expect(request).toHaveBeenCalledTimes(1)
  })
})
