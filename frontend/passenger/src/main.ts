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
      <label for="flight-direction">Flight direction</label>
      <select id="flight-direction">
        <option value="incoming">Incoming</option>
        <option value="outgoing">Outgoing</option>
      </select>
      <p id="error-message" class="error" role="alert" hidden></p>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th scope="col"><button type="button" data-sort="flightNumber">Flight</button></th>
              <th scope="col"><button type="button" data-sort="airline">Airline</button></th>
              <th scope="col"><button type="button" data-sort="route">Route</button></th>
              <th scope="col"><button type="button" data-sort="time">Scheduled time</button></th>
              <th scope="col"><button type="button" data-sort="terminal">Terminal</button></th>
              <th scope="col"><button type="button" data-sort="gateId">Gate</button></th>
              <th scope="col"><button type="button" data-sort="status">Status</button></th>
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
const direction = document.querySelector<HTMLSelectElement>('#flight-direction')!
type SortKey = 'flightNumber' | 'airline' | 'route' | 'time' | 'terminal' | 'gateId' | 'status'
let sortKey: SortKey = 'flightNumber'
let sortAscending = true
let flights: FlightSchedule[] = []
let flightsLoading = false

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

function sortValue(flight: FlightSchedule, key: SortKey): string {
  if (key === 'route') return `${flight.origin} ${flight.destination}`
  if (key === 'time') return direction.value === 'outgoing' ? flight.scheduledDeparture : flight.scheduledArrival
  return flight[key] || ''
}

function renderFlights(): void {
  const sorted = [...flights].sort((a, b) => {
    const result = sortKey === 'time'
      ? Date.parse(sortValue(a, sortKey)) - Date.parse(sortValue(b, sortKey))
      : sortValue(a, sortKey).localeCompare(sortValue(b, sortKey), undefined, { numeric: true })
    return sortAscending ? result : -result
  })
  for (const button of document.querySelectorAll<HTMLButtonElement>('[data-sort]')) {
    const header = button.closest('th')!
    if (button.dataset.sort === sortKey) {
      header.setAttribute('aria-sort', sortAscending ? 'ascending' : 'descending')
    } else {
      header.removeAttribute('aria-sort')
    }
  }
  rows.innerHTML = sorted.length === 0
    ? '<tr><td colspan="7">No flights are currently scheduled.</td></tr>'
    : sorted.map((flight) => `
        <tr>
          <td>${escapeHtml(flight.flightNumber)}</td>
          <td>${escapeHtml(flight.airline)}</td>
          <td>${escapeHtml(flight.origin)} → ${escapeHtml(flight.destination)}</td>
          <td>${escapeHtml(formatTime(direction.value === 'outgoing' ? flight.scheduledDeparture : flight.scheduledArrival))}</td>
          <td>${escapeHtml(flight.terminal || 'TBD')}</td>
          <td class="gate">${escapeHtml(flight.gateId || 'TBD')}</td>
          <td>${escapeHtml(flight.status)}</td>
        </tr>
      `).join('')
}

async function loadFlights(): Promise<void> {
  if (flightsLoading) return
  flightsLoading = true
  errorMessage.hidden = true
  try {
    const response = await fetch('/api/schedule', {
      headers: { Accept: 'application/json' },
    })
    if (!response.ok) {
      throw new Error(`Schedule request failed (${response.status})`)
    }
    flights = await response.json() as FlightSchedule[]
    renderFlights()
    updatedAt.textContent = `Updated ${new Date().toLocaleTimeString()}`
  } catch (error) {
    rows.innerHTML = ''
    errorMessage.textContent = error instanceof Error
      ? error.message
      : 'Flight information unavailable'
    errorMessage.hidden = false
    updatedAt.textContent = 'Flight information unavailable'
  } finally {
    flightsLoading = false
  }
}

direction.addEventListener('change', renderFlights)
document.querySelectorAll<HTMLButtonElement>('[data-sort]').forEach((button) => {
  button.addEventListener('click', () => {
    const key = button.dataset.sort as SortKey
    sortAscending = sortKey === key ? !sortAscending : true
    sortKey = key
    renderFlights()
  })
})
void loadFlights()
window.setInterval(() => void loadFlights(), 1000)
