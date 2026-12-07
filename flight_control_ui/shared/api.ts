const apiBase = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/+$/, '')
if (apiBase) {
  const url = new URL(apiBase)
  if (url.username || url.password || url.search || url.hash ||
      (url.protocol !== 'https:' && !(url.protocol === 'http:' && ['localhost', '127.0.0.1'].includes(url.hostname)))) {
    throw new Error('VITE_API_BASE_URL must use HTTPS, except for localhost')
  }
}

export function apiFetch(path: string, init?: RequestInit): Promise<Response> {
  return fetch(`${apiBase}${path}`, init)
}
