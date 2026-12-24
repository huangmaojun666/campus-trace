import { test as it, expect } from '@playwright/test'
const describe = it.describe
import { readSSE } from '../src/api/sse'
describe('Q06 流式协议与结束状态', () => {
  it('任意字节切分的中文、CRLF、多行 data 和注释均能正确解码', async () => {
    const bytes = new TextEncoder().encode(': heartbeat\r\nevent: delta\r\ndata: {"text":"中文"}\r\n\r\nevent: done\ndata: {"line":\ndata: 2}\n\n')
    const stream = new ReadableStream<Uint8Array>({ start(c) { for (const byte of bytes) c.enqueue(new Uint8Array([byte])); c.close() } })
    const events = []
    for await (const event of readSSE(stream)) events.push(event)
    expect(events.map(e => [e.event, JSON.parse(e.data)])).toEqual([['delta',{ text: '中文' }], ['done',{ line: 2 }]])
  })
})
