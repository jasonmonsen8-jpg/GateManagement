import './auth.css'

const apiBase = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/+$/, '')
if (apiBase) {
  const url = new URL(apiBase)
  if (url.username || url.password || url.search || url.hash ||
      (url.protocol !== 'https:' && !(url.protocol === 'http:' && ['localhost', '127.0.0.1'].includes(url.hostname)))) {
    throw new Error('VITE_API_BASE_URL must use HTTPS, except for localhost')
  }
}

export function createApiClient(app: HTMLDivElement, onLogin: () => void) {
  const storageKey = `gate-demo-token:${apiBase}`
  let token = sessionStorage.getItem(storageKey)
  let loginRequired = Boolean(apiBase) && !token
  const contentElement = app.querySelector<HTMLElement>('main')
  if (!contentElement) throw new Error('Application content was not found')
  const content: HTMLElement = contentElement

  const login = document.createElement('main')
  login.innerHTML = `
    <form class="panel auth-form">
      <h1>Sign in</h1>
      <label for="auth-username">Username</label>
      <input id="auth-username" name="username" autocomplete="username" required>
      <label for="auth-password">Password</label>
      <input id="auth-password" name="password" type="password" autocomplete="current-password" required>
      <button type="submit">Sign in</button>
      <p class="error" role="alert" hidden></p>
    </form>
  `
  app.prepend(login)
  const form = login.querySelector<HTMLFormElement>('form')!
  const error = login.querySelector<HTMLParagraphElement>('[role="alert"]')!
  const signOut = document.createElement('button')
  signOut.type = 'button'
  signOut.textContent = 'Sign out'
  content.querySelector('header')?.append(signOut)

  function showState(): void {
    login.hidden = !loginRequired
    content.hidden = loginRequired
    signOut.hidden = !token || loginRequired
  }
  showState()

  form.addEventListener('submit', async (event) => {
    event.preventDefault()
    const submit = form.querySelector<HTMLButtonElement>('button')!
    const username = form.querySelector<HTMLInputElement>('#auth-username')!
    const password = form.querySelector<HTMLInputElement>('#auth-password')!
    submit.disabled = true
    error.hidden = true
    try {
      const response = await fetch(`${apiBase}/api/auth/login`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username: username.value, password: password.value }),
      })
      if (!response.ok) throw new Error(`Sign in failed (${response.status})`)
      const result = await response.json() as { access_token?: unknown }
      if (typeof result.access_token !== 'string' || !result.access_token) {
        throw new Error('Invalid sign-in response')
      }
      token = result.access_token
      sessionStorage.setItem(storageKey, token)
      password.value = ''
      loginRequired = false
      showState()
      onLogin()
    } catch (reason) {
      error.textContent = reason instanceof Error ? reason.message : 'Sign in failed'
      error.hidden = false
    } finally {
      submit.disabled = false
    }
  })

  signOut.addEventListener('click', async () => {
    signOut.disabled = true
    try {
      const response = await fetch(`${apiBase}/api/auth/logout`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}` },
      })
      if (!response.ok && response.status !== 401) throw new Error(`Sign out failed (${response.status})`)
      token = null
      sessionStorage.removeItem(storageKey)
      loginRequired = true
      showState()
    } catch (reason) {
      window.alert(reason instanceof Error ? reason.message : 'Sign out failed')
    } finally {
      signOut.disabled = false
    }
  })

  return async function apiFetch(path: string, init?: RequestInit): Promise<Response> {
    if (loginRequired) throw new Error('Sign in to continue')
    const requestToken = token
    const headers = new Headers(init?.headers)
    if (requestToken) headers.set('Authorization', `Bearer ${requestToken}`)
    const response = await fetch(`${apiBase}${path}`, { ...init, headers })
    if (response.status === 401 && token === requestToken) {
      token = null
      sessionStorage.removeItem(storageKey)
      loginRequired = true
      showState()
    }
    return response
  }
}
