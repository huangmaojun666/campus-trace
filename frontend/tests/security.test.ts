import { test as it, expect } from '@playwright/test'
const describe = it.describe
import { safeRedirect, landing } from '../src/router/access'
import { verifiedNow } from '../src/utils/verification'
import type { Check } from '../src/types/api'
const valid: Check = { doc_id: 'd1', v: 1, ledger: 'local', status: 'active', eligible: true, file_ok: true, root_ok: true, metadata_ok: true, issuer_ok: true, approved: true, checked_at: '', reasons: [] }
describe('可信状态与访问边界', () => {
  it('拒绝外站、协议相对地址、反斜线与登录循环的跳转', () => {
    for (const value of ['https://evil.example', '//evil.example', '/\\evil', '/ask\n', '/login?redirect=/login', ['//evil']]) expect(safeRedirect(value, '/ask')).toBe('/ask')
    expect(safeRedirect('/sources/d1/1?chunk=2', '/ask')).toBe('/sources/d1/1?chunk=2')
  })
  it('按角色落地，管理员没有默认发布或审核权', () => {
    expect(landing('student')).toBe('/ask'); expect(landing('admin')).toBe('/admin/overview'); expect(landing('reviewer')).toBe('/admin/reviews')
  })
  it('失效、拒绝、断链或任一检查失败时不显示通过', () => {
    expect(verifiedNow(valid)).toBe(true)
    expect(verifiedNow(null)).toBe(false)
    for (const status of ['pending','expired','revoked','rejected'] as const) expect(verifiedNow({ ...valid, status })).toBe(false)
    for (const key of ['eligible','file_ok','root_ok','metadata_ok','issuer_ok','approved'] as const) expect(verifiedNow({ ...valid, [key]: false })).toBe(false)
  })
})
