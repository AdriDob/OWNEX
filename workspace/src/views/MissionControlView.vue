<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'

import { api } from '@/lib/api'
import type { NextAction } from '@/lib/workspace-types'

interface Health {
  api?: string
  eventbus?: { status?: string; handler_count?: number }
  scheduler?: { status?: string; running?: boolean }
  workbank_count?: number
}

interface Card {
  label: string
  value: string | number
  hint?: string
  tone?: 'ok' | 'warn' | 'bad' | 'neutral'
}

const cards = ref<Card[]>([])
const nextAction = ref<NextAction | null>(null)
const loading = ref(true)
const error = ref<string | null>(null)
const lastUpdate = ref<string | null>(null)

const toneClass: Record<NonNullable<Card['tone']>, string> = {
  ok: 'text-success',
  warn: 'text-warning',
  bad: 'text-destructive',
  neutral: '',
}

async function load() {
  loading.value = true
  error.value = null
  try {
    const [health, opps, workbank, notifs, invest, nba] = await Promise.allSettled([
      api.get<Health>('/api/workspace/health'),
      api.get<{ opportunities?: unknown[]; total?: number }>('/api/workspace/earn/opportunities', { limit: 20 }),
      api.get<{ total?: number; counts_by_status?: Record<string, number> }>('/api/workspace/earn/workbank'),
      api.get<{ notifications?: { read?: boolean }[] }>('/api/workspace/notifications', { limit: 100 }),
      api.get<{ accounts?: { balance?: number | string | null }[]; errors?: string[] }>('/api/workspace/invest/summary'),
      api.get<NextAction>('/api/workspace/earn/next-action'),
    ])
    nextAction.value = nba.status === 'fulfilled' ? nba.value : null

    const next: Card[] = []

    if (health.status === 'fulfilled') {
      const h = health.value
      next.push({
        label: 'Backend',
        value: h.api === 'ok' ? 'ONLINE' : 'DEGRADED',
        hint: `EventBus: ${h.eventbus?.status ?? '—'} · Scheduler: ${h.scheduler?.status ?? '—'}`,
        tone: h.api === 'ok' ? 'ok' : 'bad',
      })
    } else {
      next.push({ label: 'Backend', value: 'OFFLINE', tone: 'bad' })
      error.value = 'No se pudo contactar el backend'
    }

    if (opps.status === 'fulfilled') {
      next.push({
        label: 'Oportunidades',
        value: opps.value.total ?? opps.value.opportunities?.length ?? 0,
        hint: 'feed unificado (workbank + discovery + vault + intelligence)',
        tone: 'neutral',
      })
    }

    if (workbank.status === 'fulfilled') {
      const ready = workbank.value.counts_by_status?.ready ?? 0
      const claimed = workbank.value.counts_by_status?.claimed ?? 0
      next.push({
        label: 'WorkBank',
        value: workbank.value.total ?? 0,
        hint: `${ready} ready · ${claimed} claimed`,
        tone: 'neutral',
      })
    }

    if (notifs.status === 'fulfilled') {
      const unread = (notifs.value.notifications ?? []).filter((n) => !n.read).length
      next.push({
        label: 'Notificaciones',
        value: unread,
        hint: unread ? 'sin leer' : 'todo leído',
        tone: unread ? 'warn' : 'ok',
      })
    }

    if (invest.status === 'fulfilled') {
      const accounts = invest.value.accounts ?? []
      const total = accounts.reduce((acc, a) => {
        const v = typeof a.balance === 'number' ? a.balance : parseFloat(String(a.balance ?? ''))
        return acc + (Number.isFinite(v) ? v : 0)
      }, 0)
      const errs = invest.value.errors?.length ?? 0
      next.push({
        label: 'Invest (suma fuentes)',
        value: `$${total.toFixed(2)}`,
        hint: `${accounts.length} fuentes${errs ? ` · ${errs} errores` : ''}`,
        tone: errs ? 'warn' : 'neutral',
      })
    }

    cards.value = next
    lastUpdate.value = new Date().toLocaleTimeString()
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  void load()
  const timer = setInterval(load, 60000)
  return () => clearInterval(timer)
})
</script>

<template>
  <div class="space-y-6">
    <div class="flex items-center justify-between">
      <div>
        <h2 class="text-lg font-semibold">Mission Control</h2>
        <p class="text-xs text-muted-foreground">
          ¿OWNEX funciona? ¿Qué está pasando? Actualizado: {{ lastUpdate ?? '—' }}
        </p>
      </div>
      <button class="rounded bg-surface-hover px-3 py-1 text-sm" :disabled="loading" @click="load">
        {{ loading ? 'Cargando…' : 'Actualizar' }}
      </button>
    </div>

    <p v-if="error" class="rounded bg-destructive/10 p-3 text-sm text-destructive">{{ error }}</p>

    <div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      <div
        v-for="card in cards"
        :key="card.label"
        class="rounded border border-border bg-surface p-4"
      >
        <div class="text-xs text-muted-foreground">{{ card.label }}</div>
        <div class="mt-1 text-2xl font-bold" :class="toneClass[card.tone ?? 'neutral']">
          {{ card.value }}
        </div>
        <div v-if="card.hint" class="mt-1 text-xs text-muted-foreground">{{ card.hint }}</div>
      </div>
    </div>

    <div
      v-if="nextAction?.action"
      class="rounded-lg border border-primary/40 bg-primary/5 p-4"
    >
      <div class="flex items-center justify-between gap-2">
        <h3 class="text-sm font-semibold text-primary">Próxima mejor acción</h3>
        <span v-if="nextAction.state" class="rounded bg-surface-hover px-2 py-0.5 text-xs text-muted-foreground">
          {{ nextAction.state }}
        </span>
      </div>
      <div class="mt-1 text-sm font-medium">{{ nextAction.action.title }}</div>
      <p v-if="nextAction.action.instruction" class="mt-1 text-xs text-muted-foreground">
        {{ nextAction.action.instruction }}
      </p>
      <div class="mt-2 flex flex-wrap items-center gap-3 text-xs">
        <RouterLink to="/earn" class="text-primary hover:underline">Ver en Earn →</RouterLink>
        <a
          v-if="nextAction.action.url"
          :href="nextAction.action.url"
          target="_blank"
          rel="noopener noreferrer"
          class="text-muted-foreground hover:underline"
        >
          {{ nextAction.action.platform ?? 'Plataforma' }} ↗
        </a>
        <span v-if="nextAction.action.actor_label" class="text-muted-foreground">
          Actor: {{ nextAction.action.actor_label }}
        </span>
      </div>
    </div>

    <p class="text-xs text-muted-foreground">
      Vista de solo lectura compuesta desde <code>/api/workspace/*</code>.
    </p>
  </div>
</template>
