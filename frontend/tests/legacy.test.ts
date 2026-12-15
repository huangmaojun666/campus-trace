import { describe, expect, it, vi, beforeEach } from 'vitest'
vi.mock('../src/config', () => ({ isLegacy: true }))
vi.mock('../src/api/request', async importOriginal => ({ ...await importOriginal<typeof import('../src/api/request')>(), request: vi.fn() }))
import { request } from '../src/api/request'
import { getDocuments, getSourceDetail, ask } from '../src/api/student'
import { downloadFilename } from '../src/utils/download'
const base = { id: 'd1', v: 1, title: '奖学金办法', org: '学生处', author: 'publisher', reviewer: 'reviewer', status: 'active', valid: true, file_hash: 'a', actual_hash: 'a', merkle: 'b', actual_root: 'b', meta_hash: 'c', created: '2026-12-01 01:00:00', preview: '申请条件为前10%' }
beforeEach(() => { vi.mocked(request).mockReset() })
describe('v0 兼容与原文件下载', () => {
  it('有管理权限的响应也不能在学生列表泄露待审、失效和校验失败版本', async () => {
    vi.mocked(request).mockResolvedValue({ ledger: 'local', items: [base, { ...base, v: 2, status: 'pending' }, { ...base, id: 'd2', valid: false }, { ...base, id: 'd3', status: 'expired' }] })
    expect(await getDocuments()).toEqual([{ id: 'd1', kb_id: 'legacy', title: '奖学金办法', org_id: '学生处', latest_v: 1, active_v: 1 }])
    expect(request).toHaveBeenCalledWith('/documents', { prefix: '/api' })
  })
  it('重新获取来源时已失效即拒绝读取，不使用历史正文兜底', async () => {
    vi.mocked(request).mockResolvedValue({ ledger: 'local', items: [{ ...base, status: 'expired' }] })
    await expect(getSourceDetail({ doc_id: 'd1', v: 1 })).rejects.toMatchObject({ status: 404, code: 'NOT_VISIBLE' })
  })
  it('本地校验保留账本模式，明确证明与交易的缺口', async () => {
    vi.mocked(request).mockResolvedValue({ ledger: 'local', items: [base] })
    const result = await getSourceDetail({ doc_id: 'd1', v: 1 })
    expect(result.check?.ledger).toBe('local'); expect(result.proof).toBeNull(); expect(result.tx).toBeNull()
    expect(result.notices.join()).toContain('不提供独立身份核验')
  })
  it('拒答即使异常包含旧来源也清空，v0 请求不冒充 v1 知识库能力', async () => {
    vi.mocked(request).mockResolvedValue({ mode: '拒答', answer: '无依据', sources: [base] })
    vi.stubGlobal('crypto', { randomUUID: () => 'answer-1' })
    const answer = await ask({ question: '什么条件？', kb_ids: ['legacy'] })
    expect(answer.mode).toBe('refused'); expect(answer.sources).toEqual([])
    expect(vi.mocked(request).mock.calls[0][1]).toMatchObject({ prefix: '/api', body: { question: '什么条件？' } })
  })
  it('下载尊重服务端原文件名，PDF 不误标为 TXT，文件名不含路径', () => {
    expect(downloadFilename("attachment; filename*=UTF-8''%E5%88%B6%E5%BA%A6.pdf", 'd1')).toBe('制度.pdf')
    expect(downloadFilename('attachment; filename="rules.pdf"', 'd1')).toBe('rules.pdf')
    expect(downloadFilename('attachment; filename="../../rules.pdf"', 'd1')).not.toContain('/')
    expect(downloadFilename(null, 'd1-v1.pdf')).toBe('d1-v1.pdf')
  })
})
