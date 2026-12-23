import { defineStore } from 'pinia'
import { ref } from 'vue'

import { getToken } from '@/lib/api'

export interface WorkspaceEvent {
  type?: string
  priority?: string
  timestamp?: number
  payload?: Record<string, unknown>
}

const MAX_EVENTS = 50
const RECONNECT_DELAY_MS = 5000

export const useEventsStore = defineStore('events', () => {
  const events = ref<WorkspaceEvent[]>([])
  const isLive = ref(false)
  const lastError = ref<string | null>(null)

  let source: EventSource | null = null
  let reconnectTimer: ReturnType<typeof setTimeout> | null = null
  let closed = false

  function connect() {
    if (source || closed) return
    const token = getToken()
    const qs = token ? `?token=${encodeURIComponent(token)}` : ''
    source = new EventSource(`/api/workspace/events${qs}`, { withCredentials: true })

    source.onopen = () => {
      isLive.value = true
      lastError.value = null
    }
    source.onmessage = (msg) => {
      try {
        const evt = JSON.parse(msg.data) as WorkspaceEvent
        events.value = [evt, ...events.value].slice(0, MAX_EVENTS)
      } catch {
        // malformed frame — ignore
      }
    }
    source.onerror = () => {
      isLive.value = false
      // EventSource auto-reconnects; only schedule a manual retry if the
      // browser gave up (readyState CLOSED).
      if (source && source.readyState === EventSource.CLOSED && !closed) {
        source = null
        reconnectTimer = setTimeout(connect, RECONNECT_DELAY_MS)
      }
    }
  }

  function disconnect() {
    closed = true
    if (reconnectTimer) clearTimeout(reconnectTimer)
    reconnectTimer = null
    source?.close()
    source = null
    isLive.value = false
  }

  return { events, isLive, lastError, connect, disconnect }
})
