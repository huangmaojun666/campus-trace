import { test as it, expect } from '@playwright/test'
const describe = it.describe
import { ApiError, errorText } from '../src/api/request'
describe('页面加载与服务错误', () => {
  it('模块加载失败只显示中文恢复提示', () => {
    const message = errorText(new TypeError('Failed to fetch dynamically imported module: /assets/old.js'))
    expect(message).toContain('刷新')
    expect(message).not.toContain('/assets/')
  })
  it('保留服务端请求编号', () => {
    expect(errorText(new ApiError(503,'SERVICE_UNAVAILABLE','暂不可用','r1'))).toContain('r1')
  })
})
