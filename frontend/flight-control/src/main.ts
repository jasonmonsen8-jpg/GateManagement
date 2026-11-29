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

interface AvailableGate {
  gateNumber: string
  terminal: string
  status: string
}

const app = document.querySelector<HTMLDivElement>('#app')

if (!app) {
  throw new Error('Flight Control application root was not found')
}

app.innerHTML = `
  <main>
    <header>
      <p class="eyebrow">Westlake Airport</p>
      <h1>Flight Control</h1>
      <p id="updated-at" role="status">Loading flight operations...</p>
    </header>

    <section class="control-grid">
      <article class="panel">
        <h2>Incoming and outgoing flights</h2>
        <p id="flight-error" class="error" role="alert" hidden></p>
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Flight</th>
                <th>Route</th>
                <th>Arrival</th>
                <th>Terminal</th>
                <th>Gate</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody id="flight-rows">
              <tr><td colspan="6">Loading flights...</td></tr>
            </tbody>
          </table>
        </div>
      </article>

      <aside class="panel assignment">
        <h2>Gate assignment</h2>
        <label for="selected-flight">Flight</label>
        <select id="selected-flight">
          <option value="">Select a flight</option>
        </select>

        <label for="terminal-filter">Terminal</label>
        <select id="terminal-filter">
          <option value="">All terminals</option>
          <option value="1">Terminal 1</option>
          <option value="2">Terminal 2</option>
          <option value="3">Terminal 3</option>
          <option value="4">Terminal 4</option>
        </select>

        <label for="selected-gate">Available gate</label>
        <select id="selected-gate">
          <option value="">Select a gate</option>
        </select>

        <button id="assign-button" type="button" disabled>Assign gate</button>
        <p id="assignment-result" role="status"></p>
      </aside>
    </section>
  </main>
`

const flightRows = document.querySelector<HTMLTableSectionElement>('#flight-rows')!
const flightError = document.querySelector<HTMLParagraphElement>('#flight-error')!
const selectedFlight = document.querySelector<HTMLSelectElement>('#selected-flight')!
const terminalFilter = document.querySelector<HTMLSelectElement>('#terminal-filter')!
const selectedGate = document.querySelector<HTMLSelectElement>('#selected-gate')!
const assignButton = document.querySelector<HTMLButtonElement>('#assign-button')!
const assignmentResult = document.querySelector<HTMLParagraphElement>('#assignment-result')!
const updatedAt = document.querySelector<HTMLParagraphElement>('#updated-at')!

let flights: FlightSchedule[] = []

function escapeHtml(value: unknown): string {
  const element = document.createElement('span')
  element.textContent = value == null ? '' : String(value)
  return element.innerHTML
}

function formatTime(value: string): string {
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(new Date(value))
}

async function loadGates(): Promise<void> {
  const terminal = terminalFilter.value
  const path = terminal
    ? `/api/gates/available?terminal=${encodeURIComponent(terminal)}`
    : '/api/gates/available'

  const response = await fetch(path)
  if (!response.ok) {
    throw new Error(`Available gate request failed (${response.status})`)
  }
  const gates = await response.json() as AvailableGate[]
  selectedGate.innerHTML = '<option value="">Select a gate</option>'
  selectedGate.insertAdjacentHTML(
    'beforeend',
    gates.map((gate) =>
      `<option value="${escapeHtml(gate.gateNumber)}">${escapeHtml(gate.gateNumber)} — Terminal ${escapeHtml(gate.terminal)}</option>`
    ).join(''),
  )
  updateAssignButton()
}

async function loadFlights(): Promise<void> {
  flightError.hidden = true
  try {
    const response = await fetch('/api/schedule')
    if (!response.ok) {
      throw new Error(`Schedule request failed (${response.status})`)
    }
    flights = await response.json() as FlightSchedule[]

    flightRows.innerHTML = flights.length === 0
      ? '<tr><td colspan="6">No flights are currently scheduled.</td></tr>'
      : flights.map((flight) => `
          <tr>
            <td>${escapeHtml(flight.flightNumber)}</td>
            <td>${escapeHtml(flight.origin)} → ${escapeHtml(flight.destination)}</td>
            <td>${escapeHtml(formatTime(flight.scheduledArrival))}</td>
            <td>${escapeHtml(flight.terminal || 'TBD')}</td>
            <td>${escapeHtml(flight.gateId || 'TBD')}</td>
            <td>${escapeHtml(flight.status)}</td>
          </tr>
        `).join('')

    selectedFlight.innerHTML = '<option value="">Select a flight</option>'
    selectedFlight.insertAdjacentHTML(
      'beforeend',
      flights.map((flight) =>
        `<option value="${escapeHtml(flight.flightNumber)}">${escapeHtml(flight.flightNumber)} — ${escapeHtml(flight.origin)} → ${escapeHtml(flight.destination)}</option>`
      ).join(''),
    )
    updatedAt.textContent = `Updated ${new Date().toLocaleTimeString()}`
  } catch (error) {
    flightError.textContent = error instanceof Error ? error.message : 'Flight load failed'
    flightError.hidden = false
    updatedAt.textContent = 'Flight information unavailable'
  }
}

function updateAssignButton(): void {
  assignButton.disabled = selectedFlight.value === '' || selectedGate.value === ''
}

async function assignGate(): Promise<void> {
  const flightNumber = selectedFlight.value
  const gateId = selectedGate.value
  if (!flightNumber || !gateId) {
    return
  }

  assignButton.disabled = true
  assignmentResult.textContent = 'Assigning gate...'
  try {
    const headers: Record<string, string> = {
      'Content-Type': 'application/json',
    }
    const response = await fetch(`/api/gates/${encodeURIComponent(gateId)}/assign`, {
      method: 'POST',
      headers,
      body: JSON.stringify({ flightNumber }),
    })
    const result = await response.json()
    if (!response.ok) {
      throw new Error(result.detail || 'Gate assignment failed')
    }
    assignmentResult.textContent = `Assigned ${gateId} to ${flightNumber}`
    await Promise.all([loadFlights(), loadGates()])
  } catch (error) {
    assignmentResult.textContent = error instanceof Error ? error.message : 'Gate assignment failed'
  } finally {
    updateAssignButton()
  }
}

selectedFlight.addEventListener('change', updateAssignButton)
selectedGate.addEventListener('change', updateAssignButton)
terminalFilter.addEventListener('change', () => void loadGates())
assignButton.addEventListener('click', () => void assignGate())

void loadFlights()
void loadGates()
window.setInterval(() => {
  void loadFlights()
  void loadGates()
}, 30000)
