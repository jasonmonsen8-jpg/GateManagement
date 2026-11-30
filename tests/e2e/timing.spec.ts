import { expect, test } from '@playwright/test'
import { performance } from 'node:perf_hooks'

test.skip(process.env.GATE_RUN_TIMING_TESTS !== '1', 'Run with the isolated timing API')
test.describe.configure({ mode: 'serial' })
test.setTimeout(300_000)

const baseURL = process.env.GATE_TIMING_BASE_URL || 'http://127.0.0.1:8765'

test('NFR-1: 900 of 1000 schedule updates reach both boards within five seconds', async ({ context, request }) => {
  const passenger = await context.newPage()
  const control = await context.newPage()
  await Promise.all([
    passenger.goto(`${baseURL}/passenger/`),
    control.goto(`${baseURL}/flight-control/`),
  ])
  await expect(passenger.getByText('WL100')).toBeVisible()
  await expect(control.getByText('WL100').first()).toBeVisible()

  const startTime = Date.now()
  const arrival = new Date(startTime + 15 * 60_000).toISOString()
  const departure = new Date(startTime + 120 * 60_000).toISOString()
  let withinLimit = 0
  for (let batch = 0; batch < 100; batch++) {
    const samples: { flight: string, destination: string, started: number }[] = []
    for (let index = 0; index < 10; index++) {
      const sample = batch * 10 + index
      const flight = `WL${100 + index}`
      const destination = `D${sample.toString().padStart(4, '0')}`
      const started = performance.now()
      const response = await request.post(`${baseURL}/api/integrations/schedule-updates`, {
        data: {
          flightNumber: flight, airline: 'Westlake', origin: 'SLC', destination,
          scheduledArrival: arrival, scheduledDeparture: departure,
          terminal: null, gateId: null,
          updateTimestamp: new Date(startTime + sample + 1).toISOString(),
        },
      })
      expect(response.ok()).toBeTruthy()
      samples.push({ flight, destination, started })
    }
    const results = await Promise.all(samples.map(async ({ flight, destination, started }) => {
      try {
        await Promise.all([
          expect(passenger.getByRole('row').filter({ hasText: flight })).toContainText(destination, { timeout: 5_000 }),
          expect(control.getByRole('row').filter({ hasText: flight })).toContainText(destination, { timeout: 5_000 }),
        ])
        return performance.now() - started <= 5_000
      } catch {
        return false
      }
    }))
    withinLimit += results.filter(Boolean).length
  }
  console.log(`Schedule updates within 5 seconds on both boards: ${withinLimit}/1000`)
  expect(withinLimit).toBeGreaterThanOrEqual(900)
})

test('FR-2: 100 notifications reach Grounds Crew within five seconds', async ({ page, request }) => {
  await page.goto(`${baseURL}/grounds-crew/`)
  let withinLimit = 0
  for (let batch = 0; batch < 10; batch++) {
    const samples: { gate: string, started: number }[] = []
    for (let index = 0; index < 10; index++) {
      const gate = `G${(batch * 10 + index).toString().padStart(3, '0')}`
      const started = performance.now()
      const response = await request.post(`${baseURL}/api/gates/${gate}/assign`, {
        data: { flightNumber: `WL${100 + index}`, landingConditionsConfirmed: true, crewId: 1 },
      })
      expect(response.ok()).toBeTruthy()
      expect((await response.json()).status).toBe('Accepted')
      samples.push({ gate, started })
    }
    const results = await Promise.all(samples.map(async ({ gate, started }) => {
      try {
        await expect(page.getByText(`Terminal 1 — Gate ${gate}`, { exact: true })).toBeVisible({ timeout: 5_000 })
        return performance.now() - started <= 5_000
      } catch {
        return false
      }
    }))
    withinLimit += results.filter(Boolean).length
  }
  console.log(`Grounds Crew notifications within 5 seconds: ${withinLimit}/100`)
  expect(withinLimit).toBe(100)
})

test('FR-3: 100 readiness alerts reach both recipients within five seconds', async ({ context, request }) => {
  const control = await context.newPage()
  const deck = await context.newPage()
  await Promise.all([
    control.goto(`${baseURL}/flight-control/`),
    deck.goto(`${baseURL}/flight-deck/`),
  ])
  let withinLimit = 0
  for (let batch = 0; batch < 10; batch++) {
    const samples: { crew: number, started: number }[] = []
    for (let index = 0; index < 10; index++) {
      const sample = batch * 10 + index
      const crew = 100 + sample
      const flight = `WL${100 + index}`
      const gate = `H${sample.toString().padStart(3, '0')}`
      const assignment = await request.post(`${baseURL}/api/gates/${gate}/assign`, {
        data: { flightNumber: flight, landingConditionsConfirmed: true, crewId: crew },
      })
      expect(assignment.ok()).toBeTruthy()
      const notifications = await request.get(`${baseURL}/api/notifications?crewId=${crew}`)
      expect(notifications.ok()).toBeTruthy()
      const [{ notificationId }] = await notifications.json() as { notificationId: string }[]
      const started = performance.now()
      const response = await request.post(`${baseURL}/api/grounds-crew/${crew}/readiness`, {
        data: { checklist: 'Ready for departure', notificationId },
      })
      expect(response.ok()).toBeTruthy()
      samples.push({ crew, started })
    }
    const results = await Promise.all(samples.map(async ({ crew, started }) => {
      try {
        const message = `Crew ${crew} reports departure readiness for flight WL${100 + (crew - 100) % 10}, terminal 1, gate H${(crew - 100).toString().padStart(3, '0')}.`
        await Promise.all([
          expect(control.getByText(message).first()).toBeVisible({ timeout: 5_000 }),
          expect(deck.getByText(message).first()).toBeVisible({ timeout: 5_000 }),
        ])
        return performance.now() - started <= 5_000
      } catch {
        return false
      }
    }))
    withinLimit += results.filter(Boolean).length
  }
  console.log(`Readiness alerts within 5 seconds for both recipients: ${withinLimit}/100`)
  expect(withinLimit).toBe(100)
})
