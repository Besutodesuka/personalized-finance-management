export const BASE = process.env.NEXT_PUBLIC_API_URL ?? '/api'

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(BASE + path, init)
  if (!r.ok) {
    const text = await r.text()
    let message = text
    try {
      const { detail } = JSON.parse(text)
      if (typeof detail === 'string') message = detail
      // A value that is not allowed: one entry for each field.
      if (Array.isArray(detail)) message = detail.map((d) => d.msg).join('. ')
    } catch {
      // not JSON: show the raw text
    }
    throw new Error(message || `Request failed (${r.status})`)
  }
  return r.json()
}

export const api = {
  get: <T>(path: string) => req<T>(path),
  post: <T>(path: string, body: unknown) =>
    req<T>(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  put: <T>(path: string, body: unknown) =>
    req<T>(path, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  del: <T>(path: string) => req<T>(path, { method: 'DELETE' }),
  // No Content-Type header: the browser has to set the multipart boundary itself.
  upload: <T>(path: string, form: FormData) => req<T>(path, { method: 'POST', body: form }),
}
