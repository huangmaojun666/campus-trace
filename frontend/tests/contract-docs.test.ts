import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
const read = (name: string) => JSON.parse(readFileSync(new URL(`../../docs/${name}`, import.meta.url), 'utf8'))
describe('团队契约文件一致性', () => {
  it('两份快照的接口认证均引用各自实际存在的认证定义', () => {
    for (const file of ['openapi.json', 'openapi-v1.json']) {
      const document = read(file)
      const definitions = Object.keys(document.components.securitySchemes)
      const requirements = [document.security || [], ...Object.values(document.paths).flatMap((path: any) =>
        Object.values(path).map((operation: any) => operation.security || []))].flat()
      for (const requirement of requirements) for (const name of Object.keys(requirement)) expect(definitions).toContain(name)
    }
  })
  it('两个 OpenAPI 快照的注册都只要求用户名和密码', () => {
    for (const file of ['openapi.json', 'openapi-v1.json']) {
      const register = read(file).components.schemas.Register
      expect(register.required.sort()).toEqual(['password','username'])
      expect(Object.keys(register.properties).sort()).toEqual(['password','username'])
      expect(register.additionalProperties).toBe(false)
    }
  })
  it('交接样例保留分页、拒答清引用和明确的 Mock 标识', () => {
    const examples = read('integration-examples.json')
    expect(examples.mock).toBe(true)
    const find = (id: string) => examples.cases.find((c: { interface_id: string }) => c.interface_id === id)
    expect(Object.keys(find('A12').request).sort()).toEqual(['password','username'])
    expect(find('A12').response.user.display_name).toBe(find('A12').request.username)
    for (const id of ['K01','D01','Q03','V03']) expect(Object.keys(find(id).response).sort()).toEqual(['items','page','size','total'])
    expect(find('Q05-refused').response.sources).toEqual([])
    expect(find('B04-chain-unavailable').http_status).toBe(503)
  })
})
