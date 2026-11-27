import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { api, DEVICE_KEY, getDeviceId, getToken, login as apiLogin, logout as apiLogout, setUnauthorizedHandler, setToken } from '@/lib/api'

export interface SessionInfo {
  token: string
  user_id?: string
  device_id: string
  existing?: boolean
}

export const useAuthStore = defineStore('auth', () => {
  const token = ref<string | null>(getToken())
  const session = ref<SessionInfo | null>(null)
  const loading = ref(false)
  const error = ref<string | null>(null)

  const isAuthenticated = computed(() => Boolean(token.value))

  async function login(deviceIdOverride?: string): Promise<void> {
    loading.value = true
    error.value = null
    try {
      if (deviceIdOverride && deviceIdOverride.trim()) {
        try {
          localStorage.setItem(DEVICE_KEY, deviceIdOverride.trim())
        } catch {
          /* storage unavailable */
        }
      }
      const deviceId = getDeviceId()
      const result = await apiLogin(deviceId)
      token.value = result.token
      session.value = { ...result, device_id: result.device_id || deviceId }
    } catch (e) {
      error.value = e instanceof Error ? e.message : 'Error de autenticación'
      throw e
    } finally {
      loading.value = false
    }
  }

  async function logout(): Promise<void> {
    await apiLogout()
    token.value = null
    session.value = null
  }

  /** Called by the API client on any 401 — clears local session state. */
  function handleUnauthorized() {
    token.value = null
    session.value = null
  }

  setUnauthorizedHandler(handleUnauthorized)

  return { token, session, loading, error, isAuthenticated, login, logout, handleUnauthorized }
})
