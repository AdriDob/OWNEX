<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { api } from '@/lib/api'

interface Health {
  api?: string
  eventbus?: { status?: string; handler_count?: number }
  scheduler?: { status?: string; running?: boolean; current_stage?: string }
  workbank_count?: number
  [key: string]: unknown
}

interface DaemonStatus {
  daemon_running?: boolean
  daemon_pid?: number | null
  system_state?: Record<string, unknown>
  services?: Record<string, unknown> | unknown[]
}

interface WearStatus {
  system_online?: boolean
  scheduler_running?: boolean
  active_workflows?: number
  pending_approvals?: number
  findings_total?: number
  findings_confirmed?: number
  targets_active?: number
  health_score?: number
}

const health = ref<Health | null>(null)
const daemon = ref<DaemonStatus | null>(null)
const wear = ref<WearStatus | null>(null)
const loading = ref(true)
const error = ref<string | null>(null)

onMounted(async () => {
  try {
    const [h, d, w] = await Promise.allSettled([
      api.get<Health>('/api/workspace/health'),
      api.get<DaemonStatus>('/api/system/daemon/status'),
      api.get<WearStatus>('/wear-os/status'),
    ])
    if (h.status === 'fulfilled') health.value = h.value
    else error.value = 'No se pudo cargar health del workspace'
    if (d.status === 'fulfilled') daemon.value = d.value
    if (w.status === 'fulfilled') wear.value = w.value
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'Error cargando sistema'
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <div class="space-y-4">
    <h2 class="text-lg font-semibold">Sistema</h2>
    <p v-if="loading" class="text-sm text-muted-foreground">Cargando…</p>
    <p v-else-if="error" class="rounded bg-destructive/10 p-3 text-sm text-destructive">{{ error }}</p>
    <template v-else-if="health">
      <div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <div class="rounded border border-border bg-surface p-4">
          <div class="text-xs text-muted-foreground">API</div>
          <div class="text-lg font-bold" :class="health.api === 'ok' ? 'text-success' : 'text-destructive'">
            {{ health.api ?? '—' }}
          </div>
        </div>
        <div class="rounded border border-border bg-surface p-4">
          <div class="text-xs text-muted-foreground">EventBus</div>
          <div class="text-lg font-bold">{{ health.eventbus?.status ?? '—' }}</div>
          <div class="text-xs text-muted-foreground">{{ health.eventbus?.handler_count ?? 0 }} handlers</div>
        </div>
        <div class="rounded border border-border bg-surface p-4">
          <div class="text-xs text-muted-foreground">Scheduler</div>
          <div class="text-lg font-bold">{{ health.scheduler?.status ?? '—' }}</div>
          <div class="text-xs text-muted-foreground">
            {{ health.scheduler?.running ? 'corriendo' : 'detenido' }}
            <span v-if="health.scheduler?.current_stage">· {{ health.scheduler.current_stage }}</span>
          </div>
        </div>
        <div class="rounded border border-border bg-surface p-4">
          <div class="text-xs text-muted-foreground">WorkBank</div>
          <div class="text-lg font-bold">{{ health.workbank_count ?? 0 }}</div>
          <div class="text-xs text-muted-foreground">items</div>
        </div>
      </div>
      <div v-if="daemon" class="rounded border border-border bg-surface p-4">
        <h3 class="mb-2 text-sm font-semibold">Daemon</h3>
        <div class="flex items-center gap-3 text-sm">
          <span
            class="rounded px-2 py-0.5 text-xs font-semibold"
            :class="daemon.daemon_running ? 'bg-success/20 text-success' : 'bg-muted/20 text-muted-foreground'"
          >
            {{ daemon.daemon_running ? 'RUNNING' : 'STOPPED' }}
          </span>
          <span v-if="daemon.daemon_pid" class="text-xs text-muted-foreground">PID {{ daemon.daemon_pid }}</span>
        </div>
        <details v-if="daemon.services || daemon.system_state" class="mt-2">
          <summary class="cursor-pointer text-xs text-muted-foreground">Servicios / estado</summary>
          <pre class="mt-2 max-h-64 overflow-auto text-xs text-muted-foreground">{{
            JSON.stringify({ services: daemon.services, system_state: daemon.system_state }, null, 2)
          }}</pre>
        </details>
      </div>

      <div v-if="wear" class="rounded border border-border bg-surface p-4">
        <h3 class="mb-2 text-sm font-semibold">Wear OS — estado del reloj</h3>
        <div class="grid grid-cols-2 gap-2 text-sm sm:grid-cols-4">
          <div>
            <div class="text-xs text-muted-foreground">Salud</div>
            <div class="font-bold">{{ wear.health_score ?? '—' }}</div>
          </div>
          <div>
            <div class="text-xs text-muted-foreground">Findings</div>
            <div class="font-bold">
              {{ wear.findings_confirmed ?? 0 }}/{{ wear.findings_total ?? 0 }}
            </div>
          </div>
          <div>
            <div class="text-xs text-muted-foreground">Targets activos</div>
            <div class="font-bold">{{ wear.targets_active ?? '—' }}</div>
          </div>
          <div>
            <div class="text-xs text-muted-foreground">Aprobaciones pendientes</div>
            <div class="font-bold" :class="(wear.pending_approvals ?? 0) > 0 ? 'text-warning' : ''">
              {{ wear.pending_approvals ?? 0 }}
            </div>
          </div>
        </div>
        <div class="mt-2 text-xs text-muted-foreground">
          workflows: {{ wear.active_workflows ?? 0 }} · scheduler:
          {{ wear.scheduler_running ? 'corriendo' : 'detenido' }} ·
          {{ wear.system_online ? 'reloj online' : 'reloj offline' }}
        </div>
      </div>

      <details class="rounded border border-border bg-surface p-4">
        <summary class="cursor-pointer text-sm font-medium">Health raw</summary>
        <pre class="mt-2 overflow-x-auto text-xs text-muted-foreground">{{ JSON.stringify(health, null, 2) }}</pre>
      </details>
    </template>
  </div>
</template>
