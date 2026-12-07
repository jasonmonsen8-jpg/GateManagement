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

test('seeded split schedule supports assignment and crew readiness', async ({ browser, request }) => {
  test.skip(process.env.GATE_SEEDED_SCHEDULE !== '1', 'Run with a seeded backend')
  const api = 'http://127.0.0.1:8767'
  const schedule = await (await request.get(`${api}/api/schedule`)).json() as { flightNumber: string }[]
  const flight = schedule.find((item) => item.flightNumber.startsWith('DEMO-'))
  expect(flight).toBeDefined()
  if (!flight) throw new Error('No seeded flight in schedule')

  const now = Date.now()
  const update = await request.post(`${api}/api/integrations/schedule-updates`, { data: {
    flightNumber: flight.flightNumber, airline: 'Westlake', origin: 'SLC', destination: 'DEN',
    scheduledArrival: new Date(now + 15 * 60_000).toISOString(),
    scheduledDeparture: new Date(now + 120 * 60_000).toISOString(),
    terminal: null, gateId: null, updateTimestamp: new Date(now).toISOString(),
  } })
  expect(update.ok()).toBeTruthy()

  const context = await browser.newContext()
  const control = await context.newPage()
  const crew = await context.newPage()
  await control.goto('http://127.0.0.1:8765/')
  await crew.goto('http://127.0.0.1:8766/')
  await control.locator('#selected-gate').selectOption('B2')
  await control.getByLabel('I confirm landing conditions').check()
  await expect(control.locator('#selected-flight').locator(`option[value="${flight.flightNumber}"]`)).toHaveCount(1)
  await control.locator('#selected-flight').selectOption(flight.flightNumber)
  await control.getByRole('button', { name: 'Assign gate' }).click()
  await expect(control.getByText(`Assigned B2 to ${flight.flightNumber}`)).toBeVisible()
  await expect(crew.getByRole('heading', { name: `Flight ${flight.flightNumber}` })).toBeVisible()
  const crewOption = crew.locator('#readiness-assignment option').filter({ hasText: flight.flightNumber })
  await expect(crewOption).toHaveCount(1)
  const notificationId = await crewOption.getAttribute('value')
  if (!notificationId) throw new Error('Seeded notification ID was not found')
  await crew.locator('#readiness-assignment').selectOption(notificationId)
  await crew.getByRole('button', { name: 'Signal readiness' }).click()
  await expect(crew.getByText('Crew 1 marked ready')).toBeVisible()
  await expect(control.getByText(`Crew 1 reports departure readiness for flight ${flight.flightNumber}`, { exact: false })).toBeVisible()
  await context.close()
})
