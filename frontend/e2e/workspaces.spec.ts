import { expect, test } from '@playwright/test'
import { readFileSync } from 'node:fs'

const homes = {student:'/ask', publisher:'/admin/documents', reviewer:'/admin/reviews', admin:'/admin/overview'}
const accounts = JSON.parse(readFileSync('runtime/full/accounts.json','utf8'))
const links = {
  student:['历史会话','知识库浏览'], publisher:['知识库管理','链浏览器'],
  reviewer:['文档管理','链浏览器'], admin:['账号与机构','审计日志','节点状态','实验对比'],
}
for (const role of Object.keys(homes) as (keyof typeof homes)[]) {
  test('真实服务登录、工作台、刷新与退出 · '+role, async ({ page }) => {
    const failures:string[] = []
    // Never send credentials off the selected loopback origin or submit business mutations.
    const origin = new URL(test.info().project.use.baseURL!).origin
    await page.route('**/*', route => {
      const req = route.request()
      const url = new URL(req.url())
      const sessionAction = req.method() === 'POST' && ['/api/v1/auth/login','/api/v1/auth/logout'].includes(url.pathname)
      if (url.origin === origin && (['GET','HEAD'].includes(req.method()) || sessionAction)) return route.continue()
      failures.push('禁止写入 '+url.pathname)
      return route.abort()
    })
    page.on('pageerror', err => failures.push(err.message))
    page.on('response', response => {
      if (response.status() >= 400 && /\/assets\//.test(response.url())) failures.push(response.url())
    })
    const index = await page.goto('/')
    expect(index?.headers()['cache-control']).toContain('no-store')
    await page.getByLabel('用户名',{exact:true}).fill(role)
    await page.getByLabel('密码',{exact:true}).fill(accounts[role])
    const session = page.waitForResponse(r => r.url().endsWith('/auth/login'))
    await page.getByRole('button',{name:'登 录'}).click()
    expect((await (await session).json()).user.role).toBe(role)
    await expect(page).toHaveURL('/#'+homes[role])
    // Reopening the login URL after a successful login must recover the existing session.
    await page.goto('/#/login')
    await expect(page).toHaveURL('/#'+homes[role])
    await page.reload()
    await expect(page.getByRole('button',{name:'退出登录'})).toBeVisible()
    await expect(page.getByTestId('runtime-summary')).toBeVisible()
    for (const name of links[role]) {
      await page.getByRole('link',{name,exact:true}).click()
      await expect(page.getByRole('heading',{name:name==='知识库浏览' ? '在制度原文中，找到依据。' : name,exact:true}).first()).toBeVisible()
    }
    expect(failures).toEqual([])
    await page.getByRole('button',{name:'退出登录'}).click()
    await expect(page).toHaveURL(/#\/login/)
  })
}
