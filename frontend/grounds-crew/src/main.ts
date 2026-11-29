import './style.css'

interface NotificationItem {
  notificationId: string
  flightNumber: string
  terminal: string
  gateId: string
  eta: string | null
  sentAt: string
  status: string
  acknowledged: boolean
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

        <label for="checklist">Readiness checklist</label>
        <textarea id="checklist" rows="5">Bags secured
Aircraft inspected
Crew ready</textarea>

        <button id="readiness-button" type="button">Signal readiness</button>
        <p id="readiness-result" role="status"></p>
      </aside>
    </section>
  </main>
`

const notificationList = document.querySelector<HTMLDivElement>('#notification-list')!
const notificationError = document.querySelector<HTMLParagraphElement>('#notification-error')!
const updatedAt = document.querySelector<HTMLParagraphElement>('#updated-at')!
const crewId = document.querySelector<HTMLInputElement>('#crew-id')!
const checklist = document.querySelector<HTMLTextAreaElement>('#checklist')!
const readinessButton = document.querySelector<HTMLButtonElement>('#readiness-button')!
const readinessResult = document.querySelector<HTMLParagraphElement>('#readiness-result')!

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

async function acknowledge(notificationId: string): Promise<void> {
  const crewIdValue = Number.parseInt(crewId.value, 10)
  if (!Number.isInteger(crewIdValue) || crewIdValue < 1) {
    notificationError.textContent = 'Enter a valid crew ID'
    notificationError.hidden = false
    return
  }

  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
  }
  const response = await fetch(
    `/api/notifications/${encodeURIComponent(notificationId)}/acknowledge`,
    {
      method: 'POST',
      headers,
      body: JSON.stringify({ crewId: crewIdValue }),
    },
  )
  if (!response.ok) {
    const result = await response.json()
    throw new Error(result.detail || 'Acknowledgement failed')
  }
  await loadNotifications()
}

async function loadNotifications(): Promise<void> {
  notificationError.hidden = true
  try {
    const response = await fetch('/api/notifications')
    if (!response.ok) {
      throw new Error(`Notification request failed (${response.status})`)
    }
    const notifications = await response.json() as NotificationItem[]

    if (notifications.length === 0) {
      notificationList.innerHTML = '<p>No incoming flight notifications.</p>'
    } else {
      notificationList.innerHTML = notifications.map((notification) => `
        <article class="notification">
          <div>
            <p class="notification-status">${escapeHtml(notification.status)}</p>
            <h3>Flight ${escapeHtml(notification.flightNumber)}</h3>
            <p>Terminal ${escapeHtml(notification.terminal)} — Gate ${escapeHtml(notification.gateId)}</p>
            <p>ETA ${escapeHtml(formatTime(notification.eta))}</p>
          </div>
          <button
            type="button"
            data-acknowledge="${escapeHtml(notification.notificationId)}"
            ${notification.acknowledged ? 'disabled' : ''}
          >
            ${notification.acknowledged ? 'Acknowledged' : 'Acknowledge arrival'}
          </button>
        </article>
      `).join('')

      notificationList.querySelectorAll<HTMLButtonElement>('[data-acknowledge]').forEach((button) => {
        button.addEventListener('click', () => {
          const notificationId = button.dataset.acknowledge
          if (!notificationId) {
            return
          }
          void acknowledge(notificationId).catch((error: unknown) => {
            notificationError.textContent = error instanceof Error
              ? error.message
              : 'Acknowledgement failed'
            notificationError.hidden = false
          })
        })
      })
    }
    updatedAt.textContent = `Updated ${new Date().toLocaleTimeString()}`
  } catch (error) {
    notificationError.textContent = error instanceof Error
      ? error.message
      : 'Notification load failed'
    notificationError.hidden = false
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

  readinessButton.disabled = true
  readinessResult.textContent = 'Sending readiness...'
  try {
    const headers: Record<string, string> = {
      'Content-Type': 'application/json',
    }
    const response = await fetch(`/api/grounds-crew/${crewIdValue}/readiness`, {
      method: 'POST',
      headers,
      body: JSON.stringify({ checklist: checklist.value }),
    })
    const result = await response.json()
    if (!response.ok) {
      throw new Error(result.detail || 'Readiness submission failed')
    }
    readinessResult.textContent = `Crew ${crewIdValue} marked ready`
  } catch (error) {
    readinessResult.textContent = error instanceof Error
      ? error.message
      : 'Readiness submission failed'
  } finally {
    readinessButton.disabled = false
  }
})


void loadNotifications()
window.setInterval(() => void loadNotifications(), 30000)
