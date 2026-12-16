import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { get, post } from '@/lib/api'
import type { NotificationsResponse, WorkspaceNotification } from '@/lib/types'

export const useNotificationsStore = defineStore('notifications', () => {
  const items = ref<WorkspaceNotification[]>([])
  const unread = ref(0)
  const loaded = ref(false)

  const sorted = computed(() =>
    [...items.value].sort((a, b) => Number(b.pinned ?? false) - Number(a.pinned ?? false)),
  )

  async function poll() {
    try {
      const res = await get<NotificationsResponse>('/api/workspace/notifications')
      const list = res.notifications ?? (res as unknown as WorkspaceNotification[])
      if (Array.isArray(list)) items.value = list
      unread.value = res.unread ?? items.value.filter((n) => !n.read).length
      loaded.value = true
    } catch {
      // facade pending — keep last state
    }
  }

  async function markRead(id: string | number) {
    try {
      await post(`/api/workspace/notifications/${id}/read`, {})
      const n = items.value.find((i) => i.id === id)
      if (n) n.read = true
      unread.value = Math.max(0, unread.value - 1)
    } catch {
      /* pending */
    }
  }

  return { items, sorted, unread, loaded, poll, markRead }
})
