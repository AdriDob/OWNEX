// Typed API client for the OWNEX backend. Same-origin via Vite proxy (/api).
// Auth: Bearer token in memory (preferred) — session cookie also works via
// credentials:'include'. CSRF header is injected globally by lib/csrf.ts.

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message)
    this.name = 'ApiError'
  }
}

const TOKEN_KEY = 'ownex-workspace-token'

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

interface RequestOptions {
  method?: string
  body?: unknown
  params?: Record<string, string | number | boolean | undefined | null>
  skipAuth?: boolean
}

// Re-authentication hook registered by the auth store. A 401 from an expired or
// alien token triggers one silent re-login and one retry of the same request.
let reauthHandler: (() => Promise<boolean>) | null = null
let reauthInFlight: Promise<boolean> | null = null

export function setReauthHandler(handler: (() => Promise<boolean>) | null) {
  reauthHandler = handler
}

async function reauthOnce(): Promise<boolean> {
  if (!reauthHandler) return false
  if (!reauthInFlight) {
    reauthInFlight = reauthHandler().finally(() => {
      reauthInFlight = null
    })
  }
  return reauthInFlight
}

export async function request<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  return send<T>(path, opts, true)
}

async function send<T>(path: string, opts: RequestOptions, allowRetry: boolean): Promise<T> {
  const { method = 'GET', body, params, skipAuth } = opts

  let url = path
  if (params) {
    const search = new URLSearchParams()
    for (const [k, v] of Object.entries(params)) {
      if (v !== undefined && v !== null) search.set(k, String(v))
    }
    const qs = search.toString()
    if (qs) url += `${url.includes('?') ? '&' : '?'}${qs}`
  }

  const headers: Record<string, string> = {}
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  const token = getToken()
  if (token && !skipAuth) headers['Authorization'] = `Bearer ${token}`

  const res = await fetch(url, {
    method,
    headers,
    credentials: 'include',
    body: body !== undefined ? JSON.stringify(body) : undefined,
  })

  if (res.status === 401 && !skipAuth) {
    setToken(null)
    window.dispatchEvent(new CustomEvent('auth:unauthorized'))
    // Expired/stale token: re-login once and replay the request with the new
    // token. If re-auth fails the session is really gone.
    if (allowRetry && (await reauthOnce())) {
      return send<T>(path, opts, false)
    }
    throw new ApiError(401, 'Sesión expirada')
  }
  if (!res.ok) {
    const text = await res.text().catch(() => '')
    throw new ApiError(res.status, text || `HTTP ${res.status}`)
  }
  if (res.status === 204) return undefined as T
  return res.json() as Promise<T>
}

export const api = {
  get: <T>(path: string, params?: RequestOptions['params']) => request<T>(path, { params }),
  post: <T>(path: string, body?: unknown, skipAuth?: boolean) => request<T>(path, { method: 'POST', body, skipAuth }),
  put: <T>(path: string, body?: unknown) => request<T>(path, { method: 'PUT', body }),
  patch: <T>(path: string, body?: unknown) => request<T>(path, { method: 'PATCH', body }),
  delete: <T>(path: string) => request<T>(path, { method: 'DELETE' }),
}
