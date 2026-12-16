<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'

import { api } from '@/lib/api'

interface InboxItem {
  id: string | number
  title?: string
  body?: string
  category?: string
  severity?: string
  created_at?: string
  read?: boolean
  pinned?: boolean
  archived?: boolean
  link?: string | null
}

const items = ref<InboxItem[]>([])
const loading = ref(false)
const error = ref<string | null>(null)
const live = ref(false)
const filter = ref<{ category?: string; unread?: boolean; archived?: string }>({})
const maxSeenId = ref(0)
let eventSource: EventSource | null = null

const categories = ['earn', 'pagos', 'invest', 'wallets', 'riesgo', 'conectores', 'sistema', 'devin', 'seguridad', 'human_gate']

async function load(silent = false) {
  if (!silent) loading.value = true
  error.value = null
  try {
    const res = await api.get<{ notifications?: InboxItem[] }>(
      '/api/workspace/notifications',
      { ...filter.value, limit: 100 },
    )
    items.value = res.notifications ?? []
    for (const n of items.value) {
      const id = Number(n.id)
      if (!Number.isNaN(id)) maxSeenId.value = Math.max(maxSeenId.value, id)
    }
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'Error cargando notificaciones'
  } finally {
    loading.value = false
  }
}

async function markRead(item: InboxItem) {
  if (item.read) return
  await api.post(`/api/workspace/notifications/${item.id}/read`).catch(() => undefined)
  item.read = true
}

async function archive(item: InboxItem) {
  await api.post(`/api/workspace/notifications/${item.id}/archive`).catch(() => undefined)
  item.archived = !item.archived
}

async function pin(item: InboxItem) {
  await api.post(`/api/workspace/notifications/${item.id}/pin`).catch(() => undefined)
  item.pinned = !item.pinned
}

async function markAllRead() {
  await api.post('/api/workspace/notifications/read-all').catch(() => undefined)
  for (const i of items.value) i.read = true
}

function matchesFilters(n: InboxItem): boolean {
  if (filter.value.category && n.category !== filter.value.category) return false
  if (filter.value.unread && n.read) return false
  if (filter.value.archived === 'false' && n.archived) return false
  if (filter.value.archived === 'true' && !n.archived) return false
  return true
}

function applyLiveItem(n: InboxItem) {
  if (items.value.some((i) => String(i.id) === String(n.id))) return
  if (!matchesFilters(n)) return
  items.value.unshift(n)
}

function connectStream() {
  eventSource?.close()
  const es = new EventSource(`/api/workspace/notifications/stream?since_id=${maxSeenId.value}`)
  eventSource = es
  es.onopen = () => {
    live.value = true
  }
  es.onmessage = (ev) => {
    try {
      const n = JSON.parse(ev.data) as InboxItem
      const id = Number(n.id)
      if (!Number.isNaN(id)) maxSeenId.value = Math.max(maxSeenId.value, id)
      applyLiveItem(n)
    } catch {
      /* keepalive or malformed frame */
    }
  }
  es.onerror = () => {
    live.value = false
    // EventSource auto-reconnects; recreate on next load() if filters change.
  }
}

let pollTimer: ReturnType<typeof setInterval> | null = null
onMounted(() => {
  void load().then(connectStream)
  pollTimer = setInterval(() => void load(true), 30000)
})
onBeforeUnmount(() => {
  if (pollTimer) clearInterval(pollTimer)
  eventSource?.close()
})
</script>

<template>
  <div class="space-y-4">
    <div class="flex flex-wrap items-center gap-2">
      <select
        v-model="filter.category"
        class="rounded border border-border bg-surface px-2 py-1 text-sm"
        @change="load()"
      >
        <option :value="undefined">Todas</option>
        <option v-for="c in categories" :key="c" :value="c">{{ c }}</option>
      </select>
      <label class="flex items-center gap-1 text-sm text-muted-foreground">
        <input v-model="filter.unread" type="checkbox" @change="load()" /> No leídas
      </label>
      <button class="ml-auto rounded bg-primary/20 px-3 py-1 text-sm" @click="markAllRead">
        Marcar todas leídas
      </button>
      <button class="rounded bg-surface-hover px-3 py-1 text-sm" @click="load()">Actualizar</button>
      <span
        class="rounded px-2 py-0.5 text-xs"
        :class="live ? 'bg-success/20 text-success' : 'bg-muted text-muted-foreground'"
        :title="live ? 'Stream SSE activo' : 'Stream caído — usando polling'"
      >
        {{ live ? '● en vivo' : '○ polling' }}
      </span>
    </div>

    <p v-if="loading" class="text-sm text-muted-foreground">Cargando…</p>
    <p v-else-if="error" class="rounded bg-destructive/10 p-3 text-sm text-destructive">{{ error }}</p>
    <p v-else-if="!items.length" class="text-sm text-muted-foreground">
      Bandeja vacía. Las notificaciones llegan vía EventBus y persisten en el backend.
    </p>

    <ul v-else class="space-y-2">
      <li
        v-for="n in items"
        :key="n.id"
        class="rounded border border-border bg-surface p-3"
        :class="{ 'opacity-60': n.archived }"
        @click="markRead(n)"
      >
        <div class="flex items-start justify-between gap-2">
          <div class="min-w-0">
            <div class="flex items-center gap-2">
              <span v-if="n.pinned" class="text-xs">📌</span>
              <span class="truncate text-sm font-medium" :class="{ 'font-normal text-muted-foreground': n.read }">
                {{ n.title ?? n.body ?? `Notificación ${n.id}` }}
              </span>
              <span v-if="n.category" class="rounded bg-surface-hover px-1.5 py-0.5 text-xs text-muted-foreground">
                {{ n.category }}
              </span>
            </div>
            <p v-if="n.body && n.title" class="mt-1 text-xs text-muted-foreground">{{ n.body }}</p>
            <p class="mt-1 text-xs text-muted-foreground">{{ n.created_at ?? '' }}</p>
          </div>
          <div class="flex shrink-0 gap-1">
            <button class="rounded px-2 py-0.5 text-xs hover:bg-surface-hover" @click.stop="pin(n)">
              {{ n.pinned ? 'Desfijar' : 'Fijar' }}
            </button>
            <button class="rounded px-2 py-0.5 text-xs hover:bg-surface-hover" @click.stop="archive(n)">
              {{ n.archived ? 'Desarchivar' : 'Archivar' }}
            </button>
          </div>
        </div>
      </li>
    </ul>
  </div>
</template>
