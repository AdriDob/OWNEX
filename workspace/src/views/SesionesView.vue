<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { api } from '@/lib/api'

interface Session {
  kind?: string
  name?: string
  status?: string
  objective?: string
  running_jobs?: number
  total_jobs?: number
  last_activity?: string | null
  latest_status?: string
  reward?: number | null
  version?: string | null
}

interface SessionsData {
  sessions?: Session[]
  errors?: string[]
}

const data = ref<SessionsData | null>(null)
const loading = ref(false)
const error = ref<string | null>(null)

const statusMeta: Record<string, { label: string; cls: string }> = {
  running: { label: 'Trabajando', cls: 'bg-success/20 text-success' },
  active: { label: 'Activo', cls: 'bg-success/20 text-success' },
  available: { label: 'Disponible', cls: 'bg-primary/20 text-primary' },
  ready: { label: 'Listo', cls: 'bg-primary/20 text-primary' },
  idle: { label: 'Inactivo', cls: 'bg-surface-hover text-muted-foreground' },
  unavailable: { label: 'No disponible', cls: 'bg-destructive/20 text-destructive' },
}

function meta(status?: string) {
  return statusMeta[status ?? ''] ?? { label: status ?? '—', cls: 'bg-surface-hover text-muted-foreground' }
}

function fmtTime(ts?: string | null) {
  if (!ts) return '—'
  const d = new Date(ts)
  return Number.isNaN(d.getTime()) ? ts : d.toLocaleString()
}

async function load() {
  loading.value = true
  error.value = null
  try {
    data.value = await api.get<SessionsData>('/api/workspace/agents/sessions')
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'Error cargando sesiones'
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
        <h2 class="text-lg font-semibold">Sesiones</h2>
        <p class="text-xs text-muted-foreground">
          Agentes y autopilots con actividad verificable — un lane sin proceso vivo figura como inactivo.
        </p>
      </div>
      <button class="rounded bg-surface-hover px-3 py-1 text-sm" :disabled="loading" @click="load">
        {{ loading ? 'Cargando…' : 'Actualizar' }}
      </button>
    </div>

    <p v-if="error" class="rounded bg-destructive/10 p-3 text-sm text-destructive">{{ error }}</p>
    <div v-if="data?.errors?.length" class="rounded bg-warning/10 p-3 text-sm text-warning">
      <div class="font-medium">Fuentes con error:</div>
      <ul class="mt-1 list-inside list-disc text-xs">
        <li v-for="(e, i) in data.errors" :key="i">{{ e }}</li>
      </ul>
    </div>

    <div v-if="data?.sessions?.length" class="grid gap-3 sm:grid-cols-2">
      <div
        v-for="s in data.sessions"
        :key="s.name"
        class="rounded border border-border bg-surface p-4"
      >
        <div class="flex items-center justify-between gap-2">
          <span class="text-sm font-semibold">{{ s.name }}</span>
          <span class="rounded px-1.5 py-0.5 text-xs" :class="meta(s.status).cls">
            {{ meta(s.status).label }}
          </span>
        </div>
        <div class="mt-1 text-xs text-muted-foreground">{{ s.objective ?? '—' }}</div>
        <div class="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
          <span v-if="s.running_jobs != null">{{ s.running_jobs }} corriendo / {{ s.total_jobs ?? 0 }} jobs</span>
          <span v-if="s.reward != null">reward: ${{ s.reward }}</span>
          <span v-if="s.latest_status">último: {{ s.latest_status }}</span>
          <span v-if="s.version">v{{ s.version }}</span>
        </div>
        <div class="mt-1 text-xs text-muted-foreground">Última actividad: {{ fmtTime(s.last_activity) }}</div>
      </div>
    </div>
    <p v-else-if="!loading" class="text-sm text-muted-foreground">Sin sesiones de agentes detectadas.</p>
  </div>
</template>
