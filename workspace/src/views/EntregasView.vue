<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'

import { api } from '@/lib/api'

interface DeliveryItem {
  id?: string
  title?: string
  platform?: string
  status?: string
  reward?: number | string | null
  currency?: string
  deliverables?: string[]
  submission_url?: string | null
  url?: string | null
  updated_at?: string | null
}

interface PipelineEntry {
  item_id?: string
  source?: string
  state?: string
  payload?: Record<string, unknown>
  updated_at?: string | null
}

interface Deliveries {
  workbank_items?: DeliveryItem[]
  ready_to_deliver?: { id?: string; title?: string; platform?: string; reward?: number; url?: string }[]
  pipeline?: PipelineEntry[]
  errors?: string[]
}

interface PipelineAnalytics {
  total?: number
  by_state?: Record<string, number>
  terminal_positive?: number
  terminal_negative?: number
  in_progress?: number
  conversion_rate?: number
}

const STAGE_ORDER = [
  'ready_to_deliver',
  'preparing',
  'ready_to_apply',
  'needs_access',
  'needs_revalidation',
  'delivered',
  'unpaid_evidence',
  'blocked',
  'expired',
]

const STAGE_LABELS: Record<string, string> = {
  ready_to_deliver: 'Listos para entregar',
  preparing: 'En preparación',
  ready_to_apply: 'Listos para aplicar',
  needs_access: 'Requieren acceso',
  needs_revalidation: 'Revalidar',
  delivered: 'Entregados',
  unpaid_evidence: 'Evidencia de no-pago',
  blocked: 'Bloqueados',
  expired: 'Expirados',
}

const PIPELINE_LABELS: Record<string, string> = {
  executing: 'Ejecutando',
  waiting_human: 'Esperando acción',
  submitted: 'Enviado',
  verification: 'En verificación',
  paid: 'Pagado',
  rejected: 'Rechazado',
}

const data = ref<Deliveries | null>(null)
const analytics = ref<PipelineAnalytics | null>(null)
const loading = ref(false)
const error = ref<string | null>(null)

const byStage = computed(() => {
  const map = new Map<string, DeliveryItem[]>()
  for (const item of data.value?.workbank_items ?? []) {
    const stage = item.status ?? 'unknown'
    if (!map.has(stage)) map.set(stage, [])
    map.get(stage)?.push(item)
  }
  return STAGE_ORDER.filter((s) => map.has(s)).map((s) => ({
    stage: s,
    label: STAGE_LABELS[s] ?? s,
    items: map.get(s) ?? [],
  }))
})

const activePipeline = computed(() =>
  (data.value?.pipeline ?? []).filter((p) =>
    ['executing', 'waiting_human', 'submitted', 'verification'].includes(p.state ?? ''),
  ),
)

async function load() {
  loading.value = true
  error.value = null
  try {
    const [d, a] = await Promise.all([
      api.get<Deliveries>('/api/workspace/earn/deliveries'),
      api.get<PipelineAnalytics>('/api/workspace/earn/pipeline').catch(() => null),
    ])
    data.value = d
    analytics.value = a
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'Error cargando entregas'
  } finally {
    loading.value = false
  }
}

onMounted(() => void load())
</script>

<template>
  <div class="space-y-4">
    <div class="flex items-center justify-between">
      <div>
        <h2 class="text-lg font-semibold">Entregas</h2>
        <p class="text-xs text-muted-foreground">
          Ciclo de vida de trabajos: preparación → entrega → revisión → pago.
        </p>
      </div>
      <button class="rounded bg-surface-hover px-3 py-1 text-sm" :disabled="loading" @click="load">
        Actualizar
      </button>
    </div>

    <p v-if="error" class="rounded bg-destructive/10 p-3 text-sm text-destructive">{{ error }}</p>

    <div v-if="analytics" class="grid gap-3 sm:grid-cols-4">
      <div class="rounded border border-border bg-surface p-3">
        <div class="text-xs text-muted-foreground">En pipeline</div>
        <div class="text-xl font-bold">{{ analytics.in_progress ?? '—' }}</div>
      </div>
      <div class="rounded border border-border bg-surface p-3">
        <div class="text-xs text-muted-foreground">Pagados</div>
        <div class="text-xl font-bold text-success">{{ analytics.terminal_positive ?? 0 }}</div>
      </div>
      <div class="rounded border border-border bg-surface p-3">
        <div class="text-xs text-muted-foreground">Rechazados/bloqueados</div>
        <div class="text-xl font-bold text-destructive">{{ analytics.terminal_negative ?? 0 }}</div>
      </div>
      <div class="rounded border border-border bg-surface p-3">
        <div class="text-xs text-muted-foreground">Conversión</div>
        <div class="text-xl font-bold">
          {{ analytics.conversion_rate != null ? `${Math.round(analytics.conversion_rate * 100)}%` : '—' }}
        </div>
      </div>
    </div>

    <div v-if="data?.ready_to_deliver?.length" class="rounded border border-primary/40 bg-primary/5 p-3">
      <h3 class="text-sm font-semibold text-primary">
        {{ data.ready_to_deliver.length }} listo{{ data.ready_to_deliver.length === 1 ? '' : 's' }} para entregar ahora
      </h3>
      <p class="mt-1 text-xs text-muted-foreground">
        La preparación y el envío se gestionan desde
        <RouterLink to="/trabajo" class="text-primary underline">Trabajo</RouterLink>.
      </p>
    </div>

    <div v-if="activePipeline.length" class="space-y-2">
      <h3 class="text-sm font-semibold">Pipeline de pagos</h3>
      <div class="space-y-1">
        <div
          v-for="p in activePipeline"
          :key="p.item_id"
          class="flex items-center gap-3 rounded border border-border bg-surface px-3 py-2 text-sm"
        >
          <span
            class="rounded px-1.5 py-0.5 text-xs"
            :class="
              p.state === 'waiting_human'
                ? 'bg-warning/20 text-warning'
                : p.state === 'submitted' || p.state === 'verification'
                  ? 'bg-primary/20 text-primary'
                  : 'bg-surface-hover text-muted-foreground'
            "
          >
            {{ PIPELINE_LABELS[p.state ?? ''] ?? p.state }}
          </span>
          <span class="truncate">{{ p.item_id }}</span>
          <span class="ml-auto text-xs text-muted-foreground">{{ p.source }}</span>
        </div>
      </div>
    </div>

    <div v-for="group in byStage" :key="group.stage" class="space-y-2">
      <h3 class="text-sm font-semibold text-muted-foreground">
        {{ group.label }} <span class="text-xs">({{ group.items.length }})</span>
      </h3>
      <div class="space-y-1">
        <div
          v-for="item in group.items"
          :key="item.id"
          class="rounded border border-border bg-surface px-3 py-2"
        >
          <div class="flex items-center gap-3">
            <div class="min-w-0 flex-1">
              <div class="truncate text-sm font-medium">{{ item.title ?? item.id }}</div>
              <div class="text-xs text-muted-foreground">
                {{ item.platform ?? '—' }}
                <template v-if="item.reward"> · {{ item.reward }} {{ item.currency ?? '' }}</template>
                <template v-if="item.updated_at"> · {{ String(item.updated_at).slice(0, 10) }}</template>
              </div>
            </div>
            <a
              v-if="item.url"
              :href="item.url"
              target="_blank"
              rel="noopener"
              class="text-xs text-primary hover:underline"
            >
              Abrir ↗
            </a>
            <a
              v-if="item.submission_url"
              :href="item.submission_url"
              target="_blank"
              rel="noopener"
              class="text-xs text-success hover:underline"
            >
              Submission ↗
            </a>
          </div>
          <div v-if="item.deliverables?.length" class="mt-1 flex flex-wrap gap-1">
            <span
              v-for="(d, i) in item.deliverables.slice(0, 4)"
              :key="i"
              class="rounded bg-surface-hover px-1.5 py-0.5 text-xs text-muted-foreground"
            >
              {{ d }}
            </span>
            <span v-if="item.deliverables.length > 4" class="text-xs text-muted-foreground">
              +{{ item.deliverables.length - 4 }}
            </span>
          </div>
        </div>
      </div>
    </div>

    <p v-if="!loading && !byStage.length && !activePipeline.length" class="text-sm text-muted-foreground">
      No hay entregas en curso. Los trabajos aparecen acá cuando el WorkBank los prepara.
    </p>
    <p v-if="loading" class="text-sm text-muted-foreground">Cargando…</p>
    <p v-if="data?.errors?.length" class="text-xs text-warning">
      Errores parciales: {{ data.errors.join(', ') }}
    </p>
  </div>
</template>
