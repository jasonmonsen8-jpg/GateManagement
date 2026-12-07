import './style.css'
import { createApiClient } from '../../shared/api'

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
      <aside class="panel alerts-panel">
        <h2>Readiness and notification alerts</h2>
        <p id="alerts-error" class="error" role="alert" hidden></p>
        <ul id="alerts-list"></ul>
      </aside>

      <div class="flights-and-assignment">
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
          <h3>Prepare the assignment</h3>
          <p>Choose the gate and crew, and confirm landing conditions for the flight you intend to select below.</p>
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
          <p id="gate-error" class="error" role="alert" hidden></p>

          <label for="recipient-crew-id">Grounds Crew ID</label>
          <input id="recipient-crew-id" type="number" min="1" step="1" value="1">

          <label for="landing-confirmed">
            <input id="landing-confirmed" type="checkbox">
            I confirm landing conditions
          </label>

          <h3>Select and send</h3>
          <label for="selected-flight">Flight</label>
          <select id="selected-flight">
            <option value="">Select a flight</option>
          </select>
          <button id="assign-button" type="button" disabled>Assign gate</button>
          <p id="assignment-result" role="status"></p>
          <h3>Report departure</h3>
          <p>Use the selected flight above to release its assigned gate.</p>
          <button id="departure-button" type="button" disabled>Report departure</button>
          <p id="departure-result" role="status"></p>
        </aside>
      </div>
    </section>
  </main>
`

const flightRows = document.querySelector<HTMLTableSectionElement>('#flight-rows')!
const flightError = document.querySelector<HTMLParagraphElement>('#flight-error')!
const selectedFlight = document.querySelector<HTMLSelectElement>('#selected-flight')!
const terminalFilter = document.querySelector<HTMLSelectElement>('#terminal-filter')!
const selectedGate = document.querySelector<HTMLSelectElement>('#selected-gate')!
const gateError = document.querySelector<HTMLParagraphElement>('#gate-error')!
const landingConfirmed = document.querySelector<HTMLInputElement>('#landing-confirmed')!
const recipientCrewId = document.querySelector<HTMLInputElement>('#recipient-crew-id')!
const assignButton = document.querySelector<HTMLButtonElement>('#assign-button')!
const assignmentResult = document.querySelector<HTMLParagraphElement>('#assignment-result')!
const departureButton = document.querySelector<HTMLButtonElement>('#departure-button')!
const departureResult = document.querySelector<HTMLParagraphElement>('#departure-result')!
const updatedAt = document.querySelector<HTMLParagraphElement>('#updated-at')!
const alertsError = document.querySelector<HTMLParagraphElement>('#alerts-error')!
const alertsList = document.querySelector<HTMLUListElement>('#alerts-list')!
const apiFetch = createApiClient(app, () => {
  void loadFlights()
  void loadGates()
  void loadAlerts()
})

let flights: FlightSchedule[] = []
let flightOptionsSnapshot = ''
let gateOptionsSnapshot = ''
let gatesAvailable = false
let flightsLoading = false
let gatesLoading = false
let alertsLoading = false
let departureSending = false
let assignmentSending = false
let maintenanceGates = new Set<string>()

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
  if (gatesLoading) return
  gatesLoading = true
  const terminal = terminalFilter.value
  const path = terminal
    ? `/api/gates/available?terminal=${encodeURIComponent(terminal)}`
    : '/api/gates/available'

  try {
    const response = await apiFetch(path)
    if (!response.ok) {
      throw new Error(`Available gate request failed (${response.status})`)
    }
    const gates = await response.json() as AvailableGate[]
    if (terminalFilter.value !== terminal) return
    const options = '<option value="">Select a gate</option>' + gates.map((gate) =>
      `<option value="${escapeHtml(gate.gateNumber)}">${escapeHtml(gate.gateNumber)} — Terminal ${escapeHtml(gate.terminal)}</option>`
    ).join('')
    if (options !== gateOptionsSnapshot) {
      const previous = selectedGate.value
      selectedGate.innerHTML = options
      selectedGate.value = previous
      gateOptionsSnapshot = options
    }
    gatesAvailable = true
    gateError.hidden = true
  } catch (error) {
    gatesAvailable = false
    gateError.textContent = error instanceof Error ? error.message : 'Available gates unavailable'
    gateError.hidden = false
  } finally {
    gatesLoading = false
  }
  updateAssignButton()
}

async function loadFlights(): Promise<void> {
  if (flightsLoading) return
  flightsLoading = true
  flightError.hidden = true
  try {
    const response = await apiFetch('/api/schedule')
    if (!response.ok) {
      throw new Error(`Schedule request failed (${response.status})`)
    }
    flights = await response.json() as FlightSchedule[]

    flightRows.innerHTML = flights.length === 0
      ? '<tr><td colspan="6">No flights are currently scheduled.</td></tr>'
      : flights.map((flight) => {
        let displayStatus = flight.status
        if (flight.gateId && maintenanceGates.has(flight.gateId) && flight.status === 'GateAssigned') {
          displayStatus = 'Needs Reassignment'
        }
        return `
          <tr>
            <td>${escapeHtml(flight.flightNumber)}</td>
            <td>${escapeHtml(flight.origin)} → ${escapeHtml(flight.destination)}</td>
            <td>${escapeHtml(formatTime(flight.scheduledArrival))}</td>
            <td>${escapeHtml(flight.terminal || 'TBD')}</td>
            <td>${escapeHtml(flight.gateId || 'TBD')}</td>
            <td>${escapeHtml(displayStatus)}</td>
          </tr>
        `
      }).join('')

    const options = '<option value="">Select a flight</option>' + flights.map((flight) =>
        `<option value="${escapeHtml(flight.flightNumber)}">${escapeHtml(flight.flightNumber)} — ${escapeHtml(flight.origin)} → ${escapeHtml(flight.destination)}</option>`
      ).join('')
    if (options !== flightOptionsSnapshot) {
      const previous = selectedFlight.value
      selectedFlight.innerHTML = options
      selectedFlight.value = previous
      flightOptionsSnapshot = options
      updateAssignButton()
    }
    updatedAt.textContent = `Updated ${new Date().toLocaleTimeString()}`
  } catch (error) {
    flightError.textContent = error instanceof Error ? error.message : 'Flight load failed'
    flightError.hidden = false
    updatedAt.textContent = 'Flight information unavailable'
  } finally {
    flightsLoading = false
  }
}

async function loadAlerts(): Promise<void> {
  if (alertsLoading) return
  alertsLoading = true
  try {
    const response = await apiFetch('/api/alerts?recipient=flight_control')
    if (!response.ok) throw new Error(`Alert request failed (${response.status})`)
    const alerts = await response.json() as { message: string, createdAt: string, kind?: string }[]
    
    // Extract maintenance gates from alerts
    maintenanceGates.clear()
    for (const alert of alerts) {
      const gateMatch = alert.message.match(/gate\s+([A-Z]\d+)/i)
      if (gateMatch && alert.kind === 'gate_maintenance') {
        maintenanceGates.add(gateMatch[1])
      }
    }
    
    alertsList.replaceChildren()
    if (alerts.length === 0) {
      const item = document.createElement('li')
      item.textContent = 'No alerts.'
      alertsList.append(item)
    }
    for (const alert of alerts) {
      const item = document.createElement('li')
      item.textContent = `${alert.message} (${formatTime(alert.createdAt)})`
      alertsList.append(item)
    }
    alertsError.hidden = true
  } catch (error) {
    alertsError.textContent = error instanceof Error ? error.message : 'Unable to load alerts'
    alertsError.hidden = false
  } finally {
    alertsLoading = false
  }
}

function updateAssignButton(): void {
  const crew = Number(recipientCrewId.value)
  assignButton.disabled = assignmentSending || !gatesAvailable || selectedFlight.value === '' || selectedGate.value === '' || !landingConfirmed.checked || !Number.isSafeInteger(crew) || crew < 1
  const flight = flights.find((item) => item.flightNumber === selectedFlight.value)
  departureButton.disabled = departureSending || !flight?.gateId || flight.status === 'Departed'
}

async function assignGate(): Promise<void> {
  if (assignmentSending) return
  const flightNumber = selectedFlight.value
  const gateId = selectedGate.value
  const crewId = Number(recipientCrewId.value)
  if (!flightNumber || !gateId || !landingConfirmed.checked || !Number.isSafeInteger(crewId) || crewId < 1) {
    return
  }

  assignmentSending = true
  updateAssignButton()
  assignmentResult.textContent = 'Assigning gate...'
  try {
    const headers: Record<string, string> = {
      'Content-Type': 'application/json',
    }
    const response = await apiFetch(`/api/gates/${encodeURIComponent(gateId)}/assign`, {
      method: 'POST',
      headers,
      body: JSON.stringify({ flightNumber, landingConditionsConfirmed: true, crewId }),
    })
    const result = await response.json()
    if (!response.ok) {
      throw new Error(result.detail || 'Gate assignment failed')
    }
    assignmentResult.textContent = result.status === 'NotificationFailed'
      ? `Assigned ${gateId} to ${flightNumber}, but notification delivery failed. Follow up manually.`
      : `Assigned ${gateId} to ${flightNumber}`
    landingConfirmed.checked = false
    await Promise.all([loadFlights(), loadGates()])
  } catch (error) {
    assignmentResult.textContent = error instanceof Error ? error.message : 'Gate assignment failed'
    await loadGates()
  } finally {
    assignmentSending = false
    updateAssignButton()
  }
}

async function reportDeparture(): Promise<void> {
  const flight = flights.find((item) => item.flightNumber === selectedFlight.value)
  if (!flight?.gateId || departureSending) return
  if (!window.confirm(`Confirm ${flight.flightNumber} has left gate ${flight.gateId}?`)) return
  departureSending = true
  updateAssignButton()
  try {
    const response = await apiFetch(`/api/flights/${encodeURIComponent(flight.flightNumber)}/departure`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ gateId: flight.gateId }),
    })
    const result = await response.json()
    if (!response.ok) throw new Error(result.detail || 'Unable to report departure')
    departureResult.textContent = `${flight.flightNumber} departed; gate ${flight.gateId} is available.`
    await Promise.all([loadFlights(), loadGates()])
  } catch (error) {
    departureResult.textContent = error instanceof Error ? error.message : 'Unable to report departure'
    await Promise.all([loadFlights(), loadGates()])
  } finally {
    departureSending = false
    updateAssignButton()
  }
}

selectedFlight.addEventListener('change', updateAssignButton)
selectedGate.addEventListener('change', updateAssignButton)
landingConfirmed.addEventListener('change', updateAssignButton)
recipientCrewId.addEventListener('input', updateAssignButton)
terminalFilter.addEventListener('change', () => {
  gatesAvailable = false
  selectedGate.value = ''
  updateAssignButton()
  void loadGates()
})
assignButton.addEventListener('click', () => void assignGate())
departureButton.addEventListener('click', () => void reportDeparture())

void loadFlights()
void loadGates()
void loadAlerts()
window.setInterval(() => {
  void loadFlights()
  void loadGates()
  void loadAlerts()
}, 1000)
