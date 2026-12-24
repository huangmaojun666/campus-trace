import { beforeEach, describe, expect, it, vi } from 'vitest'
import { runtimeFrom, runtimeSummary } from '../src/api/runtime'

beforeEach(() => { vi.unstubAllEnvs(); vi.resetModules() })

describe('正式 v1 入口与运行配置', () => {
  it('未配置、显式 v1、Mock、显式 legacy 各走正确入口', async () => {
    vi.stubEnv('VITE_MOCK', 'false'); vi.stubEnv('VITE_STUDENT_API', undefined)
    expect((await import('../src/config')).isLegacy).toBe(false)
    vi.resetModules(); vi.stubEnv('VITE_STUDENT_API', 'legacy')
    expect((await import('../src/config')).isLegacy).toBe(true)
    vi.resetModules(); vi.stubEnv('VITE_STUDENT_API', 'v1')
    expect((await import('../src/config')).isLegacy).toBe(false)
    vi.resetModules(); vi.stubEnv('VITE_MOCK', 'true')
    const mock = await import('../src/config')
    expect(mock.isMock).toBe(true); expect(mock.isLegacy).toBe(false)
  })
  it('区分模型配置、摘录和真实链，配置不被写成已生成或核验通过', () => {
    const info = runtimeFrom({ ledger: 'fisco', generation: 'configured', model: 'Qwen/test', retrieval: 'hybrid', embedding_model: 'BGE/test' })
    const text = runtimeSummary(info)
    expect(text).toContain('FISCO BCOS'); expect(text).toContain('生成模型已配置：Qwen/test')
    expect(text).toContain('BGE/test'); expect(text).not.toContain('本地模拟'); expect(text).not.toContain('通过')
    expect(runtimeSummary({ ...info, generation: 'extract', model: null })).toContain('未启用生成模型')
  })
  it('未知或缺失模式拒绝显示，不误报本地或已配置模型', () => {
    const offline = { ledger: 'local', generation: 'extract', model: null, retrieval: 'keyword', embedding_model: null }
    for (const bad of [null, {}, { ...offline, ledger: 'unknown' }, { ...offline, generation: 'configured' }, { ...offline, retrieval: 'hybrid' }]) {
      expect(() => runtimeFrom(bad)).toThrow('运行配置格式不完整')
    }
    expect(runtimeSummary(runtimeFrom(offline))).toContain('本地模拟账本')
    expect(runtimeSummary(runtimeFrom({ ...offline, generation: 'incomplete' }))).toContain('配置不完整')
  })
})
