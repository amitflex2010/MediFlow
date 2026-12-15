export class ApiError extends Error {
  status: number
  code: string
  details: unknown
  constructor(status: number, code: string, message: string, details?: unknown) {
    super(message)
    this.status = status
    this.code = code
    this.details = details
  }
}

let accessToken: string | null = null
let onSessionExpired: () => void = () => {}

export const setAccessToken = (t: string | null) => { accessToken = t }
export const setSessionExpiredHandler = (fn: () => void) => { onSessionExpired = fn }

async function raw(path: string, init: RequestInit = {}): Promise<Response> {
  const headers: Record<string, string> = { 'Content-Type': 'application/json' }
  if (accessToken) headers.Authorization = `Bearer ${accessToken}`
  return fetch(`/api/v1${path}`, { credentials: 'same-origin', ...init, headers: { ...headers, ...(init.headers as object) } })
}

let inflight: Promise<boolean> | null = null

// Concurrent callers (StrictMode, parallel requests) share one refresh: the server rotates
// the refresh token on every use, so two simultaneous calls would look like token replay.
export function refreshAccessToken(): Promise<boolean> {
  inflight ??= (async () => {
    const res = await raw('/auth/refresh', { method: 'POST' })
    if (!res.ok) { accessToken = null; return false }
    accessToken = (await res.json()).access_token
    return true
  })().finally(() => { inflight = null })
  return inflight
}

export async function api<T = unknown>(path: string, init?: RequestInit): Promise<T> {
  let res = await raw(path, init)
  if (res.status === 401 && !path.startsWith('/auth/') && (await refreshAccessToken())) {
    res = await raw(path, init)
  }
  if (res.status === 401 && !path.startsWith('/auth/')) onSessionExpired()
  if (!res.ok) {
    const body = await res.json().catch(() => null)
    throw new ApiError(res.status, body?.error?.code ?? 'unknown', body?.error?.message ?? res.statusText, body?.error?.details)
  }
  return res.status === 204 ? (undefined as T) : ((await res.json()) as T)
}

export const post = <T = unknown>(path: string, body?: unknown) =>
  api<T>(path, { method: 'POST', body: body === undefined ? undefined : JSON.stringify(body) })
export const patch = <T = unknown>(path: string, body: unknown) =>
  api<T>(path, { method: 'PATCH', body: JSON.stringify(body) })
