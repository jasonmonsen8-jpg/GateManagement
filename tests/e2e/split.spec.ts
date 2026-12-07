import { expect, test } from '@playwright/test'

test.skip(process.env.GATE_RUN_SPLIT_TESTS !== '1', 'Run with isolated split-deployment test servers')

test('separate frontend origins complete an assignment workflow without sign-in', async ({ browser, request }) => {
  const api = 'http://127.0.0.1:8767'
  expect((await request.get(`${api}/api/schedule`)).status()).toBe(200)

  const context = await browser.newContext()
  const control = await context.newPage()
  const crew = await context.newPage()
  for (const [page, url, heading] of [
    [control, 'http://127.0.0.1:8765/', 'Flight Control'],
    [crew, 'http://127.0.0.1:8766/', 'Grounds Crew'],
  ] as const) {
    await page.goto(url)
    await expect(page.getByRole('heading', { name: heading })).toBeVisible()
    await expect(page.getByRole('button', { name: 'Sign in' })).toHaveCount(0)
  }

  await control.locator('#selected-gate').selectOption('A1')
  await control.getByLabel('I confirm landing conditions').check()
  await control.locator('#selected-flight').selectOption('WL101')
  await control.getByRole('button', { name: 'Assign gate' }).click()
  await expect(control.getByText('Assigned A1 to WL101')).toBeVisible()
  await expect(crew.getByRole('heading', { name: 'Flight WL101' })).toBeVisible()
  await crew.getByRole('button', { name: 'Signal readiness' }).click()
  await expect(crew.getByText('Crew 1 marked ready')).toBeVisible()
  await context.close()
})
