// CSRF double-submit support — same contract as frontend/src/lib/csrf.ts,
// simplified for same-origin dev/prod serving (no Tauri sidecar discovery).

const SAFE_METHODS = new Set(['GET', 'HEAD', 'OPTIONS', 'TRACE'])
const MUTATING_METHODS = new Set(['POST', 'PUT', 'PATCH', 'DELETE'])
const COOKIE_NAME = 'csrf-token'
const HEADER_NAME = 'X-CSRF-Token'

export function getCsrfToken(): string | null {
  const match = document.cookie.match(new RegExp(`(?:^|; )${COOKIE_NAME}=([^;]*)`))
  return match ? decodeURIComponent(match[1]) : null
}

function requestUrl(input: RequestInfo | URL): string {
  if (typeof input === 'string') return input
  if (input instanceof URL) return input.href
  return input.url
}

function requestMethod(input: RequestInfo | URL, init?: RequestInit): string {
  if (init?.method) return init.method.toUpperCase()
  if (input instanceof Request) return input.method.toUpperCase()
  return 'GET'
}

function isBackendUrl(url: string): boolean {
  if (url.startsWith('/')) return true
  try {
    return new URL(url, window.location.origin).origin === window.location.origin
  } catch {
    return false
  }
}

function withCsrfHeader(input: RequestInfo | URL, init: RequestInit | undefined, token: string): RequestInit {
  const headers = new Headers(init?.headers ?? (input instanceof Request ? input.headers : undefined))
  if (!headers.has(HEADER_NAME)) headers.set(HEADER_NAME, token)
  return { ...init, headers }
}

let installed = false

export function installCsrfFetchInterceptor(): void {
  if (installed || typeof window === 'undefined' || typeof window.fetch !== 'function') return
  installed = true

  const original = window.fetch.bind(window)

  window.fetch = (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const method = requestMethod(input, init)
    if (!MUTATING_METHODS.has(method) || !isBackendUrl(requestUrl(input))) {
      return original(input, init)
    }

    const token = getCsrfToken()
    const effectiveInit = token ? withCsrfHeader(input, init, token) : init
    const response = original(input, effectiveInit)

    if (!token || (input instanceof Request && input.body !== null)) {
      return response
    }

    // Cookie may have expired (1h max-age): mint a fresh one via safe GET,
    // then retry once.
    return response.then((res) => {
      if (res.status !== 403) return res
      return original('/api/health', { credentials: 'include' })
        .then(() => {
          const fresh = getCsrfToken()
          if (!fresh) return res
          return original(input, withCsrfHeader(input, init, fresh))
        })
        .catch(() => res)
    })
  }
}

installCsrfFetchInterceptor()
