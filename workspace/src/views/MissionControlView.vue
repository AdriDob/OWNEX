<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'

import { api } from '@/lib/api'
import { useEventsStore } from '@/stores/events'
import type { NextAction } from '@/lib/workspace-types'

const eventsStore = useEventsStore()

interface Health {
  api?: string
  eventbus?: { status?: string; handler_count?: number }
  scheduler?: { status?: string; running?: boolean }
  workbank_count?: number
}

interface Pipeline {
  total?: number
  by_state?: Record<string, number>
  in_progress?: number
  terminal_positive?: number
  conversion_rate?: number
}

interface Income {
  payouts?: Array<{ amount?: number; currency?: string }>
  submissions?: unknown[]
  revenue_pipeline?: { total_payouts?: number; pending_payouts?: number; pending_amount?: number; active_submissions?: number }
  collected_by_currency?: Record<string, number>
  workbank?: { by_status?: Record<string, { count?: number }> }
}

interface Workbank {
  total?: number
  counts_by_status?: Record<string, number>
  ready_to_deliver_by_record_type?: Record<string, number>
}

interface Jobs {
  jobs?: Array<{ alive?: boolean; status?: string }>
  running?: number
}

interface Notifs {
  notifications?: Array<{ read?: boolean; title?: string; body?: string; created_at?: string; severity?: string }>
}

interface Risk {
  paused?: boolean
  exposure?: { within_limit?: boolean }
}

interface Queue {
  counts?: Record<string, number>
  total?: number
}

interface AttentionItem {
  label: string
  detail: string
  to: string
  tone: 'warn' | 'bad'
}

interface Card {
  label: string
  value: string | number
  hint?: string
  tone?: 'ok' | 'warn' | 'bad' | 'neutral'
  to?: string
}

const cards = ref<Card[]>([])
const attention = ref<AttentionItem[]>([])
const nextAction = ref<NextAction | null>(null)
const recentNotifs = ref<NonNullable<Notifs['notifications']>>([])
const loading = ref(true)
const error = ref<string | null>(null)
const lastUpdate = ref<string | null>(null)

const toneClass: Record<NonNullable<Card['tone']>, string> = {
  ok: 'text-success',
  warn: 'text-warning',
  bad: 'text-destructive',
  neutral: '',
}
const attentionClass = { warn: 'border-warning/40 bg-warning/5', bad: 'border-destructive/40 bg-destructive/5' } as const

function moneyByCurrency(map?: Record<string, number>): string {
  if (!map || !Object.keys(map).length) return '—'
  return Object.entries(map).map(([c, v]) => `${v} ${c}`).join(' · ')
}

async function load() {
  loading.value = true
  error.value = null
  try {
    const [health, pipeline, income, workbank, opps, notifs, risk, jobs, queue, nba] =
      await Promise.allSettled([
        api.get<Health>('/api/workspace/health'),
        api.get<Pipeline>('/api/workspace/earn/pipeline'),
        api.get<Income>('/api/workspace/earn/income'),
        api.get<Workbank>('/api/workspace/earn/workbank'),
        api.get<{ total?: number }>('/api/workspace/earn/opportunities', { limit: 20 }),
        api.get<Notifs>('/api/workspace/notifications', { limit: 100 }),
        api.get<Risk>('/api/workspace/invest/risk'),
        api.get<Jobs>('/api/workspace/jobs'),
        api.get<Queue>('/api/workspace/agents/queue'),
        api.get<NextAction>('/api/workspace/earn/next-action'),
      ])
    nextAction.value = nba.status === 'fulfilled' ? nba.value : null

    const next: Card[] = []
    const attn: AttentionItem[] = []

    const h = health.status === 'fulfilled' ? health.value : null
    if (!h) {
      next.push({ label: 'Backend', value: 'OFFLINE', tone: 'bad' })
      attn.push({ label: 'Backend sin respuesta', detail: 'La API no contestó — revisá el servicio', to: '/sistema/servicios', tone: 'bad' })
      error.value = 'No se pudo contactar el backend'
    } else {
      const degraded = h.api !== 'ok' || h.scheduler?.running === false
      next.push({
        label: 'Sistema',
        value: degraded ? 'DEGRADADO' : 'Operativo',
        hint: `EventBus: ${h.eventbus?.status ?? '—'} · Scheduler: ${h.scheduler?.status ?? '—'}`,
        tone: degraded ? 'warn' : 'ok',
        to: '/sistema/servicios',
      })
      if (h.scheduler?.running === false) {
        attn.push({ label: 'Scheduler detenido', detail: 'Los jobs automáticos no están corriendo', to: '/manage/automatizaciones', tone: 'bad' })
      }
    }

    const inc = income.status === 'fulfilled' ? income.value : null
    if (inc) {
      const rp = inc.revenue_pipeline ?? {}
      const collected = inc.collected_by_currency ?? {}
      const hasCollected = Object.keys(collected).length > 0
      next.push({
        label: 'Cobrado y verificado',
        value: hasCollected ? moneyByCurrency(collected) : 0,
        hint: `${rp.total_payouts ?? 0} payouts confirmados`,
        tone: hasCollected ? 'ok' : 'neutral',
        to: '/ingresos',
      })
      const pending = rp.pending_payouts ?? 0
      const inReview = inc.submissions?.length ?? rp.active_submissions ?? 0
      if (pending > 0 || inReview > 0) {
        next.push({
          label: 'Por confirmar / en revisión',
          value: pending + inReview,
          hint: `${pending} pagos pendientes · ${inReview} envíos en revisión`,
          tone: 'warn',
          to: '/ingresos',
        })
      }
      const unpaid = inc.workbank?.by_status?.unpaid_evidence?.count ?? 0
      if (unpaid > 0) {
        attn.push({
          label: `${unpaid} entregas sin cobrar`,
          detail: 'Evidencia de entrega registrada pero la plataforma no pagó todavía',
          to: '/entregas',
          tone: 'warn',
        })
      }
    }

    const pipe = pipeline.status === 'fulfilled' ? pipeline.value : null
    if (pipe) {
      const waiting = pipe.by_state?.WAITING_HUMAN ?? 0
      const submitted = pipe.by_state?.SUBMITTED ?? 0
      const ready = pipe.by_state?.READY ?? 0
      const discovered = pipe.by_state?.DISCOVERED ?? 0
      next.push({
        label: 'Pipeline de entregas',
        value: pipe.in_progress ?? pipe.total ?? 0,
        hint: `${ready} listas · ${submitted} enviadas · ${waiting} esperan humano · ${discovered} descubiertas`,
        tone: waiting > 0 ? 'warn' : 'neutral',
        to: '/entregas',
      })
      if (waiting > 0) {
        attn.push({
          label: `${waiting} items esperan aprobación humana`,
          detail: 'Requieren tu decisión antes de avanzar',
          to: '/entregas',
          tone: 'warn',
        })
      }
    }

    const wb = workbank.status === 'fulfilled' ? workbank.value : null
    if (wb) {
      const readyDeliver = wb.counts_by_status?.ready_to_deliver ?? 0
      const readyTypes = wb.ready_to_deliver_by_record_type ?? {}
      const readyPrograms = readyTypes.program ?? 0
      const readyTasks = readyTypes.task ?? 0
      next.push({
        label: 'WorkBank',
        value: wb.total ?? 0,
        hint: `${readyDeliver} listas para trabajar: ${readyPrograms} programas · ${readyTasks} trabajos · ${readyDeliver - readyPrograms - readyTasks} sin clasificar`,
        tone: 'neutral',
        to: '/trabajo',
      })
      if (readyDeliver > 20) {
        attn.push({
          label: `${readyDeliver} oportunidades listas para entregar`,
          detail: 'WorkBank acumulado — priorizá por recompensa',
          to: '/trabajo',
          tone: 'warn',
        })
      }
    }

    if (opps.status === 'fulfilled') {
      next.push({
        label: 'Oportunidades',
        value: opps.value.total ?? 0,
        hint: 'feed unificado (workbank + discovery)',
        tone: 'neutral',
        to: '/oportunidades',
      })
    }

    const j = jobs.status === 'fulfilled' ? jobs.value : null
    if (j) {
      next.push({
        label: 'Agentes activos',
        value: j.running ?? 0,
        hint: `${j.jobs?.length ?? 0} jobs conocidos`,
        tone: (j.running ?? 0) > 0 ? 'ok' : 'neutral',
        to: '/agentes/sesiones',
      })
    }

    const rk = risk.status === 'fulfilled' ? risk.value : null
    if (rk && (rk.paused || rk.exposure?.within_limit === false)) {
      attn.push({
        label: rk.paused ? 'Inversión pausada' : 'Exposición fuera de límite',
        detail: 'Revisar estado de riesgo en Invest',
        to: '/inversiones/riesgo',
        tone: 'bad',
      })
    }

    if (notifs.status === 'fulfilled') {
      const list = notifs.value.notifications ?? []
      recentNotifs.value = list.slice(0, 6)
      const unread = list.filter((n) => !n.read)
      next.push({
        label: 'Notificaciones',
        value: unread.length,
        hint: unread.length ? 'sin leer' : 'todo leído',
        tone: unread.length ? 'warn' : 'ok',
        to: '/sistema/notificaciones',
      })
      const critical = unread.filter((n) => n.severity === 'critical' || n.severity === 'error')
      for (const n of critical.slice(0, 3)) {
        attn.push({
          label: n.title ?? 'Notificación crítica',
          detail: n.body ?? '',
          to: '/sistema/notificaciones',
          tone: 'bad',
        })
      }
    }

    if (queue.status === 'fulfilled') {
      const wh = queue.value.counts?.waiting_human ?? 0
      if (wh > 0 && !attn.some((a) => a.label.includes('esperan aprobación'))) {
        attn.push({
          label: `${wh} items en cola esperando humano`,
          detail: 'Execution queue — aprobación requerida',
          to: '/agentes/cola',
          tone: 'warn',
        })
      }
    }

    cards.value = next
    attention.value = attn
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

// Live refresh: any EventBus event bumps the counter; reload is throttled
// to avoid hammering the API on event bursts.
let lastEventLoad = 0
watch(
  () => eventsStore.events.length,
  () => {
    const now = Date.now()
    if (now - lastEventLoad < 5000) return
    lastEventLoad = now
    void load()
  },
)
</script>

<template>
  <div class="space-y-6">
    <div class="flex items-center justify-between">
      <div>
        <h2 class="text-lg font-semibold">Hoy</h2>
        <p class="text-xs text-muted-foreground">
          Centro operativo de OWNEX — datos reales, actualizado: {{ lastUpdate ?? '—' }}
        </p>
      </div>
      <button class="rounded bg-surface-hover px-3 py-1 text-sm" :disabled="loading" @click="load">
        {{ loading ? 'Cargando…' : 'Actualizar' }}
      </button>
    </div>

    <p v-if="error" class="rounded bg-destructive/10 p-3 text-sm text-destructive">{{ error }}</p>

    <div v-if="attention.length" class="space-y-2">
      <h3 class="text-sm font-semibold text-warning">Requiere tu atención</h3>
      <div
        v-for="(a, i) in attention"
        :key="i"
        class="flex items-center justify-between gap-3 rounded-lg border p-3"
        :class="attentionClass[a.tone]"
      >
        <div>
          <div class="text-sm font-medium">{{ a.label }}</div>
          <div class="text-xs text-muted-foreground">{{ a.detail }}</div>
        </div>
        <RouterLink :to="a.to" class="shrink-0 text-xs text-primary hover:underline">Abrir →</RouterLink>
      </div>
    </div>

    <div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      <RouterLink
        v-for="card in cards"
        :key="card.label"
        :to="card.to ?? '/hoy'"
        class="rounded border border-border bg-surface p-4 transition-colors hover:border-primary/40"
      >
        <div class="text-xs text-muted-foreground">{{ card.label }}</div>
        <div class="mt-1 text-2xl font-bold" :class="toneClass[card.tone ?? 'neutral']">
          {{ card.value }}
        </div>
        <div v-if="card.hint" class="mt-1 text-xs text-muted-foreground">{{ card.hint }}</div>
      </RouterLink>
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
        <RouterLink :to="nextAction.action.workbank_item_id ? '/trabajo' : '/oportunidades'" class="text-primary hover:underline">
          Ver en Earn →
        </RouterLink>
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

    <div v-if="recentNotifs.length" class="rounded border border-border bg-surface p-4">
      <div class="mb-2 flex items-center justify-between">
        <h3 class="text-sm font-semibold">Actividad reciente</h3>
        <RouterLink to="/sistema/notificaciones" class="text-xs text-primary hover:underline">Ver todas →</RouterLink>
      </div>
      <ul class="space-y-1.5">
        <li v-for="(n, i) in recentNotifs" :key="i" class="flex items-start gap-2 text-xs">
          <span
            class="mt-0.5 h-1.5 w-1.5 shrink-0 rounded-full"
            :class="n.read ? 'bg-muted-foreground/40' : 'bg-primary'"
          />
          <span :class="n.read ? 'text-muted-foreground' : 'text-foreground'">
            {{ n.title ?? n.body ?? 'Notificación' }}
          </span>
        </li>
      </ul>
    </div>
  </div>
</template>
