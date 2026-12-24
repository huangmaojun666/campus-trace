import { readFileSync } from 'node:fs'
import { test as it, expect } from '@playwright/test'
const describe = it.describe
const read = (name: string) => JSON.parse(readFileSync('docs/'+name, 'utf8'))
describe('团队契约文件一致性', () => {
  it('快照的接口认证均引用各自实际存在的认证定义', () => {
    for (const file of ['openapi.json']) {
      const document = read(file)
      const definitions = Object.keys(document.components.securitySchemes)
      const requirements = [document.security || [], ...Object.values(document.paths).flatMap((path: any) =>
        Object.values(path).map((operation: any) => operation.security || []))].flat()
      for (const requirement of requirements) for (const name of Object.keys(requirement)) expect(definitions).toContain(name)
    }
  })
  it('OpenAPI 快照的注册都只要求用户名和密码', () => {
    for (const file of ['openapi.json']) {
      const register = read(file).components.schemas.Register
      expect(register.required.sort()).toEqual(['password','username'])
      expect(Object.keys(register.properties).sort()).toEqual(['password','username'])
      expect(register.additionalProperties).toBe(false)
    }
  })
})
