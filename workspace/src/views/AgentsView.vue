<script setup lang="ts">
import { onMounted, ref } from 'vue'

import ChatPanel from '@/components/ChatPanel.vue'
import { api } from '@/lib/api'

interface Overview {
  devin?: { available?: boolean; version?: string | null; task_counts?: Record<string, number>; recent_count?: number }
  copilot?: { provider_router?: string }
  remote_bridge?: { active_sessions?: number }
  errors?: string[]
}

interface DevinTask {
  task_id: string
  command_type?: string
  prompt?: string
  model?: string
  status?: string
  created_at?: string | null
  completed_at?: string | null
  duration_seconds?: number
  error?: string | null
}

const overview = ref<Overview | null>(null)
const tasks = ref<DevinTask[]>([])
const tasksNote = ref('')
const loading = ref(false)
const error = ref<string | null>(null)

const models = ref<{ models?: string[]; command_types?: string[] } | null>(null)
const showRunForm = ref(false)
const runPrompt = ref('')
const runCommandType = ref('run')
const runModel = ref('')
const runFiles = ref('')
const runSubmitting = ref(false)
const runResult = ref<{ ok?: boolean; task_id?: string; status?: string; error?: string } | null>(null)

const statusTone: Record<string, string> = {
  completed: 'text-success',
  running: 'text-primary',
  pending: 'text-warning',
  failed: 'text-destructive',
}

async function load() {
  loading.value = true
  error.value = null
  try {
    const [ov, tk, md] = await Promise.all([
      api.get<Overview>('/api/workspace/agents/overview'),
      api.get<{ tasks?: DevinTask[]; note?: string }>('/api/workspace/agents/devin/tasks', { limit: 20 }),
      api.get<{ models?: string[]; command_types?: string[] }>('/api/workspace/agents/devin/models').catch(() => null),
    ])
    overview.value = ov
    tasks.value = tk.tasks ?? []
    tasksNote.value = tk.note ?? ''
    models.value = md
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'Error cargando Agents'
  } finally {
    loading.value = false
  }
}

async function submitDevinTask() {
  const prompt = runPrompt.value.trim()
  if (!prompt || runSubmitting.value) return
  if (
    !window.confirm(
      `¿Ejecutar tarea Devin "${runCommandType.value}"?\n\nEsto lanza el CLI local con tu prompt. Continuar?`,
    )
  ) {
    return
  }
  runSubmitting.value = true
  runResult.value = null
  try {
    const res = await api.post<{ task?: DevinTask }>(
      '/api/workspace/agents/devin/run',
      {
        prompt,
        command_type: runCommandType.value,
        model: runModel.value || null,
        files: runFiles.value
          .split(',')
          .map((f) => f.trim())
          .filter(Boolean),
      },
    )
    runResult.value = res.task
      ? { ok: true, task_id: res.task.task_id, status: res.task.status }
      : { ok: true }
    runPrompt.value = ''
    runFiles.value = ''
    await load()
  } catch (e) {
    runResult.value = { ok: false, error: e instanceof Error ? e.message : 'Error ejecutando tarea' }
  } finally {
    runSubmitting.value = false
  }
}

onMounted(() => void load())
</script>

<template>
  <div class="space-y-4">
    <div class="flex items-center justify-between">
      <h2 class="text-lg font-semibold">Agents — Devin Center</h2>
      <button class="rounded bg-surface-hover px-3 py-1 text-sm" :disabled="loading" @click="load">
        {{ loading ? 'Cargando…' : 'Actualizar' }}
      </button>
    </div>

    <p v-if="error" class="rounded bg-destructive/10 p-3 text-sm text-destructive">{{ error }}</p>

    <div class="grid gap-3 sm:grid-cols-3">
      <div class="rounded border border-border bg-surface p-4">
        <div class="text-xs text-muted-foreground">Devin CLI</div>
        <div class="mt-1 text-lg font-bold" :class="overview?.devin?.available ? 'text-success' : 'text-destructive'">
          {{ overview?.devin?.available ? `Disponible ${overview.devin.version ?? ''}` : 'No disponible' }}
        </div>
        <div class="mt-1 text-xs text-muted-foreground">
          {{ overview?.devin?.recent_count ?? 0 }} tareas en memoria
          <span v-if="overview?.devin?.task_counts && Object.keys(overview.devin.task_counts).length">
            ({{ Object.entries(overview.devin.task_counts).map(([k, v]) => `${k}:${v}`).join(' · ') }})
          </span>
        </div>
      </div>
      <div class="rounded border border-border bg-surface p-4">
        <div class="text-xs text-muted-foreground">COPILOT</div>
        <div class="mt-1 text-lg font-bold">{{ overview?.copilot?.provider_router ?? '—' }}</div>
        <div class="mt-1 text-xs text-muted-foreground">Provider router (chat multi-provider)</div>
      </div>
      <div class="rounded border border-border bg-surface p-4">
        <div class="text-xs text-muted-foreground">Remote Bridge</div>
        <div class="mt-1 text-lg font-bold">{{ overview?.remote_bridge?.active_sessions ?? '—' }}</div>
        <div class="mt-1 text-xs text-muted-foreground">Sesiones Omega→Alpha activas</div>
      </div>
    </div>

    <div class="grid gap-4 lg:grid-cols-2">
      <div class="flex h-[32rem] flex-col rounded border border-border bg-surface p-4">
        <ChatPanel />
      </div>

      <div class="rounded border border-border bg-surface p-4">
        <div class="mb-2 flex items-center justify-between">
          <h3 class="text-sm font-semibold">Tareas Devin</h3>
          <button
            class="rounded bg-surface-hover px-2 py-0.5 text-xs hover:bg-surface"
            :disabled="!overview?.devin?.available"
            @click="showRunForm = !showRunForm"
          >
            {{ showRunForm ? 'Cancelar' : '+ Nueva tarea' }}
          </button>
        </div>

        <div v-if="showRunForm" class="mb-3 space-y-2 rounded border border-border/60 bg-background p-3">
          <textarea
            v-model="runPrompt"
            rows="3"
            placeholder="Describí la tarea para Devin CLI…"
            class="w-full rounded border border-border bg-surface px-2 py-1.5 text-sm"
          />
          <div class="flex flex-wrap gap-2">
            <select v-model="runCommandType" class="rounded border border-border bg-surface px-2 py-1 text-xs">
              <option v-for="ct in models?.command_types ?? ['run']" :key="ct" :value="ct">{{ ct }}</option>
            </select>
            <select v-model="runModel" class="rounded border border-border bg-surface px-2 py-1 text-xs">
              <option value="">modelo default</option>
              <option v-for="m in models?.models ?? []" :key="m" :value="m">{{ m }}</option>
            </select>
            <input
              v-model="runFiles"
              type="text"
              placeholder="archivos (csv, opcional)"
              class="min-w-40 flex-1 rounded border border-border bg-surface px-2 py-1 text-xs"
            />
          </div>
          <div class="flex items-center gap-2">
            <button
              class="rounded bg-primary px-3 py-1 text-xs text-primary-foreground disabled:opacity-50"
              :disabled="runSubmitting || !runPrompt.trim()"
              @click="submitDevinTask"
            >
              {{ runSubmitting ? 'Ejecutando…' : 'Ejecutar' }}
            </button>
            <span v-if="runResult?.ok" class="text-xs text-success">
              Tarea {{ runResult.task_id }} — {{ runResult.status }}
            </span>
            <span v-else-if="runResult?.error" class="text-xs text-destructive">{{ runResult.error }}</span>
          </div>
          <p class="text-xs text-muted-foreground">
            Ejecuta el Devin CLI local (opencode). Requiere confirmación antes de lanzar.
          </p>
        </div>

        <p v-if="tasksNote" class="mb-2 text-xs text-muted-foreground">{{ tasksNote }}</p>
        <p v-if="!tasks.length" class="text-sm text-muted-foreground">Sin tareas registradas en esta sesión del backend.</p>
        <ul v-else class="max-h-72 space-y-2 overflow-y-auto">
          <li v-for="t in tasks" :key="t.task_id" class="rounded border border-border/60 p-2">
            <div class="flex items-center justify-between gap-2">
              <span class="truncate text-sm">{{ t.prompt || t.task_id }}</span>
              <span class="shrink-0 text-xs font-medium" :class="statusTone[t.status ?? ''] ?? 'text-muted-foreground'">
                {{ t.status }}
              </span>
            </div>
            <div class="mt-1 flex gap-2 text-xs text-muted-foreground">
              <span>{{ t.command_type }}</span>
              <span>· {{ t.model }}</span>
              <span v-if="t.duration_seconds">· {{ t.duration_seconds }}s</span>
            </div>
            <p v-if="t.error" class="mt-1 text-xs text-destructive">{{ t.error }}</p>
          </li>
        </ul>
      </div>
    </div>
  </div>
</template>
