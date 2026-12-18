import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { api, getToken, setReauthHandler, setToken } from '@/lib/api'

const DEVICE_KEY = 'ownex-workspace-device-id'

function ensureDeviceId(): string {
  try {
    const existing = localStorage.getItem(DEVICE_KEY)
    if (existing) return existing
  } catch {
    /* ignore */
  }
  const id =
    typeof crypto !== 'undefined' && crypto.randomUUID
      ? crypto.randomUUID()
      : `${Date.now()}-${Math.random().toString(36).slice(2, 12)}`
  try {
    localStorage.setItem(DEVICE_KEY, id)
  } catch {
    /* ignore */
  }
  return id
}

interface LoginResponse {
  session?: { token?: string; expires_at?: string }
  data?: { token?: string; expires_at?: string }
  token?: string
}

export const useAuthStore = defineStore('auth', () => {
  const token = ref<string | null>(getToken())
  const ready = ref(false)
  const error = ref<string | null>(null)

  const isAuthenticated = computed(() => token.value !== null)

  let loginInFlight: Promise<boolean> | null = null

  async function doLogin(): Promise<boolean> {
    // NOTE: /api/auth/session returns HTTP 200 with data:null when there is
    // no session, so it cannot be used as an auth probe — always establish a
    // device session directly (local single-user workspace).
    try {
      const res = await api.post<LoginResponse>(
        '/api/auth/login',
        { device_id: ensureDeviceId(), device_info: 'ownex-workspace' },
        true,
      )
      const sessionToken = res?.session?.token ?? res?.data?.token ?? res?.token ?? null
      if (sessionToken) {
        token.value = sessionToken
        setToken(sessionToken)
        ready.value = true
        return true
      }
    } catch (e) {
      error.value = e instanceof Error ? e.message : 'Login failed'
    }
    ready.value = true
    return false
  }

  // Single-flight: concurrent callers (router guard, App onMounted, 401 retry)
  // share one login request instead of firing several.
  async function autoLogin(): Promise<boolean> {
    if (loginInFlight) return await loginInFlight
    loginInFlight = doLogin().finally(() => {
      loginInFlight = null
    })
    return await loginInFlight
  }

  function logout() {
    token.value = null
    setToken(null)
    void api.post('/api/auth/logout', undefined, true).catch(() => undefined)
  }

  // Any 401 from a stale token triggers a silent device re-login (once).
  setReauthHandler(async () => await autoLogin())

  return { token, ready, error, isAuthenticated, autoLogin, logout }
})
