<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'

import { api } from '@/lib/api'

interface CredentialEvent {
  timestamp?: string
  action?: string
  platform?: string
  field?: string
}

interface RemoteCommand {
  id: string
  session_id?: string | null
  user_input?: string | null
  status?: string
  risk_level?: string | null
  requires_confirmation?: boolean | null
  created_at?: string | null
  completed_at?: string | null
}

interface AuditData {
  generated_at?: string
  credential_events?: CredentialEvent[]
  remote_commands?: RemoteCommand[]
  remote_pending?: number
  remote_command_count?: number
  errors?: string[]
}

const data = ref<AuditData | null>(null)
const loading = ref(true)
const error = ref<string | null>(null)
let timer: ReturnType<typeof setInterval> | null = null

const actionClass: Record<string, string> = {
  reveal: 'bg-destructive/20 text-destructive',
  rotate: 'bg-warning/20 text-warning',
}

const statusClass: Record<string, string> = {
  pending: 'bg-warning/20 text-warning',
  executing: 'bg-primary/20 text-primary',
  completed: 'bg-success/20 text-success',
  failed: 'bg-destructive/20 text-destructive',
}

function fmt(iso?: string | null): string {
  if (!iso) return '—'
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString()
}

async function load() {
  try {
    data.value = await api.get<AuditData>('/api/workspace/audit', { limit: 100 })
    error.value = null
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'Error cargando auditoría'
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  void load()
  timer = setInterval(() => void load(), 60000)
})
onUnmounted(() => {
  if (timer) clearInterval(timer)
})
</script>

<template>
  <div class="mx-auto flex max-w-5xl flex-col gap-4">
    <div>
      <h1 class="text-lg font-semibold">Auditoría</h1>
      <p class="text-xs text-muted-foreground">
        Accesos a credenciales y comandos remotos · solo lectura · se actualiza cada 60s
      </p>
    </div>

    <div v-if="error" class="rounded-lg border border-destructive/40 bg-destructive/10 px-3 py-2 text-sm text-destructive">
      {{ error }}
    </div>
    <div v-if="data?.errors?.length" class="rounded-lg border border-warning/40 bg-warning/10 px-3 py-2 text-xs text-warning">
      Fuentes con error: {{ data.errors.join(', ') }}
    </div>

    <section class="rounded-xl border bg-card">
      <header class="flex items-center justify-between border-b px-4 py-2">
        <h2 class="text-sm font-medium">Credenciales y secretos</h2>
        <span class="text-xs text-muted-foreground">{{ data?.credential_events?.length ?? 0 }} eventos</span>
      </header>
      <div v-if="loading" class="px-4 py-6 text-sm text-muted-foreground">Cargando…</div>
      <table v-else class="w-full text-sm">
        <thead>
          <tr class="border-b text-left text-xs text-muted-foreground">
            <th class="px-4 py-2 font-medium">Fecha</th>
            <th class="px-4 py-2 font-medium">Acción</th>
            <th class="px-4 py-2 font-medium">Plataforma</th>
            <th class="px-4 py-2 font-medium">Campo</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(e, i) in data?.credential_events ?? []" :key="i" class="border-b last:border-0">
            <td class="px-4 py-2 font-mono text-xs">{{ fmt(e.timestamp) }}</td>
            <td class="px-4 py-2">
              <span class="rounded px-1.5 py-0.5 text-xs" :class="actionClass[e.action ?? ''] ?? 'bg-muted text-muted-foreground'">
                {{ e.action ?? '—' }}
              </span>
            </td>
            <td class="px-4 py-2">{{ e.platform ?? '—' }}</td>
            <td class="px-4 py-2 font-mono text-xs">{{ e.field ?? '—' }}</td>
          </tr>
          <tr v-if="!(data?.credential_events?.length)">
            <td colspan="4" class="px-4 py-6 text-center text-sm text-muted-foreground">Sin eventos de credenciales registrados.</td>
          </tr>
        </tbody>
      </table>
    </section>

    <section class="rounded-xl border bg-card">
      <header class="flex items-center justify-between border-b px-4 py-2">
        <h2 class="text-sm font-medium">Comandos remotos</h2>
        <span class="text-xs text-muted-foreground">
          {{ data?.remote_command_count ?? 0 }} total · {{ data?.remote_pending ?? 0 }} pendientes
        </span>
      </header>
      <table class="w-full text-sm">
        <thead>
          <tr class="border-b text-left text-xs text-muted-foreground">
            <th class="px-4 py-2 font-medium">Fecha</th>
            <th class="px-4 py-2 font-medium">Comando</th>
            <th class="px-4 py-2 font-medium">Estado</th>
            <th class="px-4 py-2 font-medium">Riesgo</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="c in data?.remote_commands ?? []" :key="c.id" class="border-b last:border-0">
            <td class="px-4 py-2 font-mono text-xs">{{ fmt(c.created_at) }}</td>
            <td class="max-w-md truncate px-4 py-2" :title="c.user_input ?? ''">{{ c.user_input ?? c.id }}</td>
            <td class="px-4 py-2">
              <span class="rounded px-1.5 py-0.5 text-xs" :class="statusClass[c.status ?? ''] ?? 'bg-muted text-muted-foreground'">
                {{ c.status ?? '—' }}
              </span>
            </td>
            <td class="px-4 py-2 text-xs">{{ c.risk_level ?? '—' }}</td>
          </tr>
          <tr v-if="!(data?.remote_commands?.length)">
            <td colspan="4" class="px-4 py-6 text-center text-sm text-muted-foreground">Sin comandos remotos registrados.</td>
          </tr>
        </tbody>
      </table>
    </section>
  </div>
</template>
