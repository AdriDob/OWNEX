<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { api } from '@/lib/api'

interface QueueItem {
  id?: string
  state?: string
  source?: string
  last_transition?: string
  history_len?: number
}

interface QueueData {
  total?: number
  counts?: Record<string, number>
  items?: QueueItem[]
}

const data = ref<QueueData | null>(null)
const loading = ref(false)
const error = ref<string | null>(null)
const stateFilter = ref<string | null>(null)

const STATE_ORDER = ['waiting_human', 'executing', 'ready', 'qualified', 'discovered', 'submitted', 'paid', 'blocked', 'dead_letter']

const stateMeta: Record<string, string> = {
  waiting_human: 'bg-warning/20 text-warning',
  executing: 'bg-primary/20 text-primary',
  ready: 'bg-success/20 text-success',
  qualified: 'bg-primary/20 text-primary',
  discovered: 'bg-surface-hover text-muted-foreground',
  submitted: 'bg-primary/15 text-primary',
  paid: 'bg-success/25 text-success',
  blocked: 'bg-destructive/20 text-destructive',
  dead_letter: 'bg-destructive/15 text-destructive',
}

const counts = computed(() => {
  const c = data.value?.counts ?? {}
  return STATE_ORDER.filter((s) => c[s]).map((s) => ({ state: s, count: c[s] }))
})

const visibleItems = computed(() => {
  const items = data.value?.items ?? []
  if (!stateFilter.value) return items
  return items.filter((i) => i.state === stateFilter.value)
})

async function load() {
  loading.value = true
  error.value = null
  try {
    data.value = await api.get<QueueData>('/api/workspace/agents/queue', { limit: 100 })
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'Error cargando cola'
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  void load()
  const t = setInterval(load, 30000)
  return () => clearInterval(t)
})
</script>

<template>
  <div class="space-y-4">
    <div class="flex items-center justify-between">
      <div>
        <h2 class="text-lg font-semibold">Cola de ejecución</h2>
        <p class="text-xs text-muted-foreground">
          Estado real de la execution queue — {{ data?.total ?? '—' }} items.
          Las aprobaciones humanas se gestionan fuera de esta vista.
        </p>
      </div>
      <button class="rounded bg-surface-hover px-3 py-1 text-sm" :disabled="loading" @click="load">
        {{ loading ? 'Cargando…' : 'Actualizar' }}
      </button>
    </div>

    <p v-if="error" class="rounded bg-destructive/10 p-3 text-sm text-destructive">{{ error }}</p>

    <div v-if="counts.length" class="flex flex-wrap gap-2">
      <button
        v-for="c in counts"
        :key="c.state"
        class="rounded-full border px-3 py-1 text-xs transition-colors"
        :class="[
          stateMeta[c.state] ?? 'bg-surface-hover text-muted-foreground',
          stateFilter === c.state ? 'ring-1 ring-primary' : 'border-border opacity-80 hover:opacity-100',
        ]"
        @click="stateFilter = stateFilter === c.state ? null : c.state"
      >
        {{ c.state }}: {{ c.count }}
      </button>
    </div>

    <div class="rounded border border-border bg-surface">
      <table class="w-full text-sm">
        <thead>
          <tr class="border-b border-border text-left text-xs text-muted-foreground">
            <th class="px-3 py-2">ID</th>
            <th class="px-3 py-2">Estado</th>
            <th class="px-3 py-2">Fuente</th>
            <th class="px-3 py-2">Última transición</th>
            <th class="px-3 py-2 text-right">Historial</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="item in visibleItems" :key="item.id" class="border-b border-border/50 last:border-0">
            <td class="max-w-[16rem] truncate px-3 py-1.5 font-mono text-xs">{{ item.id }}</td>
            <td class="px-3 py-1.5">
              <span class="rounded px-1.5 py-0.5 text-xs" :class="stateMeta[item.state ?? ''] ?? 'bg-surface-hover text-muted-foreground'">
                {{ item.state }}
              </span>
            </td>
            <td class="px-3 py-1.5 text-xs text-muted-foreground">{{ item.source ?? '—' }}</td>
            <td class="px-3 py-1.5 text-xs text-muted-foreground">{{ item.last_transition ?? '—' }}</td>
            <td class="px-3 py-1.5 text-right text-xs text-muted-foreground">{{ item.history_len ?? 0 }}</td>
          </tr>
          <tr v-if="!visibleItems.length">
            <td colspan="5" class="px-3 py-6 text-center text-sm text-muted-foreground">
              {{ stateFilter ? 'Sin items en este estado.' : 'Cola vacía.' }}
            </td>
          </tr>
        </tbody>
      </table>
      <p v-if="(data?.items?.length ?? 0) >= 100" class="border-t border-border px-3 py-2 text-xs text-muted-foreground">
        Mostrando los primeros 100 items — la cola completa tiene {{ data?.total }}.
      </p>
    </div>
  </div>
</template>
