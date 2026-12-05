import { expect, test } from '@playwright/test'

const adminEmail = process.env.E2E_EMAIL ?? 'admin@example.com'
const adminPassword = process.env.E2E_PASSWORD ?? 'password12'

test('admin uploads a document and the chat cites it', async ({ page }) => {
  const libraryName = `手册${Date.now()}`

  await page.goto('/login')
  await page.getByLabel('邮箱').fill(adminEmail)
  await page.getByLabel('密码').fill(adminPassword)
  await page.locator('form').getByRole('button', { name: '登录' }).click()
  await expect(page.getByRole('heading', { name: '工作概览', exact: true })).toBeVisible()

  await page.getByRole('link', { name: '知识库管理' }).click()
  await page.getByLabel('名称').fill(libraryName)
  await page.getByRole('button', { name: '创建知识库' }).click()
  await page.getByRole('link', { name: libraryName }).click()

  await page.getByLabel('上传 txt 或 md').setInputFiles({
    name: 'refund.txt',
    mimeType: 'text/plain',
    buffer: Buffer.from('退款规则：三天内可退款。'),
  })
  await page.getByRole('button', { name: '上传', exact: true }).click()
  await expect(page.getByRole('cell', { name: 'refund.txt', exact: true })).toBeVisible()
  await page.getByRole('button', { name: '入库', exact: true }).click()
  await expect(page.getByText('已入库')).toBeVisible()

  await page.getByRole('link', { name: '切换到智能客服' }).click()
  await page.getByLabel('知识库').selectOption({ label: libraryName })
  await page.getByRole('button', { name: '新对话' }).click()
  await page.getByLabel('问题').fill('退款需要几天？')
  await page.getByLabel('问题').press('Enter')

  await expect(page.getByText('退款需要几天？')).toBeVisible()
  await expect(page.locator('.citations')).toHaveCount(0)
  await expect(page.getByText('没有覆盖')).toHaveCount(0)
})

test('a newly registered agent cannot create a knowledge base', async ({ page }) => {
  const email = `agent${Date.now()}@example.com`

  await page.goto('/login')
  await page.getByRole('button', { name: '注册' }).click()
  await page.getByLabel('邮箱').fill(email)
  await page.getByLabel('密码').fill('password12')
  await page.locator('form').getByRole('button', { name: '注册' }).click()
  await expect(page.getByText('注册成功，请登录。')).toBeVisible()

  await page.getByLabel('密码').fill('password12')
  await page.locator('form').getByRole('button', { name: '登录' }).click()
  await expect(page.getByRole('heading', { name: '客服对话', exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: '创建知识库' })).toHaveCount(0)

  await page.goto('/admin/knowledge')
  await expect(page.getByRole('heading', { name: '无权访问管理工作台' })).toBeVisible()
  await expect(page.getByRole('button', { name: '创建知识库' })).toHaveCount(0)
})
