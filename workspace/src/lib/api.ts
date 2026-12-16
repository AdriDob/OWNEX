export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message)
    this.name = 'ApiError'
  }
}

function getCookie(name: string): string | null {
  const match = document.cookie.match(new RegExp(`(?:^|; )${name}=([^;]*)`))
  return match ? decodeURIComponent(match[1]) : null
}

const MUTATING = new Set(['POST', 'PUT', 'PATCH', 'DELETE'])

// Local single-user session: the backend's /api/auth/login issues a device
// session without a password (localhost-only app). Token lives in memory only.
let sessionToken: string | null = null
let sessionPromise: Promise<void> | null = null

export async function ensureSession(): Promise<void> {
  if (sessionToken) return
  sessionPromise ??= (async () => {
    const res = await fetch('/api/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
      credentials: 'include',
      body: JSON.stringify({ device_id: 'ownex-workspace', device_info: { app: 'workspace' } }),
    })
    if (!res.ok) throw new ApiError(res.status, 'No se pudo crear sesión local')
    const json = (await res.json()) as { data?: { token?: string } }
    sessionToken = json.data?.token ?? null
    if (!sessionToken) throw new ApiError(res.status, 'Respuesta de login sin token')
  })().finally(() => {
    sessionPromise = null
  })
  return sessionPromise
}

async function tryRefreshSession(): Promise<boolean> {
  sessionToken = null
  try {
    await ensureSession()
    return true
  } catch {
    return false
  }
}

export async function api<T = unknown>(
  path: string,
  options: { method?: string; body?: unknown; skipAuthRedirect?: boolean; _retried?: boolean } = {},
): Promise<T> {
  const method = options.method ?? (options.body !== undefined ? 'POST' : 'GET')
  const headers: Record<string, string> = { Accept: 'application/json' }
  if (options.body !== undefined) headers['Content-Type'] = 'application/json'
  if (MUTATING.has(method)) {
    const csrf = getCookie('csrf-token')
    if (csrf) headers['X-CSRF-Token'] = csrf
  }
  if (!path.startsWith('/api/auth/')) {
    try {
      await ensureSession()
    } catch {
      /* backend down — let the request fail naturally */
    }
    if (sessionToken) headers['Authorization'] = `Bearer ${sessionToken}`
  }

  const res = await fetch(path, {
    method,
    headers,
    credentials: 'include',
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
  })

  if (res.status === 401 && !options._retried && !options.skipAuthRedirect && !path.startsWith('/api/auth/')) {
    if (await tryRefreshSession()) {
      return api<T>(path, { ...options, _retried: true })
    }
    window.dispatchEvent(new CustomEvent('ownex:unauthorized'))
    throw new ApiError(401, 'Sesión expirada')
  }
  if (!res.ok) {
    const text = await res.text().catch(() => '')
    throw new ApiError(res.status, text || `HTTP ${res.status}`)
  }
  if (res.status === 204) return undefined as T
  const json = (await res.json()) as Record<string, unknown>
  // unwrap common envelopes
  if (json && typeof json === 'object' && 'data' in json && ('status' in json || 'error' in json)) {
    if (json.error) throw new ApiError(res.status, String(json.error))
    return json.data as T
  }
  return json as T
}

export const get = <T>(path: string) => api<T>(path)
export const post = <T>(path: string, body?: unknown) => api<T>(path, { method: 'POST', body })
