import { expect, test } from '@playwright/test'

test('Passenger UI loads', async ({ page }) => {
  await page.goto('/passenger/')
  await expect(page.getByRole('heading', { name: 'Passenger Flight Board' })).toBeVisible()
  await expect(page.getByRole('table')).toBeVisible()
})

test('Flight Control UI loads', async ({ page }) => {
  await page.goto('/flight-control/')
  await expect(page.getByRole('heading', { name: 'Flight Control' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Assign gate' })).toBeVisible()
})

test('Grounds Crew UI loads', async ({ page }) => {
  await page.goto('/grounds-crew/')
  await expect(page.getByRole('heading', { name: 'Grounds Crew' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Signal readiness' })).toBeVisible()
})

test('Flight Control can assign a demo gate', async ({ page }) => {
  await page.goto('/flight-control/')
  await page.locator('#selected-flight').selectOption('WL101')
  await page.locator('#selected-gate').selectOption('A1')
  await page.getByRole('button', { name: 'Assign gate' }).click()
  await expect(page.getByText('Assigned A1 to WL101')).toBeVisible()
})

test('Assignment propagates across Passenger and Grounds Crew UI', async ({ page, context }) => {
  await page.goto('/flight-control/')
  await page.locator('#selected-flight').selectOption('WL101')
  await page.locator('#selected-gate').selectOption('B2')
  await page.getByRole('button', { name: 'Assign gate' }).click()

  const passenger = await context.newPage()
  await passenger.goto('/passenger/')
  await expect(
    passenger.getByRole('row').filter({ hasText: 'WL101' })
  ).toContainText('B2')

  const groundsCrew = await context.newPage()
  await groundsCrew.goto('/grounds-crew/')
  await expect(
    groundsCrew.getByRole('heading', { name: 'Flight WL101' }).first()
  ).toBeVisible()
  await expect(
    groundsCrew.getByText(/Terminal 2 — Gate B2/).first()
  ).toBeVisible()
})

test('Grounds Crew acknowledges an arrival and signals readiness', async ({ page, request }) => {
  await page.goto('/grounds-crew/')

  const notificationButtons = page.getByRole('button', { name: 'Acknowledge arrival' })
  await notificationButtons.first().waitFor()
  await notificationButtons.first().click()

  await expect(
    page.getByRole('button', { name: 'Acknowledged' }).first()
  ).toBeVisible()

  await page.locator('#crew-id').fill('7')
  await page.locator('#checklist').fill('Bags secured\nAircraft inspected\nCrew ready')
  await page.getByRole('button', { name: 'Signal readiness' }).click()
  await expect(page.getByText('Crew 7 marked ready')).toBeVisible()

  const acknowledgements = await request.get('/api/notifications/acknowledgements')
  expect(acknowledgements.ok()).toBeTruthy()
  expect(await acknowledgements.json()).toEqual(
    expect.arrayContaining([expect.any(String)])
  )

  const readiness = await request.get('/api/grounds-crew/readiness')
  expect(readiness.ok()).toBeTruthy()
  expect(await readiness.json()).toEqual(
    expect.arrayContaining([
      expect.objectContaining({
        crewId: 7,
        checklist: 'Bags secured\nAircraft inspected\nCrew ready',
      }),
    ]),
  )
})

