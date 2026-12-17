<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { api } from '@/lib/api'

interface ActivityEntry {
  text?: string
  job_id?: string
  status?: string
  ts?: number
}

interface ActivityFeed {
  source?: string
  path?: string
  entries?: ActivityEntry[]
}

interface ActivityData {
  feeds?: ActivityFeed[]
  generated_at?: string
}

const data = ref<ActivityData | null>(null)
const loading = ref(false)
const error = ref<string | null>(null)

const SOURCE_LABELS: Record<string, string> = {
  scheduler: 'Scheduler',
  payout_radar: 'Payout Radar',
}

function sourceLabel(src?: string) {
  if (!src) return '—'
  if (src.startsWith('build_log:')) {
    const [, lane, job] = src.split(':')
    return `Build log · ${lane ?? ''}/${job ?? ''}`
  }
  return SOURCE_LABELS[src] ?? src
}

function statusTone(status?: string) {
  if (status === 'success') return 'text-success'
  if (status === 'failed') return 'text-destructive'
  if (status === 'running') return 'text-primary'
  return 'text-muted-foreground'
}

async function load() {
  loading.value = true
  error.value = null
  try {
    data.value = await api.get<ActivityData>('/api/workspace/agents/activity', { lines: 30 })
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'Error cargando actividad'
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  void load()
  const t = setInterval(load, 15000)
  return () => clearInterval(t)
})
</script>

<template>
  <div class="space-y-4">
    <div class="flex items-center justify-between">
      <div>
        <h2 class="text-lg font-semibold">Terminal</h2>
        <p class="text-xs text-muted-foreground">
          Monitor de ejecución de solo lectura — scheduler, radar de pagos y build logs.
          No ejecuta comandos.
        </p>
      </div>
      <button class="rounded bg-surface-hover px-3 py-1 text-sm" :disabled="loading" @click="load">
        {{ loading ? 'Cargando…' : 'Actualizar' }}
      </button>
    </div>

    <p v-if="error" class="rounded bg-destructive/10 p-3 text-sm text-destructive">{{ error }}</p>

    <div v-if="data?.feeds?.length" class="grid gap-4 lg:grid-cols-2">
      <div
        v-for="feed in data.feeds"
        :key="feed.source"
        class="overflow-hidden rounded border border-border bg-surface"
      >
        <div class="border-b border-border px-3 py-2">
          <span class="text-sm font-semibold">{{ sourceLabel(feed.source) }}</span>
          <span class="ml-2 truncate text-xs text-muted-foreground" :title="feed.path">{{ feed.path }}</span>
        </div>
        <div class="max-h-96 overflow-y-auto p-2 font-mono text-xs">
          <div
            v-for="(e, i) in feed.entries"
            :key="i"
            class="flex gap-2 border-b border-border/30 py-1 last:border-0"
          >
            <span class="min-w-0 flex-1 break-words" :class="statusTone(e.status)">
              {{ e.text }}
            </span>
          </div>
          <p v-if="!feed.entries?.length" class="py-4 text-center text-muted-foreground">Sin líneas recientes.</p>
        </div>
      </div>
    </div>
    <p v-else-if="!loading" class="text-sm text-muted-foreground">
      No hay fuentes de log disponibles todavía.
    </p>
    <p v-else class="text-sm text-muted-foreground">Cargando…</p>
  </div>
</template>
