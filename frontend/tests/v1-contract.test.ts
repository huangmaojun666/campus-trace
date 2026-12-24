import { test as it, expect } from '@playwright/test'
const describe = it.describe
import { answerFrom } from '../src/api/qa'
describe('问答结果校验', () => {
  it('拒绝不完整的响应', () => {
    for (const value of [null,{}, {mode:'generated'}, {mode:'refused'}]) {
      expect(() => answerFrom(value)).toThrow()
    }
  })
})
