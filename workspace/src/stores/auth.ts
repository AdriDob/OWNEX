import { defineStore } from 'pinia'
import { ref } from 'vue'
import { get, post, ensureSession } from '@/lib/api'
import type { HealthResponse, LoginResponse } from '@/lib/types'

export const useAuthStore = defineStore('auth', () => {
  const user = ref<LoginResponse['user'] | null>(null)
  const ready = ref(false)

  async function login(identifier: string, password: string) {
    const res = await post<LoginResponse>('/api/auth/users/login', {
      email: identifier.includes('@') ? identifier : undefined,
      username: identifier.includes('@') ? undefined : identifier,
      password,
    })
    user.value = res.user ?? null
    return res
  }

  async function logout() {
    try {
      await post('/api/auth/users/logout', {})
    } catch {
      /* ignore */
    }
    user.value = null
  }

  async function checkSession() {
    try {
      await ensureSession()
      const res = await get<unknown>('/api/auth/me')
      const env = res as { data?: Record<string, unknown> }
      const me = (env.data ?? res) as Record<string, unknown>
      user.value = me.authenticated ? { username: 'ownex-workspace' } : null
    } catch {
      user.value = null
    } finally {
      ready.value = true
    }
  }

  return { user, ready, login, logout, checkSession }
})

export const useHealthStore = defineStore('health', () => {
  const status = ref<'ok' | 'degraded' | 'down' | 'unknown'>('unknown')
  const version = ref('')

  async function poll() {
    try {
      const res = await get<HealthResponse>('/api/health')
      status.value = res.status === 'ok' || res.status === 'healthy' ? 'ok' : 'degraded'
      version.value = res.version ?? ''
    } catch {
      status.value = 'down'
    }
  }

  return { status, version, poll }
})
