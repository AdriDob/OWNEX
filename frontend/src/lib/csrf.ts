// CSRF double-submit support.
//
// The backend sets a JS-readable `csrf-token` cookie on GET requests and
// requires mutating requests (POST/PUT/PATCH/DELETE) to echo it back in the
// `X-CSRF-Token` header. Installing a fetch interceptor once at bootstrap
// covers every call site — api.ts helpers and ad-hoc fetch() usage alike.

import { getApiBase } from '@/lib/backend'

const SAFE_METHODS = new Set(['GET', 'HEAD', 'OPTIONS', 'TRACE'])
const COOKIE_NAME = 'csrf-token'
const HEADER_NAME = 'X-CSRF-Token'
const MUTATING_METHODS = new Set(['POST', 'PUT', 'PATCH', 'DELETE'])

export function getCsrfToken(): string | null {
  const match = document.cookie.match(new RegExp(`(?:^|; )${COOKIE_NAME}=([^;]*)`))
  return match ? decodeURIComponent(match[1]) : null
}

function isBackendUrl(url: string): boolean {
  if (url.startsWith('/')) return true
  try {
    const parsed = new URL(url, window.location.origin)
    return parsed.origin === window.location.origin || url.startsWith(getApiBase())
  } catch {
    return false
  }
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
    const url = requestUrl(input)
    const isMutation = MUTATING_METHODS.has(method)
    const target = isBackendUrl(url)

    if (!isMutation || !target) {
      return original(input, init)
    }

    const token = getCsrfToken()
    const effectiveInit = token ? withCsrfHeader(input, init, token) : init
    const response = original(input, effectiveInit)

    // Cookie may have expired (1h max-age): on a CSRF 403, mint a fresh one
    // via a safe GET and retry once. Only for string/URL inputs — a Request
    // body cannot be replayed.
    if (!token || (input instanceof Request && input.body !== null)) {
      return response
    }

    return response.then((res) => {
      if (res.status !== 403) return res
      return original(`${getApiBase()}/api/health`, { credentials: 'include' })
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
