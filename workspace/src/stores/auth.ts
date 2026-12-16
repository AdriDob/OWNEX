import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { api, getToken, setToken } from '@/lib/api'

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

  async function autoLogin(): Promise<boolean> {
    // Session cookie may already authenticate us — probe first.
    try {
      await api.get('/api/auth/session', undefined)
      ready.value = true
      return true
    } catch {
      /* fall through to device login */
    }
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

  function logout() {
    token.value = null
    setToken(null)
    void api.post('/api/auth/logout', undefined, true).catch(() => undefined)
  }

  return { token, ready, error, isAuthenticated, autoLogin, logout }
})
