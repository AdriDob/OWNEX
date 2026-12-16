<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'

import { api } from '@/lib/api'

interface RemoteSession {
  id: string
  device_id: string
  user_id: string
  created_at: string
  last_activity: string
  active_commands: number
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

interface RemoteOverview {
  sessions?: RemoteSession[]
  session_count?: number
  commands?: RemoteCommand[]
  pending_commands?: number
  command_count?: number
  errors?: string[]
}

const data = ref<RemoteOverview | null>(null)
const loading = ref(true)
const error = ref<string | null>(null)
let timer: ReturnType<typeof setInterval> | null = null

const riskClass: Record<string, string> = {
  safe: 'bg-success/20 text-success',
  moderate: 'bg-warning/20 text-warning',
  risky: 'bg-destructive/20 text-destructive',
  destructive: 'bg-destructive text-destructive-foreground',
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

const approving = ref<string | null>(null)
const actionError = ref<string | null>(null)

async function approveCommand(c: RemoteCommand) {
  if (!c.session_id) return
  if (!window.confirm(`¿Aprobar y ejecutar este comando remoto?\n\n${c.user_input ?? ''}`)) return
  approving.value = c.id
  actionError.value = null
  try {
    const res = await api.post<Record<string, unknown>>('/remote/approve', {
      session_id: c.session_id,
      command_id: c.id,
    })
    if (res.error) actionError.value = String(res.error)
    await load()
  } catch (e) {
    actionError.value = e instanceof Error ? e.message : 'Error aprobando comando'
  } finally {
    approving.value = null
  }
}

async function load() {
  try {
    data.value = await api.get<RemoteOverview>('/api/workspace/remote/overview')
    error.value = null
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'Error cargando remote overview'
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  void load()
  timer = setInterval(() => void load(), 30000)
})
onUnmounted(() => {
  if (timer) clearInterval(timer)
})
</script>

<template>
  <div class="mx-auto flex max-w-5xl flex-col gap-4">
    <div class="flex items-center justify-between">
      <div>
        <h1 class="text-lg font-semibold">Remote Gateway</h1>
        <p class="text-xs text-muted-foreground">
          Omega → Alpha bridge · aprobar un comando pendiente lo ejecuta en este PC (confirmación requerida)
        </p>
      </div>
      <button class="rounded bg-surface px-3 py-1 text-xs hover:bg-surface-hover" @click="load">
        Actualizar
      </button>
    </div>

    <div v-if="error" class="rounded-lg border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive">
      {{ error }}
    </div>

    <div v-if="data?.errors?.length" class="rounded-lg border border-warning/40 bg-warning/10 p-3 text-xs text-warning">
      <div v-for="e in data.errors" :key="e">{{ e }}</div>
    </div>

    <div class="grid grid-cols-3 gap-3">
      <div class="rounded-lg border border-border bg-surface p-3">
        <div class="text-xs text-muted-foreground">Sesiones activas</div>
        <div class="text-2xl font-bold">{{ data?.session_count ?? '—' }}</div>
      </div>
      <div class="rounded-lg border border-border bg-surface p-3">
        <div class="text-xs text-muted-foreground">Comandos totales</div>
        <div class="text-2xl font-bold">{{ data?.command_count ?? '—' }}</div>
      </div>
      <div class="rounded-lg border border-border bg-surface p-3">
        <div class="text-xs text-muted-foreground">Pendientes de aprobación</div>
        <div class="text-2xl font-bold" :class="(data?.pending_commands ?? 0) > 0 ? 'text-warning' : ''">
          {{ data?.pending_commands ?? '—' }}
        </div>
      </div>
    </div>

    <div class="rounded-lg border border-border bg-surface">
      <div class="border-b border-border px-3 py-2 text-sm font-medium">Sesiones</div>
      <table class="w-full text-sm">
        <thead>
          <tr class="border-b border-border text-left text-xs text-muted-foreground">
            <th class="px-3 py-2">ID</th>
            <th class="px-3 py-2">Dispositivo</th>
            <th class="px-3 py-2">Usuario</th>
            <th class="px-3 py-2">Última actividad</th>
            <th class="px-3 py-2 text-right">Comandos</th>
          </tr>
        </thead>
        <tbody>
          <tr v-if="loading" class="border-b border-border/50">
            <td colspan="5" class="px-3 py-4 text-center text-muted-foreground">Cargando…</td>
          </tr>
          <tr v-else-if="!(data?.sessions?.length)" class="border-b border-border/50">
            <td colspan="5" class="px-3 py-4 text-center text-muted-foreground">
              Sin sesiones — se crean desde la app móvil vía POST /remote/session
            </td>
          </tr>
          <tr v-for="s in data?.sessions" :key="s.id" class="border-b border-border/50">
            <td class="px-3 py-2 font-mono text-xs">{{ s.id }}</td>
            <td class="px-3 py-2">{{ s.device_id }}</td>
            <td class="px-3 py-2">{{ s.user_id }}</td>
            <td class="px-3 py-2 text-muted-foreground">{{ fmt(s.last_activity) }}</td>
            <td class="px-3 py-2 text-right">{{ s.active_commands }}</td>
          </tr>
        </tbody>
      </table>
    </div>

    <div class="rounded-lg border border-border bg-surface">
      <div class="border-b border-border px-3 py-2 text-sm font-medium">Auditoría de comandos</div>
      <div class="max-h-96 overflow-y-auto">
        <table class="w-full text-sm">
          <thead class="sticky top-0 bg-surface">
            <tr class="border-b border-border text-left text-xs text-muted-foreground">
              <th class="px-3 py-2">Comando</th>
              <th class="px-3 py-2">Sesión</th>
              <th class="px-3 py-2">Riesgo</th>
              <th class="px-3 py-2">Estado</th>
              <th class="px-3 py-2">Creado</th>
              <th class="px-3 py-2"></th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="!(data?.commands?.length)" class="border-b border-border/50">
              <td colspan="6" class="px-3 py-4 text-center text-muted-foreground">Sin comandos registrados</td>
            </tr>
            <tr v-for="c in data?.commands" :key="c.id" class="border-b border-border/50">
              <td class="max-w-64 truncate px-3 py-2" :title="c.user_input ?? ''">{{ c.user_input ?? '—' }}</td>
              <td class="px-3 py-2 font-mono text-xs text-muted-foreground">{{ c.session_id ?? '—' }}</td>
              <td class="px-3 py-2">
                <span
                  v-if="c.risk_level"
                  class="rounded px-1.5 py-0.5 text-xs"
                  :class="riskClass[c.risk_level] ?? 'bg-surface-hover text-muted-foreground'"
                >
                  {{ c.risk_level }}
                </span>
                <span v-else class="text-muted-foreground">—</span>
              </td>
              <td class="px-3 py-2">
                <span
                  class="rounded px-1.5 py-0.5 text-xs"
                  :class="statusClass[c.status ?? ''] ?? 'bg-surface-hover text-muted-foreground'"
                >
                  {{ c.status ?? '—' }}
                </span>
                <span v-if="c.requires_confirmation" class="ml-1 text-xs text-warning" title="Requirió aprobación">🔒</span>
              </td>
              <td class="px-3 py-2 text-muted-foreground">{{ fmt(c.created_at) }}</td>
              <td class="px-3 py-2">
                <button
                  v-if="c.status === 'pending' && c.session_id"
                  class="rounded bg-warning/20 px-2 py-0.5 text-xs text-warning hover:bg-warning/30 disabled:opacity-50"
                  :disabled="approving === c.id"
                  @click="approveCommand(c)"
                >
                  {{ approving === c.id ? '…' : 'Aprobar' }}
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <p v-if="actionError" class="rounded bg-destructive/10 p-3 text-sm text-destructive">{{ actionError }}</p>

    <p class="text-xs text-muted-foreground">
      Endpoints de control (fuera del workspace, requieren sesión): POST /remote/session ·
      POST /remote/chat · POST /remote/approve · WS /remote/ws/{session_id}
    </p>
  </div>
</template>
