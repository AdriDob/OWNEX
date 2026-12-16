<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { api } from '@/lib/api'

interface Job {
  lane?: string
  id?: string
  title?: string
  status?: string
  reward?: number | string | null
  pid?: number | null
  alive?: boolean
  updated_at?: string | null
}

interface JobsResponse {
  jobs?: Job[]
}

const jobs = ref<Job[]>([])
const loading = ref(false)
const error = ref<string | null>(null)
const stopping = ref<string | null>(null)
const notice = ref<string | null>(null)

async function load() {
  loading.value = true
  error.value = null
  try {
    const res = await api.get<JobsResponse>('/api/workspace/jobs')
    jobs.value = res.jobs ?? []
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'Error cargando jobs'
  } finally {
    loading.value = false
  }
}

async function stopJob(job: Job) {
  if (!job.pid) return
  const key = `${job.lane}:${job.id}`
  stopping.value = key
  notice.value = null
  try {
    await api.post('/api/workspace/jobs/stop', { pid: job.pid })
    notice.value = `Señal de detención enviada a ${job.title ?? job.id} (pid ${job.pid})`
    setTimeout(() => void load(), 1500)
  } catch (e) {
    notice.value = e instanceof Error ? e.message : 'No se pudo detener el job'
  } finally {
    stopping.value = null
  }
}

const aliveJobs = () => jobs.value.filter((j) => j.alive)

onMounted(() => void load())
</script>

<template>
  <div class="space-y-4">
    <div class="flex items-center justify-between">
      <div>
        <h2 class="text-lg font-semibold">Automatizaciones</h2>
        <p class="text-xs text-muted-foreground">
          Jobs de los autopilots (makefun, devbounty, taskmarket, watchers). Podés detener procesos propios para liberar recursos.
        </p>
      </div>
      <button class="rounded bg-surface-hover px-3 py-1 text-sm" :disabled="loading" @click="load">
        Actualizar
      </button>
    </div>

    <p v-if="error" class="rounded bg-destructive/10 p-3 text-sm text-destructive">{{ error }}</p>
    <p v-if="notice" class="rounded bg-primary/10 p-3 text-sm text-primary">{{ notice }}</p>

    <div class="grid gap-3 sm:grid-cols-3">
      <div class="rounded border border-border bg-surface p-3">
        <div class="text-xs text-muted-foreground">Jobs totales</div>
        <div class="text-xl font-bold">{{ jobs.length }}</div>
      </div>
      <div class="rounded border border-border bg-surface p-3">
        <div class="text-xs text-muted-foreground">Corriendo</div>
        <div class="text-xl font-bold text-success">{{ aliveJobs().length }}</div>
      </div>
      <div class="rounded border border-border bg-surface p-3">
        <div class="text-xs text-muted-foreground">Detenibles</div>
        <div class="text-xl font-bold">{{ jobs.filter((j) => j.alive && j.pid).length }}</div>
      </div>
    </div>

    <div class="space-y-1">
      <div
        v-for="job in jobs"
        :key="`${job.lane}:${job.id}`"
        class="flex items-center gap-3 rounded border border-border bg-surface px-3 py-2"
      >
        <span
          class="h-2 w-2 shrink-0 rounded-full"
          :class="job.alive ? 'bg-success' : 'bg-muted-foreground/40'"
          :title="job.alive ? 'corriendo' : 'detenido'"
        />
        <div class="min-w-0 flex-1">
          <div class="truncate text-sm font-medium">{{ job.title ?? job.id }}</div>
          <div class="text-xs text-muted-foreground">
            {{ job.lane }} · {{ job.status }}
            <template v-if="job.reward"> · ${{ job.reward }}</template>
            <template v-if="job.pid"> · pid {{ job.pid }}</template>
          </div>
        </div>
        <button
          v-if="job.alive && job.pid"
          class="rounded bg-destructive/15 px-2 py-1 text-xs text-destructive transition-colors hover:bg-destructive/25 disabled:opacity-50"
          :disabled="stopping === `${job.lane}:${job.id}`"
          @click="stopJob(job)"
        >
          {{ stopping === `${job.lane}:${job.id}` ? '…' : 'Detener' }}
        </button>
      </div>
      <p v-if="!loading && !jobs.length" class="text-sm text-muted-foreground">
        No hay jobs registrados.
      </p>
      <p v-if="loading" class="text-sm text-muted-foreground">Cargando…</p>
    </div>
  </div>
</template>
