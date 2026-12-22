import { expect, test, type Page } from '@playwright/test'

const first = '0x' + 'ab'.repeat(20)
const second = '0x' + 'cd'.repeat(20)
const row = (page: Page, username: string) => page.getByRole('row').filter({ hasText: username })

async function login(page: Page, role: string) {
  await page.goto('/#/login')
  await page.getByLabel('用户名', { exact: true }).fill(role)
  await page.getByLabel('密码', { exact: true }).fill('mock-only')
  await page.getByRole('button', { name: '登 录' }).click()
  await expect(page).toHaveURL(/admin\//)
}

async function createForm(page: Page) {
  await login(page, 'admin')
  await page.getByRole('link', { name: '账号与机构' }).click()
  await expect(row(page, 'admin').getByRole('button', { name: /编\s*辑/ })).toBeDisabled()
  await page.getByText('新建账号').click()
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('用户名', { exact: true }).fill('publisher-new')
  await dialog.getByLabel('初始密码').fill('mock-only')
  await dialog.getByLabel('显示名').fill('新发布员')
  await dialog.locator('.el-select').filter({ has: page.getByRole('combobox', { name: '分配角色' }) }).click()
  await page.getByRole('option', { name: '发布员' }).click()
  await dialog.locator('.el-select').filter({ has: page.getByRole('combobox', { name: '绑定机构' }) }).click()
  await page.getByRole('option', { name: '学生处' }).click()
  return {
    address: dialog.getByLabel('链账户地址', { exact: true }),
    save: dialog.getByText('保存', { exact: true }),
    error: dialog.getByRole('alert'),
    publisher: row(page, 'publisher-new'),
  }
}

test('管理员建号时校验完整公开地址，更换需确认，不可直接清空', async ({ page }) => {
  const { address, save, error, publisher } = await createForm(page)
  for (const invalid of ['0x' + 'ab'.repeat(32), '0x' + '0'.repeat(40)]) {
    await address.fill(invalid)
    await save.click()
    await expect(error).toContainText('40 位十六进制')
  }
  await address.fill(' 0x' + 'AB'.repeat(20) + ' ')
  await save.click()
  const expand = publisher.getByRole('button', { name: '展开链账户地址' })
  await expand.click()
  await expect(publisher).toContainText(first)
  await publisher.getByText('编辑').click()
  await expect(address).toHaveValue(first)
  await address.clear()
  await save.click()
  await expect(error).toContainText('暂不支持解绑')
  await address.fill(second)
  await save.click()
  await page.locator('.el-message-box').getByText('取消').click()
  await expect(address).toHaveValue(second)
  await save.click()
  await page.getByText('确认更换').click()
  await expand.click()
  await expect(publisher).toContainText(second)
})

test('不绑定也可建号，重复绑定保留表单和请求编号，修正后可保存', async ({ page }) => {
  const { address, save, error, publisher } = await createForm(page)
  await save.click()
  await expect(publisher).toContainText('未绑定')
  await publisher.getByText('编辑').click()
  await address.fill(first)
  await save.click()
  await expect(publisher.getByRole('button', { name: '展开链账户地址' })).toBeVisible()
  const reviewer = row(page, 'reviewer')
  await reviewer.getByText('编辑').click()
  await expect(address).toHaveValue('')
  await address.fill(first)
  await save.click()
  await expect(error).toContainText(/已使用.*mock-request/)
  await expect(address).toHaveValue(first)
  await expect(reviewer).toContainText('未绑定')
  await address.fill(second)
  await save.click()
  await reviewer.getByRole('button', { name: '展开链账户地址' }).click()
  await expect(reviewer).toContainText(second)
})

test('发布员不能从菜单或直达链接管理链账户', async ({ page }) => {
  await login(page, 'publisher')
  await expect(page.getByRole('link', { name: '账号与机构' })).toHaveCount(0)
  await page.goto('/#/admin/users')
  await expect(page).toHaveURL(/forbidden/)
})
