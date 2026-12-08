import './style.css'
import { apiFetch } from '../../shared/api'

interface NotificationItem {
  notificationId: string
  flightNumber: string
  terminal: string
  gateId: string
  eta: string | null
  sentAt: string
  status: string
  active: boolean
  acknowledged: boolean
  received: boolean
  recipientCrewId: number | null
}

const app = document.querySelector<HTMLDivElement>('#app')

if (!app) {
  throw new Error('Grounds Crew application root was not found')
}

app.innerHTML = `
  <main>
    <header>
      <p class="eyebrow">Westlake Airport</p>
      <h1>Grounds Crew</h1>
      <p id="updated-at" role="status">Loading assignments...</p>
    </header>

    <section class="crew-grid">
      <article class="panel">
        <h2>Incoming flight notifications</h2>
        <p id="notification-error" class="error" role="alert" hidden></p>
        <div id="notification-list" class="notification-list">
          Loading notifications...
        </div>
      </article>

      <aside class="panel readiness">
        <h2>Departure readiness</h2>
        <label for="crew-id">Crew ID</label>
        <input id="crew-id" type="number" min="1" value="1">

        <label for="readiness-assignment">Flight and gate assignment</label>
        <select id="readiness-assignment">
          <option value="">No assignment selected</option>
        </select>

        <label for="checklist">Readiness checklist</label>
        <textarea id="checklist" rows="5">Bags secured
Aircraft inspected
Crew ready</textarea>

        <button id="readiness-button" type="button">Signal readiness</button>
        <p id="readiness-result" role="status"></p>
        <h2>Report a gate issue</h2>
        <p>Use the selected flight and gate assignment above. Flight Control will choose a replacement.</p>
        <button id="gate-issue-button" type="button">Report gate unavailable</button>
        <p id="gate-issue-result" role="status"></p>
      </aside>
    </section>
  </main>
`

const notificationList = document.querySelector<HTMLDivElement>('#notification-list')!
const notificationError = document.querySelector<HTMLParagraphElement>('#notification-error')!
const updatedAt = document.querySelector<HTMLParagraphElement>('#updated-at')!
const crewId = document.querySelector<HTMLInputElement>('#crew-id')!
const readinessAssignment = document.querySelector<HTMLSelectElement>('#readiness-assignment')!
const checklist = document.querySelector<HTMLTextAreaElement>('#checklist')!
const readinessButton = document.querySelector<HTMLButtonElement>('#readiness-button')!
const readinessResult = document.querySelector<HTMLParagraphElement>('#readiness-result')!
const gateIssueButton = document.querySelector<HTMLButtonElement>('#gate-issue-button')!
const gateIssueResult = document.querySelector<HTMLParagraphElement>('#gate-issue-result')!
let notificationsLoading = false
let assignmentOptionsSnapshot = ''

function escapeHtml(value: unknown): string {
  const element = document.createElement('span')
  element.textContent = value == null ? '' : String(value)
  return element.innerHTML
}

function formatTime(value: string | null): string {
  if (!value) {
    return 'Not available'
  }
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(new Date(value))
}

async function loadNotifications(): Promise<void> {
  if (notificationsLoading) return
  notificationsLoading = true
  notificationError.hidden = true
  try {
    const selectedCrewId = Number(crewId.value)
    if (!Number.isSafeInteger(selectedCrewId) || selectedCrewId < 1) {
      notificationList.replaceChildren()
      throw new Error('Enter a valid crew ID')
    }
    const response = await apiFetch(`/api/notifications?crewId=${selectedCrewId}`)
    if (!response.ok) {
      throw new Error(`Notification request failed (${response.status})`)
    }
    const notifications = await response.json() as NotificationItem[]
    if (Number(crewId.value) !== selectedCrewId) return

    const assignments = notifications.filter((notification) => notification.recipientCrewId === selectedCrewId)
      .sort((a, b) => Number(b.active) - Number(a.active) || Date.parse(b.sentAt) - Date.parse(a.sentAt))
    
    // Prefer the active assignment when showing one notification per flight.
    const seenFlights = new Set<string>()
    const uniqueNotifications = assignments.filter((notification) => {
      if (seenFlights.has(notification.flightNumber)) {
        return false
      }
      seenFlights.add(notification.flightNumber)
      return true
    })
    const activeAssignments = uniqueNotifications.filter((notification) => notification.active)
    const optionsSnapshot = JSON.stringify(activeAssignments.map(({ notificationId, flightNumber, terminal, gateId }) =>
      [notificationId, flightNumber, terminal, gateId]))
    if (optionsSnapshot !== assignmentOptionsSnapshot) {
      const selected = readinessAssignment.value
      readinessAssignment.replaceChildren(new Option('Select an assignment', ''))
      for (const assignment of activeAssignments) {
        readinessAssignment.add(new Option(
          `${assignment.flightNumber} — Gate ${assignment.gateId} (Terminal ${assignment.terminal})`,
          assignment.notificationId,
        ))
      }
      readinessAssignment.value = activeAssignments.some((assignment) => assignment.notificationId === selected)
        ? selected
        : selected ? '' : activeAssignments[0]?.notificationId || ''
      assignmentOptionsSnapshot = optionsSnapshot
    }

    if (uniqueNotifications.length === 0) {
      notificationList.innerHTML = '<p>No incoming flight notifications.</p>'
    } else {
      notificationList.innerHTML = uniqueNotifications.map((notification) => {
        let badgeStatus = 'pending'
        let badgeText = 'Pending Readiness'
        
        if (!notification.active) {
          badgeStatus = 'ended'
          badgeText = 'Assignment ended'
        } else if (notification.status === 'Maintenance') {
          badgeStatus = 'reassignment'
          badgeText = 'Gate Unavailable - Reassign'
        } else if (notification.acknowledged) {
          badgeStatus = 'ready'
          badgeText = 'Ready'
        }
        
        return `
        <article class="notification">
          <div>
            <p class="notification-status">${escapeHtml(notification.status)}</p>
            <h3>Flight ${escapeHtml(notification.flightNumber)}</h3>
            <p>Terminal ${escapeHtml(notification.terminal)} — Gate ${escapeHtml(notification.gateId)}</p>
            <p>ETA ${escapeHtml(formatTime(notification.eta))}</p>
          </div>
          <span class="notification-badge" data-status="${badgeStatus}">
            ${badgeText}
          </span>
        </article>
      `
      }).join('')

      const unreceived = uniqueNotifications.filter((notification) => !notification.received)
      for (let index = 0; index < unreceived.length; index += 500) {
        const receipt = await apiFetch('/api/notifications/receipts', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            crewId: selectedCrewId,
            notificationIds: unreceived.slice(index, index + 500).map((notification) => notification.notificationId),
          }),
        })
        if (!receipt.ok) throw new Error(`Notification receipt could not be recorded (${receipt.status})`)
      }
    }
    updatedAt.textContent = `Updated ${new Date().toLocaleTimeString()}`
  } catch (error) {
    notificationError.textContent = error instanceof Error
      ? error.message
      : 'Notification load failed'
    notificationError.hidden = false
  } finally {
    notificationsLoading = false
  }
}

readinessButton.addEventListener('click', async () => {
  const crewIdValue = Number.parseInt(crewId.value, 10)
  if (!Number.isInteger(crewIdValue) || crewIdValue < 1) {
    readinessResult.textContent = 'Enter a valid crew ID'
    return
  }
  if (!checklist.value.trim()) {
    readinessResult.textContent = 'Enter a readiness checklist'
    return
  }
  if (!readinessAssignment.value) {
    readinessResult.textContent = 'Select a flight and gate assignment'
    return
  }

  readinessButton.disabled = true
  readinessResult.textContent = 'Sending readiness...'
  try {
    const headers: Record<string, string> = {
      'Content-Type': 'application/json',
    }
    const response = await apiFetch(`/api/grounds-crew/${crewIdValue}/readiness`, {
      method: 'POST',
      headers,
      body: JSON.stringify({ checklist: checklist.value, notificationId: readinessAssignment.value }),
    })
    const result = await response.json()
    if (!response.ok) {
      throw new Error(result.detail || 'Readiness submission failed')
    }
    readinessResult.textContent = `Crew ${crewIdValue} marked ready`
    await loadNotifications()
  } catch (error) {
    readinessResult.textContent = error instanceof Error
      ? error.message
      : 'Readiness submission failed'
  } finally {
    readinessButton.disabled = false
  }
})

gateIssueButton.addEventListener('click', async () => {
  const crewIdValue = Number(crewId.value)
  if (!Number.isSafeInteger(crewIdValue) || crewIdValue < 1) {
    gateIssueResult.textContent = 'Enter a valid crew ID'
    return
  }
  if (!readinessAssignment.value) {
    gateIssueResult.textContent = 'Select a flight and gate assignment'
    return
  }

  gateIssueButton.disabled = true
  gateIssueResult.textContent = 'Reporting gate issue...'
  try {
    const response = await apiFetch(`/api/grounds-crew/${crewIdValue}/gate-issue`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ notificationId: readinessAssignment.value }),
    })
    const result = await response.json() as { detail?: string, gateId?: string }
    if (!response.ok) throw new Error(result.detail || 'Gate issue report failed')
    gateIssueResult.textContent = `Gate ${result.gateId} reported unavailable. Flight Control has been alerted.`
    void loadNotifications()
  } catch (error) {
    gateIssueResult.textContent = error instanceof Error ? error.message : 'Gate issue report failed'
    void loadNotifications()
  } finally {
    gateIssueButton.disabled = false
  }
})

crewId.addEventListener('input', () => {
  notificationList.replaceChildren()
  readinessAssignment.replaceChildren(new Option('No assignment selected', ''))
  assignmentOptionsSnapshot = ''
  void loadNotifications()
})

void loadNotifications()
window.setInterval(() => void loadNotifications(), 1000)
