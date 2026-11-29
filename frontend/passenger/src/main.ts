import './style.css'

interface FlightSchedule {
  flightNumber: string
  airline: string
  origin: string
  destination: string
  scheduledArrival: string
  scheduledDeparture: string
  terminal: string | null
  gateId: string | null
  status: string
}

const app = document.querySelector<HTMLDivElement>('#app')

if (!app) {
  throw new Error('Passenger application root was not found')
}

app.innerHTML = `
  <main>
    <header>
      <p class="eyebrow">Westlake Airport</p>
      <h1>Passenger Flight Board</h1>
      <p id="updated-at" role="status">Loading flight information...</p>
    </header>
    <section class="board" aria-labelledby="board-title">
      <h2 id="board-title">Incoming and outgoing flights</h2>
      <p id="error-message" class="error" role="alert" hidden></p>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Flight</th>
              <th>Airline</th>
              <th>Route</th>
              <th>Scheduled time</th>
              <th>Terminal</th>
              <th>Gate</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody id="flight-rows">
            <tr><td colspan="7">Loading flights...</td></tr>
          </tbody>
        </table>
      </div>
    </section>
  </main>
`

const rows = document.querySelector<HTMLTableSectionElement>('#flight-rows')!
const errorMessage = document.querySelector<HTMLParagraphElement>('#error-message')!
const updatedAt = document.querySelector<HTMLParagraphElement>('#updated-at')!

function formatTime(value: string): string {
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(new Date(value))
}

function escapeHtml(value: unknown): string {
  const element = document.createElement('span')
  element.textContent = value == null ? '' : String(value)
  return element.innerHTML
}

async function loadFlights(): Promise<void> {
  errorMessage.hidden = true
  try {
    const response = await fetch('/api/schedule', {
      headers: { Accept: 'application/json' },
    })
    if (!response.ok) {
      throw new Error(`Schedule request failed (${response.status})`)
    }
    const flights = await response.json() as FlightSchedule[]

    if (flights.length === 0) {
      rows.innerHTML = '<tr><td colspan="7">No flights are currently scheduled.</td></tr>'
    } else {
      rows.innerHTML = flights.map((flight) => `
        <tr>
          <td>${escapeHtml(flight.flightNumber)}</td>
          <td>${escapeHtml(flight.airline)}</td>
          <td>${escapeHtml(flight.origin)} → ${escapeHtml(flight.destination)}</td>
          <td>${escapeHtml(formatTime(flight.scheduledArrival))}</td>
          <td>${escapeHtml(flight.terminal || 'TBD')}</td>
          <td class="gate">${escapeHtml(flight.gateId || 'TBD')}</td>
          <td>${escapeHtml(flight.status)}</td>
        </tr>
      `).join('')
    }
    updatedAt.textContent = `Updated ${new Date().toLocaleTimeString()}`
  } catch (error) {
    rows.innerHTML = ''
    errorMessage.textContent = error instanceof Error
      ? error.message
      : 'Flight information unavailable'
    errorMessage.hidden = false
    updatedAt.textContent = 'Flight information unavailable'
  }
}

void loadFlights()
window.setInterval(() => void loadFlights(), 30000)
