import { beforeEach, describe, expect, it, vi } from 'vitest'
vi.mock('../src/config', () => ({ isMock: false, sessionKey: 'test.session' }))
import { request, configureRequest, ApiError, errorText } from '../src/api/request'
const unauthorized = vi.fn(), forbidden = vi.fn()
beforeEach(() => {
  vi.restoreAllMocks(); unauthorized.mockClear(); forbidden.mockClear()
  const values = new Map<string, string>()
  vi.stubGlobal('sessionStorage', { getItem: (key: string) => values.get(key) || null, setItem: (key: string, value: string) => values.set(key, value) })
  vi.stubGlobal('window', { location: { origin: 'http://localhost' } })
  configureRequest({ unauthorized, forbidden })
})
describe('公共请求', () => {
  it('通用 404 提示后端可能缺少接口，业务 404 保留具体原因', () => {
    expect(errorText(new ApiError(404, 'HTTP_404', 'Not Found', 'r404'))).toMatch(/后端可能尚未实现或部署.*r404/)
    expect(errorText(new ApiError(404, 'NOT_FOUND', '文档不存在', 'd1'))).toBe('文档不存在（请求编号：d1）')
  })
  it('只保留一次前缀，编码筛选条件并带有效 Bearer', async () => {
    sessionStorage.setItem('test.session', JSON.stringify({ access_token: 'test-token', expires_at: Date.now() + 60000 }))
    const fetcher = vi.fn().mockResolvedValue(new Response('{"ok":true}')); vi.stubGlobal('fetch', fetcher)
    await request('/documents', { query: { q: '奖学金 & A', status: 'active' } })
    const [url, init] = fetcher.mock.calls[0]
    expect(url.pathname).toBe('/api/v1/documents'); expect(url.searchParams.get('q')).toBe('奖学金 & A')
    expect(init.headers.get('Authorization')).toBe('Bearer test-token')
  })
  it('表单不手动设置 Content-Type，保留浏览器 boundary', async () => {
    const fetcher = vi.fn().mockResolvedValue(new Response('{}')); vi.stubGlobal('fetch', fetcher)
    const body = new FormData(); body.append('title', '测试')
    await request('/documents', { method: 'POST', body })
    expect(fetcher.mock.calls[0][1].headers.has('Content-Type')).toBe(false)
  })
  it('401 清会话；登录密码错误保留在表单；403 保留错误与 request_id', async () => {
    vi.stubGlobal('fetch', vi.fn().mockImplementation(() => Promise.resolve(new Response('{"code":"UNAUTHORIZED","message":"登录失效","request_id":"r401"}', { status: 401 }))))
    await expect(request('/documents')).rejects.toBeInstanceOf(ApiError); expect(unauthorized).toHaveBeenCalledTimes(1)
    await expect(request('/auth/login', { method: 'POST', body: {} })).rejects.toMatchObject({ request_id: 'r401' }); expect(unauthorized).toHaveBeenCalledTimes(1)
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('{"code":"FORBIDDEN","message":"不能自审","request_id":"r403"}', { status: 403 })))
    await expect(request('/review')).rejects.toMatchObject({ status: 403, message: '不能自审', request_id: 'r403' }); expect(forbidden).toHaveBeenCalledOnce()
  })
  it('503 和网络失败保持失败状态，不生成成功结果', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('{"code":"CHAIN_UNAVAILABLE","message":"断链"}', { status: 503 })))
    await expect(request('/verification')).rejects.toMatchObject({ status: 503, code: 'CHAIN_UNAVAILABLE' })
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('fetch failed')))
    await expect(request('/ask')).rejects.toMatchObject({ status: 0, code: 'NETWORK_ERROR' })
  })
})
