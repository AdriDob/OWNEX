import { defineStore } from 'pinia'
import { computed, ref, watch } from 'vue'

import { api, getToken, setToken, setReauthHandler } from '@/lib/api'

const DEVICE_KEY = 'ownex-workspace-device-id'
const HEALTH_KEY = 'ownex-workspace-last-health'
const HEALTH_RETRY_MS = 5000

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

interface MeResponse {
  data?: { authenticated?: boolean; device_id?: string; user_id?: string } | null
  error?: string | null
}

interface LastHealth {
  api?: string
  timestamp?: string
}

export const useAuthStore = defineStore('auth', () => {
  const token = ref<string | null>(getToken())
  const ready = ref(false)
  const error = ref<string | null>(null)
  const isAuthenticated = computed(() => token.value !== null)
  const lastHealth = ref<LastHealth | null>(null)
  const healthStatus = ref<'connecting' | 'online' | 'degraded' | 'disconnected'>('connecting')
  const healthError = ref<string | null>(null)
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

  // Validate a stored token; on failure clear it so a fresh login happens.
  async function validateToken(): Promise<boolean> {
    try {
      const res = await api.get<MeResponse>('/api/auth/me')
      if (!res?.data?.authenticated) throw new Error(res?.error ?? 'Invalid token')
      ready.value = true
      return true
    } catch {
      token.value = null
      setToken(null)
      return false
    }
  }

  // Single-flight: concurrent callers (router guard, App onMounted, 401 retry)
  // share one login request instead of firing several.
  async function autoLogin(): Promise<boolean> {
    if (loginInFlight) return await loginInFlight
    loginInFlight = (async () => {
      if (token.value && (await validateToken())) return true
      return await doLogin()
    })().finally(() => {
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

  // Progressive-retry health monitor.
  let healthTimer: ReturnType<typeof setTimeout> | null = null
  async function checkHealth() {
    try {
      const res = await api.get<{ status?: string }>('/api/health')
      if (res?.status === 'ok') {
        healthStatus.value = 'online'
        healthError.value = null
        lastHealth.value = { api: 'ok', timestamp: new Date().toISOString() }
        try {
          localStorage.setItem(HEALTH_KEY, JSON.stringify(lastHealth.value))
        } catch {
          /* storage unavailable */
        }
      } else {
        healthStatus.value = 'degraded'
        healthError.value = 'API response incomplete'
      }
    } catch {
      healthStatus.value = 'disconnected'
      healthError.value = 'Backend unreachable'
    }
  }

  function startHealthMonitor() {
    if (healthTimer) return
    void checkHealth()
    healthTimer = setInterval(() => void checkHealth(), HEALTH_RETRY_MS)
  }
  function stopHealthMonitor() {
    if (healthTimer) {
      clearInterval(healthTimer)
      healthTimer = null
    }
  }

  // Apply stored health on store create, before first interval.
  try {
    const stored = localStorage.getItem(HEALTH_KEY)
    if (stored) {
      const parsed = JSON.parse(stored) as LastHealth
      lastHealth.value = { api: parsed.api, timestamp: parsed.timestamp }
      if (parsed.api === 'ok') healthStatus.value = 'online'
    }
  } catch {
    /* storage unavailable — start fresh */
  }

  return { token, ready, error, isAuthenticated, lastHealth, healthStatus, healthError, autoLogin, logout, startHealthMonitor, stopHealthMonitor }
})
