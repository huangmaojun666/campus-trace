import { beforeEach, describe, expect, it, vi } from 'vitest'
vi.mock('../src/config', () => ({ isLegacy: false }))
vi.mock('../src/api/request', async importOriginal => ({ ...await importOriginal<typeof import('../src/api/request')>(), request: vi.fn() }))
import { request } from '../src/api/request'
import { getSourceDetail, allPages } from '../src/api/student'
beforeEach(() => { vi.mocked(request).mockReset() })
describe('v1 分页契约', () => {
  it('V03 按 items/page/size/total 解包，不把分页对象当事件数组', async () => {
    const event = { action: '审核通过', actor: '学生处', occurred_at: '2026-12-15T00:00:00Z', v: 1, ledger: 'local' }
    vi.mocked(request).mockImplementation(async path => {
      if (path.endsWith('/events')) return { items: [event], page: 1, size: 100, total: 1 }
      if (path.endsWith('/verification')) return { ledger: 'local' }
      return null
    })
    const result = await getSourceDetail({ doc_id: 'd1', v: 1, chunk: 1 })
    expect(result.events).toEqual([event])
    expect(request).toHaveBeenCalledWith('/documents/d1/events', { silent: true, query: { v: 1, page: 1, size: 100 } })
    expect(result.tx).toBeNull()
  })
  it('按 total 读取后续页，真实空列表直接结束', async () => {
    vi.mocked(request).mockResolvedValueOnce({ items: [{ id: '1' }], page: 1, size: 100, total: 2 }).mockResolvedValueOnce({ items: [{ id: '2' }], page: 2, size: 100, total: 2 })
    expect(await allPages('/documents')).toEqual([{ id: '1' }, { id: '2' }])
    expect(vi.mocked(request).mock.calls[1][1]?.query?.page).toBe(2)
    vi.mocked(request).mockReset().mockResolvedValue({ items: [], page: 1, size: 100, total: 0 })
    expect(await allPages('/documents')).toEqual([])
    expect(request).toHaveBeenCalledTimes(1)
  })
})
