// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { api, getToken, request, setToken, setUnauthorizedHandler, TOKEN_KEY } from '@/lib/api'

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

describe('api client', () => {
  beforeEach(() => {
    localStorage.clear()
    setUnauthorizedHandler(null)
  })
  afterEach(() => vi.unstubAllGlobals())

  it('sends Bearer token on /api paths and unwraps envelope', async () => {
    setToken('tok123')
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(200, { version: '1.0', data: { ok: true } }))
    vi.stubGlobal('fetch', fetchMock)

    const out = await api.get<{ ok: boolean }>('/api/system/status')
    expect(out).toEqual({ ok: true })

    const [, init] = fetchMock.mock.calls[0] as [string, RequestInit]
    expect((init.headers as Record<string, string>).Authorization).toBe('Bearer tok123')
  })

  it('does NOT send Bearer on root-mounted paths', async () => {
    setToken('tok123')
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(200, { items: [] }))
    vi.stubGlobal('fetch', fetchMock)

    await api.get('/mobile/pending-approvals')
    const [, init] = fetchMock.mock.calls[0] as [string, RequestInit]
    expect((init.headers as Record<string, string>).Authorization).toBeUndefined()
  })

  it('clears token and fires handler on 401', async () => {
    setToken('stale')
    const handler = vi.fn()
    setUnauthorizedHandler(handler)
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse(401, { detail: 'expired' })))

    await expect(api.get('/api/overview')).rejects.toMatchObject({ status: 401 })
    expect(getToken()).toBeNull()
    expect(localStorage.getItem(TOKEN_KEY)).toBeNull()
    expect(handler).toHaveBeenCalledOnce()
  })

  it('maps network failure to disconnected ApiError', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('fetch failed')))
    await expect(request('/api/health')).rejects.toMatchObject({ kind: 'network', status: 0 })
  })
})
