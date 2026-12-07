import { expect, test } from '@playwright/test'

test('Passenger UI loads', async ({ page }) => {
  await page.goto('/passenger/')
  await expect(page.getByRole('heading', { name: 'Passenger Flight Board' })).toBeVisible()
  await expect(page.getByRole('table')).toBeVisible()
})

test('Passenger demo sorts arrivals and departures using their respective times', async ({ page }) => {
  await page.route('**/api/schedule', async (route) => {
    await route.fulfill({ json: [
      { flightNumber: 'WL101', airline: 'Westlake', origin: 'SLC', destination: 'DEN', scheduledArrival: '2026-01-01T10:00:00Z', scheduledDeparture: '2026-01-01T15:00:00Z', terminal: '1', gateId: 'A1', status: 'Scheduled' },
      { flightNumber: 'WL202', airline: 'Other', origin: 'DEN', destination: 'SLC', scheduledArrival: '2026-01-01T11:00:00Z', scheduledDeparture: '2026-01-01T14:00:00Z', terminal: '2', gateId: 'B2', status: 'Scheduled' },
    ] })
  })
  await page.goto('/passenger/')
  await expect(page.getByRole('row').nth(1)).toContainText('WL101')
  await expect(page.getByRole('row').nth(1)).toContainText('Westlake')
  await expect(page.getByRole('row').nth(1)).toContainText('SLC → DEN')
  await expect(page.getByRole('row').nth(1)).toContainText('A1')
  await page.getByRole('button', { name: 'Scheduled time' }).click()
  await expect(page.getByRole('row').nth(1)).toContainText('WL101')
  await page.getByLabel('Flight direction').selectOption('outgoing')
  await expect(page.getByRole('row').nth(1)).toContainText('WL202')
  await page.getByRole('button', { name: 'Scheduled time' }).click()
  await expect(page.getByRole('columnheader', { name: 'Scheduled time' })).toHaveAttribute('aria-sort', 'descending')
  await expect(page.getByRole('row').nth(1)).toContainText('WL101')
  await page.waitForTimeout(1_100)
  await expect(page.getByRole('row').nth(1)).toContainText('WL101')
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

for (const [path, heading, apiPath] of [
  ['/flight-control/', 'Flight Control', '/api/schedule'],
  ['/grounds-crew/', 'Grounds Crew', '/api/notifications'],
]) {
  test(`${heading} supports login and authenticated API requests`, async ({ page }) => {
    let authenticatedRead = false
    await page.route('**/api/**', async (route) => {
      const request = route.request()
      const url = new URL(request.url())
      if (url.pathname === '/api/auth/login') {
        const body = request.postDataJSON() as { username: string, password: string }
        if (body.username !== 'demo' || body.password !== 'valid-password') {
          await route.fulfill({ status: 401, json: { detail: 'Invalid credentials' } })
        } else {
          await route.fulfill({ json: { access_token: 'test-session' } })
        }
      } else if (request.headers().authorization !== 'Bearer test-session') {
        await route.fulfill({ status: 401, json: { detail: 'Sign in required' } })
      } else if (url.pathname === '/api/auth/logout') {
        await route.fulfill({ json: { loggedOut: true } })
      } else {
        if (url.pathname === apiPath) authenticatedRead = true
        await route.fulfill({ json: [] })
      }
    })
    await page.goto(path)
    await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
    await page.getByLabel('Username').fill('demo')
    await page.getByLabel('Password').fill('wrong')
    await page.getByRole('button', { name: 'Sign in' }).click()
    await expect(page.getByRole('alert')).toContainText('Sign in failed')
    await page.getByLabel('Password').fill('valid-password')
    await page.getByRole('button', { name: 'Sign in' }).click()
    await expect(page.getByRole('heading', { name: heading })).toBeVisible()
    await expect.poll(() => authenticatedRead).toBe(true)
    await page.getByRole('button', { name: 'Sign out' }).click()
    await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
  })
}

test('Flight Control keeps an in-progress selection during refresh', async ({ page }) => {
  await page.goto('/flight-control/')
  await page.locator('#selected-gate').selectOption('A1')
  await page.getByLabel('I confirm landing conditions').check()
  await page.locator('#selected-flight').selectOption('WL101')
  await page.waitForTimeout(2_200)
  await expect(page.locator('#selected-flight')).toHaveValue('WL101')
  await expect(page.locator('#selected-gate')).toHaveValue('A1')
  await expect(page.getByRole('button', { name: 'Assign gate' })).toBeEnabled()
})

test('Flight Control can select and send after preparing an assignment', async ({ page }) => {
  await page.goto('/flight-control/')
  await page.locator('#selected-gate').selectOption('A1')
  await page.getByLabel('Grounds Crew ID').fill('1')
  await expect(page.getByRole('button', { name: 'Assign gate' })).toBeDisabled()
  await page.getByLabel('I confirm landing conditions').check()
  await expect(page.getByRole('button', { name: 'Assign gate' })).toBeDisabled()
  // The two actions after preparation are selecting the flight and sending.
  await page.locator('#selected-flight').selectOption('WL101')
  await expect(page.getByRole('button', { name: 'Assign gate' })).toBeEnabled()
  await page.getByRole('button', { name: 'Assign gate' }).click()
  await expect(page.getByText('Assigned A1 to WL101')).toBeVisible()
})

test('Assignment propagates across Passenger and Grounds Crew UI', async ({ page, context }) => {
  await page.goto('/flight-control/')
  await page.locator('#selected-gate').selectOption('B2')
  await page.getByLabel('Grounds Crew ID').fill('2')
  await page.getByLabel('I confirm landing conditions').check()
  await page.locator('#selected-flight').selectOption('WL101')
  await page.getByRole('button', { name: 'Assign gate' }).click()

  const passenger = await context.newPage()
  await passenger.goto('/passenger/')
  await expect(
    passenger.getByRole('row').filter({ hasText: 'WL101' })
  ).toContainText('B2')

  const groundsCrew = await context.newPage()
  await groundsCrew.goto('/grounds-crew/')
  await expect(groundsCrew.getByText('Terminal 2 — Gate B2')).toHaveCount(0)
  await groundsCrew.getByLabel('Crew ID').fill('2')
  await expect(
    groundsCrew.getByRole('heading', { name: 'Flight WL101' }).first()
  ).toBeVisible()
  await expect(
    groundsCrew.getByText(/Terminal 2 — Gate B2/).first()
  ).toBeVisible()
  await expect.poll(async () => {
    const response = await context.request.get('/api/notifications?crewId=2')
    const notifications = await response.json() as { gateId: string, received: boolean, acknowledged: boolean }[]
    return notifications.find((item) => item.gateId === 'B2')
  }).toMatchObject({ received: true, acknowledged: false })
})

test('Grounds Crew signals readiness which automatically acknowledges the notification', async ({ page, request }) => {
  const assignment = await request.post('/api/gates/C3/assign', {
    data: { flightNumber: 'WL101', landingConditionsConfirmed: true, crewId: 7 },
  })
  expect(assignment.ok()).toBeTruthy()
  await page.goto('/grounds-crew/')
  await page.locator('#crew-id').fill('7')

  const readyBadge = page.getByText('Pending Readiness').first()
  await readyBadge.waitFor()
  await expect(readyBadge).toBeVisible()

  await expect(page.getByLabel('Flight and gate assignment')).toHaveValue(/.+/)
  await expect(page.getByLabel('Flight and gate assignment')).toContainText('WL101 — Gate C3 (Terminal 3)')
  await page.locator('#checklist').fill('Bags secured\nAircraft inspected\nCrew ready')
  await page.getByRole('button', { name: 'Signal readiness' }).click()
  await expect(page.getByText('Crew 7 marked ready')).toBeVisible()

  await expect(page.getByText('Ready').first()).toBeVisible()

  const alerts = await request.get('/api/alerts?recipient=flight_deck')
  expect(await alerts.json()).toEqual(expect.arrayContaining([
    expect.objectContaining({ message: 'Crew 7 reports departure readiness for flight WL101, terminal 3, gate C3.' }),
  ]))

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

test('Readiness alerts are visible to Flight Control and Flight Deck', async ({ page, context, request }) => {
  const response = await request.post('/api/grounds-crew/42/readiness', {
    data: { checklist: 'Ready for departure' },
  })
  expect(response.ok()).toBeTruthy()
  await page.goto('/flight-control/')
  await expect(page.getByText('Crew 42 reports departure readiness.').first()).toBeVisible()

  const flightDeck = await context.newPage()
  await flightDeck.goto('/flight-deck/')
  await expect(flightDeck.getByRole('heading', { name: 'Flight Deck' })).toBeVisible()
  await expect(flightDeck.getByText(/Crew 42 reports departure readiness\./).first()).toBeVisible()
})

test('Maintenance conflict alerts Flight Deck and allows another gate', async ({ page, context, request }) => {
  const response = await request.post('/api/gates/D4/assign', {
    data: { flightNumber: 'WL101', landingConditionsConfirmed: true, crewId: 1 },
  })
  expect(response.status()).toBe(409)
  expect((await response.json()).detail).toContain('Select another available gate')

  const flightDeck = await context.newPage()
  await flightDeck.goto('/flight-deck/')
  await expect(flightDeck.getByText(/Gate D4 is under maintenance.*WL101/).first()).toBeVisible()

  await page.goto('/flight-control/')
  await page.locator('#selected-gate').selectOption('A1')
  await page.getByLabel('Grounds Crew ID').fill('1')
  await page.getByLabel('I confirm landing conditions').check()
  await page.locator('#selected-flight').selectOption('WL101')
  await page.getByRole('button', { name: 'Assign gate' }).click()
  await expect(page.getByText('Assigned A1 to WL101')).toBeVisible()
})

test('Flight Control displays an unavailable gate conflict', async ({ page }) => {
  await page.route('**/api/gates/B2/assign', async (route) => {
    await route.fulfill({
      status: 409,
      contentType: 'application/json',
      body: JSON.stringify({ detail: 'Gate is unavailable. Select another available gate.' }),
    })
  })
  await page.goto('/flight-control/')
  await page.locator('#selected-gate').selectOption('B2')
  await page.getByLabel('I confirm landing conditions').check()
  await page.locator('#selected-flight').selectOption('WL101')
  await page.getByRole('button', { name: 'Assign gate' }).click()
  await expect(page.getByText('Gate is unavailable. Select another available gate.')).toBeVisible()
})

test('Flight Deck reports approach and Flight Control releases the departed gate', async ({ page, context, request }) => {
  const schedule = await (await request.get('/api/schedule')).json() as { flightNumber: string, gateId: string | null }[]
  const gate = schedule.find((flight) => flight.flightNumber === 'WL101')?.gateId || 'A1'
  if (!schedule.find((flight) => flight.flightNumber === 'WL101')?.gateId) {
    const assigned = await request.post('/api/gates/A1/assign', {
      data: { flightNumber: 'WL101', landingConditionsConfirmed: true, crewId: 1 },
    })
    expect(assigned.ok()).toBeTruthy()
  }
  const deck = await context.newPage()
  await deck.goto('/flight-deck/')
  await deck.getByLabel('Flight', { exact: true }).selectOption('WL101')
  await deck.getByRole('button', { name: 'Report approaching' }).click()
  await expect(deck.getByText('Approach reported for WL101.')).toBeVisible()

  await page.goto('/flight-control/')
  await expect(page.getByText('Flight WL101 reports approaching the airport.').first()).toBeVisible()
  await page.locator('#selected-flight').selectOption('WL101')
  page.once('dialog', (dialog) => dialog.accept())
  await page.getByRole('button', { name: 'Report departure' }).click()
  await expect(page.getByText(`WL101 departed; gate ${gate} is available.`)).toBeVisible()
  await expect(page.getByRole('row').filter({ hasText: 'WL101' })).toContainText('Departed')
  await expect(page.locator('#selected-gate').locator(`option[value="${gate}"]`)).toHaveCount(1)
})

test('Grounds Crew reports an unavailable gate and Flight Control reassigns the flight', async ({ page, context, request }) => {
  const assignment = await request.post('/api/gates/B2/assign', {
    data: { flightNumber: 'WL202', landingConditionsConfirmed: true, crewId: 17 },
  })
  expect(assignment.ok()).toBeTruthy()
  await page.goto('/grounds-crew/')
  await page.getByLabel('Crew ID').fill('17')
  await expect(page.getByLabel('Flight and gate assignment')).toContainText('WL202 — Gate B2')
  await page.getByRole('button', { name: 'Report gate unavailable' }).click()
  await expect(page.getByText('Gate B2 reported unavailable. Flight Control has been alerted.')).toBeVisible()

  const control = await context.newPage()
  await control.goto('/flight-control/')
  await expect(control.getByText(/Crew 17 reports gate B2 is under maintenance for flight WL202/)).toBeVisible()
  await expect(control.getByRole('row').filter({ hasText: 'WL202' })).toContainText('B2')
  await control.locator('#selected-gate').selectOption('A1')
  await control.getByLabel('Grounds Crew ID').fill('17')
  await control.getByLabel('I confirm landing conditions').check()
  await control.locator('#selected-flight').selectOption('WL202')
  await control.getByRole('button', { name: 'Assign gate' }).click()
  await expect(control.getByText('Assigned A1 to WL202')).toBeVisible()
  await expect(control.locator('#selected-gate option[value="B2"]')).toHaveCount(0)
  const deck = await context.newPage()
  await deck.goto('/flight-deck/')
  await expect(deck.getByText(/Crew 17 reports gate B2 is under maintenance for flight WL202/)).toBeVisible()
})

