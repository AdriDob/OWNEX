/**
 * OWNEX frontend-next — API client.
 *
 * Contract rules (docs/v6.1/AUDIT_CONTRACTS.md §0):
 *  - `/api/*`  → authenticated namespace, JSON envelope `{version, data|error}`.
 *  - `/direct-work/*`, `/mobile/*` → root-mounted routers, no `/api` prefix,
 *    returned payloads are plain dicts/lists (still handled transparently).
 *
 * Auth: device-login flow — POST /api/auth/login {device_id} → Bearer token
 * persisted in localStorage. Every `/api` request sends `Authorization: Bearer`.
 * A 401 clears the session and notifies the auth store (redirect to /login).
 */

export const TOKEN_KEY = 'ownex-next-token'
export const DEVICE_KEY = 'ownex-next-device-id'

export class ApiError extends Error {
  status: number
  /** 'http' | 'network' | 'envelope' */
  kind: 'http' | 'network' | 'envelope'
  constructor(message: string, status: number, kind: ApiError['kind'] = 'http') {
    super(message)
    this.status = status
    this.kind = kind
  }
}

type UnauthorizedHandler = () => void
let onUnauthorized: UnauthorizedHandler | null = null
export function setUnauthorizedHandler(fn: UnauthorizedHandler | null) {
  onUnauthorized = fn
}

export function getToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY)
  } catch {
    return null
  }
}

export function setToken(token: string | null) {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token)
    else localStorage.removeItem(TOKEN_KEY)
  } catch {
    /* storage unavailable */
  }
}

export function getDeviceId(): string {
  try {
    const existing = localStorage.getItem(DEVICE_KEY)
    if (existing) return existing
    const id =
      typeof crypto !== 'undefined' && crypto.randomUUID
        ? crypto.randomUUID()
        : `${Date.now()}-${Math.random().toString(36).slice(2, 12)}`
    localStorage.setItem(DEVICE_KEY, id)
    return id
  } catch {
    return `${Date.now()}-${Math.random().toString(36).slice(2, 12)}`
  }
}

/** Normalize a caller-supplied path into a fetchable URL. */
export function resolvePath(path: string): string {
  if (path.startsWith('/')) return path
  return `/api/${path}`
}

function isEnvelope(payload: unknown): payload is { version?: string; data?: unknown; error?: string | null } {
  return (
    typeof payload === 'object' &&
    payload !== null &&
    ('data' in payload || 'error' in payload) &&
    ('version' in payload || 'error' in payload)
  )
}

export function unwrap(payload: unknown): unknown {
  if (isEnvelope(payload)) {
    if (payload.error) throw new ApiError(payload.error, 200, 'envelope')
    return payload.data
  }
  return payload
}

export interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  body?: unknown
  /** Query params appended to the path. */
  params?: Record<string, string | number | boolean | undefined | null>
  signal?: AbortSignal
}

export async function request<T = unknown>(path: string, opts: RequestOptions = {}): Promise<T> {
  const url = new URL(resolvePath(path), window.location.origin)
  if (opts.params) {
    for (const [k, v] of Object.entries(opts.params)) {
      if (v !== undefined && v !== null && v !== '') url.searchParams.set(k, String(v))
    }
  }

  const headers: Record<string, string> = { Accept: 'application/json' }
  const token = getToken()
  if (token && url.pathname.startsWith('/api')) {
    headers['Authorization'] = `Bearer ${token}`
  }
  if (opts.body !== undefined) headers['Content-Type'] = 'application/json'

  let res: Response
  try {
    res = await fetch(url.toString(), {
      method: opts.method ?? 'GET',
      headers,
      body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
      signal: opts.signal,
    })
  } catch (e) {
    throw new ApiError(e instanceof Error ? e.message : 'Network error', 0, 'network')
  }

  if (res.status === 401) {
    setToken(null)
    onUnauthorized?.()
    throw new ApiError('Sesión expirada o no autenticada', 401)
  }

  const text = await res.text()
  let payload: unknown = null
  if (text) {
    try {
      payload = JSON.parse(text)
    } catch {
      throw new ApiError(`Respuesta no-JSON del backend (${res.status})`, res.status)
    }
  }

  if (!res.ok) {
    const msg =
      (payload as { error?: string; detail?: string } | null)?.error ??
      (payload as { detail?: string } | null)?.detail ??
      `HTTP ${res.status}`
    throw new ApiError(String(msg), res.status)
  }

  return unwrap(payload) as T
}

export const api = {
  get: <T = unknown>(path: string, params?: RequestOptions['params'], signal?: AbortSignal) =>
    request<T>(path, { params, signal }),
  post: <T = unknown>(path: string, body?: unknown, signal?: AbortSignal) =>
    request<T>(path, { method: 'POST', body, signal }),
  put: <T = unknown>(path: string, body?: unknown, signal?: AbortSignal) =>
    request<T>(path, { method: 'PUT', body, signal }),
  delete: <T = unknown>(path: string, signal?: AbortSignal) => request<T>(path, { method: 'DELETE', signal }),
}

// ── Auth ────────────────────────────────────────────────────────────

export interface LoginResult {
  token: string
  refresh?: string
  device_id: string
  user_id?: string
  existing?: boolean
}

export async function login(deviceId: string): Promise<LoginResult> {
  const data = await request<LoginResult>('/api/auth/login', {
    method: 'POST',
    body: {
      device_id: deviceId,
      device_info: {
        app: 'ownex-frontend-next',
        user_agent: typeof navigator !== 'undefined' ? navigator.userAgent : 'unknown',
      },
    },
  })
  if (!data?.token) throw new ApiError('El backend no devolvió token', 200, 'envelope')
  setToken(data.token)
  return data
}

export async function logout(): Promise<void> {
  try {
    await api.post('/api/auth/logout', { device_id: getDeviceId() })
  } catch {
    /* best effort */
  }
  setToken(null)
}
