<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import GuidePanel from '@/components/GuidePanel.vue'
import { api } from '@/lib/api'
import type { Guide } from '@/lib/guide-types'
import type { NextAction } from '@/lib/workspace-types'

interface EarnSource {
  name: string
  url?: string
  category?: string
  status?: string
  last_seen?: string | null
  origin?: string
  argentina_ok?: boolean | null
  description?: string
  type?: string
  apply_method?: string
  quality_score?: number | null
  estimated_payout_range?: string
  requires_account?: boolean
  requires_portfolio?: boolean
  requires_interview?: boolean
  language?: string
  region?: string
  tags?: string[]
  credential_kind?: string
}

interface Workbank {
  store_path?: string
  persistence_error?: string | null
  total?: number
  counts_by_status?: Record<string, number>
  pending_payout?: {
    count?: number
    items?: Array<{
      id?: string
      title?: string
      platform?: string
      reward?: number | null
      currency?: string
      url?: string
    }>
  }
  quarantined?: {
    count?: number
    by_class?: Record<string, number>
    items?: Array<{
      id?: string
      title?: string
      url?: string
      quarantine?: { class?: string; reason?: string }
    }>
  }
  progress?: Record<string, unknown>
  items?: Array<{
    id?: string
    title?: string
    status?: string
    reward?: number | null
    platform?: string
    category?: string
    currency?: string
    url?: string
    deliverables?: string[]
    access_requirement?: string
    access_status?: string
    ready_to_deliver?: boolean
    record_type?: string
    created_at?: string
  }>
  items_truncated?: boolean
}

interface Opportunity {
  id?: string
  title?: string
  source?: string
  reward?: number | null
  currency?: string | null
  status?: string
  platform?: string
  category?: string
  url?: string
  created_at?: string
}

interface OpportunitiesResponse {
  opportunities?: Opportunity[]
  total?: number
  per_source?: Record<string, number>
}

interface IncomeLedger {
  workbank?: {
    by_status?: Record<string, { count: number; reward_total: number }>
    reward_by_currency?: Record<string, number>
    note?: string
  }
  revenue_pipeline?: Record<string, unknown>
  errors?: string[]
}

type EarnTab = 'explore' | 'workbank' | 'sources' | 'income'

const props = defineProps<{ fixedTab?: EarnTab }>()

const tab = ref<EarnTab>(props.fixedTab ?? 'explore')
const sources = ref<EarnSource[]>([])
const workbank = ref<Workbank | null>(null)
const opportunities = ref<Opportunity[]>([])
const perSource = ref<Record<string, number>>({})
const sourceFilter = ref<string | null>(null)
const income = ref<IncomeLedger | null>(null)
const expandedOpp = ref<string | number | null>(null)
const expandedSource = ref<number | null>(null)
const nextAction = ref<NextAction | null>(null)
const guides = ref<Record<string, Guide>>({})
const guideLoading = ref<Record<string, boolean>>({})
const guideError = ref<Record<string, string>>({})
const loading = ref(false)
const error = ref<string | null>(null)

async function loadExplore() {
  loading.value = true
  error.value = null
  try {
    const [opp, src] = await Promise.all([
      api.get<OpportunitiesResponse>('/api/workspace/earn/opportunities', { limit: 50 }),
      api.get<{ sources?: EarnSource[] }>('/api/workspace/earn/sources'),
    ])
    opportunities.value = opp.opportunities ?? []
    perSource.value = opp.per_source ?? {}
    sources.value = src.sources ?? []
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'Error cargando Earn'
  } finally {
    loading.value = false
  }
}

async function loadWorkbank() {
  loading.value = true
  error.value = null
  try {
    const [wb, nba] = await Promise.all([
      api.get<Workbank>('/api/workspace/earn/workbank'),
      api.get<NextAction>('/api/workspace/earn/next-action').catch(() => null),
    ])
    workbank.value = wb
    nextAction.value = nba
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'Error cargando WorkBank'
  } finally {
    loading.value = false
  }
}

async function fetchGuide(itemId: string) {
  guideLoading.value = { ...guideLoading.value, [itemId]: true }
  guideError.value = { ...guideError.value, [itemId]: '' }
  try {
    const g = await api.get<Guide>(`/api/workspace/earn/workbank/${itemId}/guide`)
    guides.value = { ...guides.value, [itemId]: g }
  } catch (e) {
    guideError.value = {
      ...guideError.value,
      [itemId]: e instanceof Error ? e.message : 'Error cargando guía',
    }
  } finally {
    guideLoading.value = { ...guideLoading.value, [itemId]: false }
  }
}

async function toggleGuide(itemId: string) {
  if (guides.value[itemId]) {
    const { [itemId]: _removed, ...rest } = guides.value
    guides.value = rest
    return
  }
  await fetchGuide(itemId)
}

async function completeStep(itemId: string, stepId: string) {
  try {
    await api.post(`/api/workspace/earn/workbank/${itemId}/steps/${stepId}/complete`, {})
    await fetchGuide(itemId)
  } catch (e) {
    guideError.value = {
      ...guideError.value,
      [itemId]: e instanceof Error ? e.message : 'Error completando paso',
    }
  }
}

async function snoozeItem(itemId: string) {
  try {
    await api.post(`/api/workspace/earn/workbank/${itemId}/snooze`, { hours: 24 })
    await loadWorkbank()
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'Error posponiendo'
  }
}

interface DeliverResult {
  package_path?: string
  files?: string[]
  submission_url?: string
  guide_url?: string
  status?: string
  message?: string
  reason?: string
  success?: boolean
  error?: string
}

const deliverResults = ref<Record<string, DeliverResult>>({})
const deliverLoading = ref<Record<string, boolean>>({})

function deliverError(itemId: string, fallback: string) {
  return (e: unknown) => {
    deliverResults.value = {
      ...deliverResults.value,
      [itemId]: { error: e instanceof Error ? e.message : fallback },
    }
  }
}

async function prepareDelivery(itemId: string) {
  deliverLoading.value = { ...deliverLoading.value, [itemId]: true }
  try {
    const res = await api.post<DeliverResult>(`/direct-work/workbank/${itemId}/deliver/prepare`)
    deliverResults.value = { ...deliverResults.value, [itemId]: res }
  } catch (e) {
    deliverError(itemId, 'Error preparando entrega')(e)
  } finally {
    deliverLoading.value = { ...deliverLoading.value, [itemId]: false }
  }
}

async function approveDelivery(itemId: string) {
  if (!window.confirm('¿Confirmás que el trabajo ya fue enviado en la plataforma?')) return
  deliverLoading.value = { ...deliverLoading.value, [itemId]: true }
  try {
    const res = await api.post<DeliverResult>(`/direct-work/workbank/${itemId}/deliver/approve`)
    deliverResults.value = { ...deliverResults.value, [itemId]: res }
    await loadWorkbank()
  } catch (e) {
    deliverError(itemId, 'Error registrando entrega')(e)
  } finally {
    deliverLoading.value = { ...deliverLoading.value, [itemId]: false }
  }
}

async function autoSubmitDelivery(itemId: string) {
  if (
    !window.confirm(
      '¿Intentar envío autónomo? El Trust Engine decide si está permitido; si no, se mantiene manual.',
    )
  ) {
    return
  }
  deliverLoading.value = { ...deliverLoading.value, [itemId]: true }
  try {
    const res = await api.post<DeliverResult>(`/direct-work/workbank/${itemId}/auto-submit`)
    deliverResults.value = { ...deliverResults.value, [itemId]: res }
    await loadWorkbank()
  } catch (e) {
    deliverError(itemId, 'Error en auto-submit')(e)
  } finally {
    deliverLoading.value = { ...deliverLoading.value, [itemId]: false }
  }
}

async function dismissItem(itemId: string) {
  if (!window.confirm('¿Descartar esta oportunidad del WorkBank? (reversible via progress reset)')) return
  try {
    await api.post(`/api/workspace/earn/workbank/${itemId}/dismiss`, { reason: 'workspace' })
    await loadWorkbank()
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'Error descartando'
  }
}

async function loadIncome() {
  loading.value = true
  error.value = null
  try {
    income.value = await api.get<IncomeLedger>('/api/workspace/earn/income')
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'Error cargando ledger'
  } finally {
    loading.value = false
  }
}

const readyOnly = ref(false)
const wbSearch = ref('')
const wbStatusFilter = ref<string | null>(null)
const wbSort = ref<'reward' | 'status' | 'newest'>('reward')
const route = useRoute()
const router = useRouter()
const wbView = ref<'cards' | 'table'>(route.query.view === 'table' ? 'table' : 'cards')
watch(wbView, (v) => {
  if (route.query.view !== v) void router.replace({ query: { ...route.query, view: v } })
})

// States where no further prepare/deliver action applies (mirrors
// workbank.TERMINAL_ITEM_STATES — keep in sync).
const TERMINAL_STATUSES = new Set(['delivered', 'unpaid_evidence', 'expired', 'blocked'])
const isTerminal = (status?: string) => TERMINAL_STATUSES.has(status ?? '')
// Only a single claimable task is executable work. A program scope page is
// catalog, never a deliverable (mirrors workbank.is_executable_item).
const isExecutable = (i: { ready_to_deliver?: boolean; record_type?: string; status?: string }) =>
  i.ready_to_deliver === true && i.record_type === 'task' && !isTerminal(i.status)

const visibleWorkbankItems = computed(() => {
  let items = workbank.value?.items ?? []
  if (readyOnly.value) items = items.filter((i) => isExecutable(i))
  if (wbStatusFilter.value) items = items.filter((i) => i.status === wbStatusFilter.value)
  const q = wbSearch.value.trim().toLowerCase()
  if (q) {
    items = items.filter((i) =>
      [i.title, i.id, i.platform, i.category, i.status]
        .filter(Boolean)
        .some((v) => String(v).toLowerCase().includes(q)),
    )
  }
  const sorted = [...items]
  if (wbSort.value === 'reward') {
    sorted.sort((a, b) => (b.reward ?? -1) - (a.reward ?? -1))
  } else if (wbSort.value === 'newest') {
    sorted.sort((a, b) => String(b.created_at ?? '').localeCompare(String(a.created_at ?? '')))
  } else {
    sorted.sort((a, b) => String(a.status ?? '').localeCompare(String(b.status ?? '')))
  }
  return sorted
})

const oppSearch = ref('')
const oppStatusFilter = ref<string | null>(null)
const oppSort = ref<'reward' | 'newest' | 'title'>('reward')

const filteredOpportunities = computed(() => {
  let list = sourceFilter.value
    ? opportunities.value.filter((o) => o.source === sourceFilter.value)
    : opportunities.value
  if (oppStatusFilter.value) list = list.filter((o) => o.status === oppStatusFilter.value)
  const q = oppSearch.value.trim().toLowerCase()
  if (q) {
    list = list.filter((o) =>
      [o.title, o.id, o.source, o.platform, o.category, o.status]
        .filter(Boolean)
        .some((v) => String(v).toLowerCase().includes(q)),
    )
  }
  const sorted = [...list]
  if (oppSort.value === 'reward') {
    sorted.sort((a, b) => (b.reward ?? -1) - (a.reward ?? -1))
  } else if (oppSort.value === 'newest') {
    sorted.sort((a, b) => String(b.created_at ?? '').localeCompare(String(a.created_at ?? '')))
  } else {
    sorted.sort((a, b) => String(a.title ?? '').localeCompare(String(b.title ?? '')))
  }
  return sorted
})

const oppStatuses = computed(() =>
  [...new Set(opportunities.value.map((o) => o.status).filter(Boolean))].sort() as string[],
)

const wbStatuses = computed(() => Object.keys(workbank.value?.counts_by_status ?? {}).sort())

function selectTab(t: EarnTab) {
  tab.value = t
  if (t === 'explore') void loadExplore()
  if (t === 'workbank') void loadWorkbank()
  if (t === 'income') void loadIncome()
}

function loadForTab(t: EarnTab) {
  if (t === 'explore') void loadExplore()
  if (t === 'workbank') void loadWorkbank()
  if (t === 'sources') void loadExplore() // sources tab reuses explore's source list
  if (t === 'income') void loadIncome()
}

watch(
  () => props.fixedTab,
  (t) => {
    if (t && t !== tab.value) {
      tab.value = t
      loadForTab(t)
    }
  },
)

onMounted(() => loadForTab(tab.value))
</script>

<template>
  <div class="space-y-4">
    <div class="flex items-center gap-2">
      <template v-if="!fixedTab">
        <button
          v-for="t in (['explore', 'workbank', 'sources', 'income'] as const)"
          :key="t"
          class="rounded px-3 py-1.5 text-sm capitalize transition-colors"
          :class="tab === t ? 'bg-primary/20 text-foreground' : 'text-muted-foreground hover:bg-surface-hover'"
          @click="selectTab(t)"
        >
          {{ t === 'explore' ? 'Explorar' : t === 'workbank' ? 'WorkBank' : t === 'sources' ? 'Fuentes' : 'Ingresos' }}
        </button>
      </template>
      <span v-else class="text-sm font-semibold capitalize text-muted-foreground">
        {{ fixedTab === 'explore' ? 'Explorar' : fixedTab === 'workbank' ? 'Trabajo' : fixedTab === 'sources' ? 'Fuentes' : 'Dinero' }}
      </span>
      <span v-if="loading" class="ml-auto text-xs text-muted-foreground">Cargando…</span>
    </div>

    <p v-if="error" class="rounded bg-destructive/10 p-3 text-sm text-destructive">{{ error }}</p>

    <div v-if="tab === 'explore' && !loading">
      <div class="mb-3 flex flex-wrap items-center gap-2">
        <input
          v-model="oppSearch"
          type="search"
          placeholder="Buscar título, fuente, plataforma…"
          class="w-56 rounded border border-border bg-background px-2 py-1 text-sm"
        />
        <select
          v-model="oppStatusFilter"
          class="rounded border border-border bg-background px-2 py-1 text-sm"
        >
          <option :value="null">Todos los estados</option>
          <option v-for="s in oppStatuses" :key="s" :value="s">{{ s }}</option>
        </select>
        <select v-model="oppSort" class="rounded border border-border bg-background px-2 py-1 text-sm">
          <option value="reward">Mayor recompensa</option>
          <option value="newest">Más recientes</option>
          <option value="title">Título</option>
        </select>
        <span class="ml-auto text-xs text-muted-foreground">
          {{ filteredOpportunities.length }} de {{ opportunities.length }}
        </span>
      </div>
      <div v-if="Object.keys(perSource).length > 1" class="mb-3 flex flex-wrap gap-1">
        <button
          class="rounded px-2 py-0.5 text-xs transition-colors"
          :class="!sourceFilter ? 'bg-primary/20 text-foreground' : 'bg-surface-hover text-muted-foreground'"
          @click="sourceFilter = null"
        >
          Todas ({{ opportunities.length }})
        </button>
        <button
          v-for="(count, src) in perSource"
          :key="src"
          class="rounded px-2 py-0.5 text-xs transition-colors"
          :class="sourceFilter === src ? 'bg-primary/20 text-foreground' : 'bg-surface-hover text-muted-foreground'"
          @click="sourceFilter = sourceFilter === src ? null : String(src)"
        >
          {{ src }} ({{ count }})
        </button>
      </div>
      <p v-if="!filteredOpportunities.length" class="text-sm text-muted-foreground">
        Sin oportunidades{{ sourceFilter ? ` de ${sourceFilter}` : '' }}.
      </p>
      <ul v-else class="space-y-2">
        <li
          v-for="(o, i) in filteredOpportunities"
          :key="o.id ?? i"
          class="cursor-pointer rounded border border-border bg-surface p-3 transition-colors hover:border-primary/50"
          @click="expandedOpp = expandedOpp === (o.id ?? i) ? null : (o.id ?? i)"
        >
          <div class="flex items-center justify-between gap-2">
            <span class="text-sm font-medium">{{ o.title ?? o.id ?? 'Oportunidad' }}</span>
            <span v-if="o.reward != null" class="text-xs text-success">{{ o.reward }} {{ o.currency ?? '' }}</span>
          </div>
          <div class="mt-1 flex gap-2 text-xs text-muted-foreground">
            <span v-if="o.source">{{ o.source }}</span>
            <span v-if="o.platform">· {{ o.platform }}</span>
            <span v-if="o.status">· {{ o.status }}</span>
            <span v-if="o.category">· {{ o.category }}</span>
          </div>
          <div
            v-if="expandedOpp === (o.id ?? i)"
            class="mt-3 space-y-1 border-t border-border/60 pt-2 text-xs"
            @click.stop
          >
            <div v-if="o.created_at" class="text-muted-foreground">Detectada: {{ o.created_at }}</div>
            <div v-if="o.id" class="text-muted-foreground">ID: {{ o.id }}</div>
            <a
              v-if="o.url"
              :href="o.url"
              target="_blank"
              rel="noopener noreferrer"
              class="inline-block text-primary hover:underline"
            >
              Abrir en {{ o.platform ?? o.source ?? 'plataforma' }} ↗
            </a>
            <p v-else class="text-muted-foreground">Sin URL pública registrada.</p>
          </div>
        </li>
      </ul>
    </div>

    <div v-if="tab === 'workbank' && !loading && workbank" class="space-y-3">
      <div class="grid grid-cols-2 gap-2 sm:grid-cols-4">
        <div class="rounded border border-border bg-surface p-3 text-center">
          <div class="text-lg font-bold">{{ workbank.total ?? workbank.items?.length ?? 0 }}</div>
          <div class="text-xs text-muted-foreground">Items</div>
        </div>
        <div class="rounded border border-border bg-surface p-3 text-center">
          <div class="text-lg font-bold">
            {{ Object.keys(workbank.counts_by_status ?? {}).length }}
          </div>
          <div class="text-xs text-muted-foreground">Estados</div>
        </div>
        <div
          v-if="(workbank.pending_payout?.count ?? 0) > 0"
          class="rounded border border-warning/40 bg-warning/10 p-3 text-center"
        >
          <div class="text-lg font-bold text-warning">{{ workbank.pending_payout?.count }}</div>
          <div class="text-xs text-muted-foreground">Pendientes de cobro</div>
        </div>
      </div>

      <div
        v-if="(workbank.pending_payout?.count ?? 0) > 0"
        class="rounded-lg border border-warning/40 bg-warning/5 p-3"
      >
        <div class="text-sm font-semibold text-warning">
          Plata pendiente de cobro ({{ workbank.pending_payout?.count }})
        </div>
        <p class="mt-0.5 text-xs text-muted-foreground">
          Trabajo entregado con evidencia que la plataforma aún no pagó. Verificá el estado en cada plataforma.
        </p>
        <ul class="mt-2 space-y-1">
          <li
            v-for="p in workbank.pending_payout?.items ?? []"
            :key="p.id ?? p.title"
            class="flex items-center justify-between gap-2 text-xs"
          >
            <span class="truncate">{{ p.title ?? p.id }}</span>
            <span class="flex shrink-0 items-center gap-2">
              <span v-if="p.reward != null" class="text-success">{{ p.reward }} {{ p.currency ?? '' }}</span>
              <a
                v-if="p.url"
                :href="p.url"
                target="_blank"
                rel="noopener noreferrer"
                class="text-primary hover:underline"
              >
                ↗
              </a>
            </span>
          </li>
        </ul>
      </div>
      <div
        v-if="(workbank.quarantined?.count ?? 0) > 0"
        class="rounded-lg border border-border bg-surface/50 p-3"
      >
        <div class="text-sm font-semibold text-muted-foreground">
          {{ workbank.quarantined?.count }} registros en cuarentena
        </div>
        <p class="mt-0.5 text-xs text-muted-foreground">
          Excluidos de las vistas accionables por la auditoría de conversión
          (honeypots, repos muertos, recompensas no verificadas). Se conservan
          en el store con su evidencia.
        </p>
        <div class="mt-1 flex flex-wrap gap-1">
          <span
            v-for="(n, c) in workbank.quarantined?.by_class ?? {}"
            :key="c"
            class="rounded bg-destructive/10 px-2 py-0.5 text-xs text-destructive"
          >
            {{ c }}: {{ n }}
          </span>
        </div>
      </div>
      <div class="flex flex-wrap items-center gap-1">
        <span
          v-for="(count, status) in workbank.counts_by_status ?? {}"
          :key="status"
          class="rounded px-2 py-0.5 text-xs"
          :class="status === 'unpaid_evidence' ? 'bg-warning/20 text-warning' : 'bg-surface-hover text-muted-foreground'"
        >
          {{ status }}: {{ count }}
        </span>
        <button
          class="ml-auto rounded px-2 py-0.5 text-xs transition-colors"
          :class="readyOnly ? 'bg-success/20 text-success' : 'bg-surface-hover text-muted-foreground'"
          @click="readyOnly = !readyOnly"
        >
          Solo listos para entregar ({{ (workbank.items ?? []).filter((i) => isExecutable(i)).length }})
        </button>
      </div>
      <div v-if="workbank.persistence_error" class="rounded bg-destructive/10 p-3 text-sm text-destructive">
        Error de persistencia: {{ workbank.persistence_error }}
      </div>
      <div v-else-if="workbank.store_path" class="text-xs text-muted-foreground">
        Store: {{ workbank.store_path }}
        <span v-if="workbank.items_truncated">· lista truncada</span>
      </div>

      <div v-if="nextAction?.action" class="rounded-lg border border-primary/40 bg-primary/5 p-4">
        <div class="flex items-center justify-between gap-2">
          <h3 class="text-sm font-semibold text-primary">Próxima mejor acción</h3>
          <span v-if="nextAction.state" class="rounded bg-surface-hover px-2 py-0.5 text-xs text-muted-foreground">
            {{ nextAction.state }}
          </span>
        </div>
        <div class="mt-2 text-sm font-medium">{{ nextAction.action.title }}</div>
        <p v-if="nextAction.action.instruction" class="mt-1 text-xs text-muted-foreground">
          {{ nextAction.action.instruction }}
        </p>
        <div class="mt-2 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          <span v-if="nextAction.action.actor_label">Actor: {{ nextAction.action.actor_label }}</span>
          <span v-if="nextAction.action.platform">· {{ nextAction.action.platform }}</span>
          <span v-if="nextAction.action.reward_published != null" class="text-success">
            · recompensa anunciada: {{ nextAction.action.reward_published }}
          </span>
        </div>
        <p v-if="nextAction.action.reward_caveat" class="mt-1 text-xs text-muted-foreground/70">
          {{ nextAction.action.reward_caveat }}
        </p>
        <div class="mt-3 flex gap-2">
          <button
            v-if="nextAction.action.item_id"
            class="rounded bg-primary px-3 py-1 text-xs text-primary-foreground"
            @click="toggleGuide(nextAction.action.item_id)"
          >
            {{ guides[nextAction.action.item_id] ? 'Ocultar guía' : 'Ver guía' }}
          </button>
          <a
            v-if="nextAction.action.url"
            :href="nextAction.action.url"
            target="_blank"
            rel="noopener noreferrer"
            class="rounded bg-surface-hover px-3 py-1 text-xs hover:bg-surface"
          >
            Abrir plataforma ↗
          </a>
        </div>
        <div
          v-if="nextAction.action.item_id && guides[nextAction.action.item_id]"
          class="mt-3"
        >
          <GuidePanel
            :guide="guides[nextAction.action.item_id]"
            :loading="!!guideLoading[nextAction.action.item_id]"
            :error="guideError[nextAction.action.item_id]"
            @complete="completeStep(nextAction.action.item_id!, $event)"
          />
        </div>
      </div>
      <p v-else-if="nextAction?.reason" class="text-xs text-muted-foreground">{{ nextAction.reason }}</p>

      <div class="flex flex-wrap items-center gap-2">
        <input
          v-model="wbSearch"
          type="search"
          placeholder="Buscar trabajo…"
          class="w-52 rounded border border-border bg-background px-2 py-1 text-sm"
        />
        <select
          v-model="wbStatusFilter"
          class="rounded border border-border bg-background px-2 py-1 text-sm"
        >
          <option :value="null">Todos los estados</option>
          <option v-for="s in wbStatuses" :key="s" :value="s">{{ s }}</option>
        </select>
        <select v-model="wbSort" class="rounded border border-border bg-background px-2 py-1 text-sm">
          <option value="reward">Mayor recompensa</option>
          <option value="status">Estado</option>
          <option value="newest">Más recientes</option>
        </select>
        <div class="ml-auto flex rounded border border-border text-xs">
          <button
            class="px-2 py-1 transition-colors"
            :class="wbView === 'cards' ? 'bg-primary/20 text-foreground' : 'text-muted-foreground'"
            @click="wbView = 'cards'"
          >
            Tarjetas
          </button>
          <button
            class="px-2 py-1 transition-colors"
            :class="wbView === 'table' ? 'bg-primary/20 text-foreground' : 'text-muted-foreground'"
            @click="wbView = 'table'"
          >
            Tabla
          </button>
        </div>
        <span class="text-xs text-muted-foreground">
          {{ visibleWorkbankItems.length }} de {{ workbank.items?.length ?? 0 }}
        </span>
      </div>

      <table v-if="wbView === 'table'" class="w-full text-sm">
        <thead>
          <tr class="border-b border-border text-left text-xs text-muted-foreground">
            <th class="py-2 pr-3">Trabajo</th>
            <th class="py-2 pr-3">Estado</th>
            <th class="py-2 pr-3">Plataforma</th>
            <th class="py-2 pr-3">Categoría</th>
            <th class="py-2 text-right">Recompensa</th>
            <th class="py-2" />
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="(item, i) in visibleWorkbankItems"
            :key="item.id ?? i"
            class="border-b border-border/50"
          >
            <td class="max-w-[280px] truncate py-2 pr-3">{{ item.title ?? item.id ?? '—' }}</td>
            <td class="py-2 pr-3">
              <span
                class="rounded px-1.5 py-0.5 text-xs"
                :class="isTerminal(item.status) ? 'bg-surface-hover text-muted-foreground' : 'bg-primary/15 text-primary'"
              >
                {{ item.status }}
              </span>
            </td>
            <td class="py-2 pr-3 text-muted-foreground">{{ item.platform ?? '—' }}</td>
            <td class="py-2 pr-3 text-muted-foreground">{{ item.category ?? '—' }}</td>
            <td class="py-2 text-right font-medium text-success">
              {{ item.reward != null ? `${item.reward} ${item.currency ?? ''}` : '—' }}
            </td>
            <td class="py-2 text-right">
              <button
                class="rounded bg-surface-hover px-2 py-0.5 text-xs hover:bg-surface"
                @click="wbView = 'cards'; expandedOpp = item.id ?? `wb-${i}`"
              >
                Detalle
              </button>
            </td>
          </tr>
        </tbody>
      </table>

      <ul v-else-if="visibleWorkbankItems.length" class="space-y-2">
        <li
          v-for="(item, i) in visibleWorkbankItems"
          :key="item.id ?? i"
          class="cursor-pointer rounded border border-border bg-surface p-3 transition-colors hover:border-primary/50"
          @click="expandedOpp = expandedOpp === (item.id ?? `wb-${i}`) ? null : (item.id ?? `wb-${i}`)"
        >
          <div class="flex items-center justify-between gap-2">
            <span class="text-sm">{{ item.title ?? item.id ?? 'Item' }}</span>
            <span class="text-xs text-muted-foreground">{{ item.status }}</span>
          </div>
          <div class="mt-1 flex gap-2 text-xs text-muted-foreground">
            <span v-if="item.platform">{{ item.platform }}</span>
            <span v-if="item.category">· {{ item.category }}</span>
            <span v-if="item.ready_to_deliver && item.record_type === 'task'" class="text-success">· listo para entregar</span>
            <span v-else-if="item.record_type === 'program'" class="text-muted-foreground">· programa</span>
          </div>
          <div v-if="item.reward != null" class="mt-1 text-xs text-success">Recompensa: {{ item.reward }} {{ item.currency ?? '' }}</div>
          <div
            v-if="expandedOpp === (item.id ?? `wb-${i}`)"
            class="mt-3 space-y-2 border-t border-border/60 pt-2 text-xs"
            @click.stop
          >
            <div v-if="item.access_requirement" class="text-muted-foreground">
              Acceso: {{ item.access_requirement }}
            </div>
            <div v-if="item.deliverables?.length">
              <div class="font-medium text-muted-foreground">Deliverables:</div>
              <ul class="mt-1 list-inside list-disc space-y-0.5 text-muted-foreground">
                <li v-for="(d, j) in item.deliverables" :key="j">{{ d }}</li>
              </ul>
            </div>
            <div v-if="item.created_at" class="text-muted-foreground">Creado: {{ item.created_at }}</div>
            <a
              v-if="item.url"
              :href="item.url"
              target="_blank"
              rel="noopener noreferrer"
              class="inline-block text-primary hover:underline"
            >
              Abrir en {{ item.platform ?? 'plataforma' }} ↗
            </a>
            <div v-if="item.id" class="flex flex-wrap gap-2 pt-1">
              <button
                class="rounded bg-primary px-2 py-0.5 text-xs text-primary-foreground"
                @click="toggleGuide(item.id!)"
              >
                {{ guides[item.id] ? 'Ocultar guía' : 'Guía de ejecución' }}
              </button>
              <button
                class="rounded bg-surface-hover px-2 py-0.5 text-xs hover:bg-surface"
                @click="snoozeItem(item.id!)"
              >
                Posponer 24h
              </button>
              <template v-if="!isTerminal(item.status)">
                <button
                  class="rounded bg-surface-hover px-2 py-0.5 text-xs"
                  :disabled="!!deliverLoading[item.id]"
                  @click="prepareDelivery(item.id!)"
                >
                  {{ deliverLoading[item.id] ? 'Preparando…' : 'Preparar paquete' }}
                </button>
                <button
                  class="rounded bg-surface-hover px-2 py-0.5 text-xs"
                  :disabled="!!deliverLoading[item.id]"
                  @click="approveDelivery(item.id!)"
                >
                  Marcar entregado
                </button>
                <button
                  class="rounded bg-surface-hover px-2 py-0.5 text-xs"
                  :disabled="!!deliverLoading[item.id]"
                  title="Trust Engine decide si el envío autónomo está permitido"
                  @click="autoSubmitDelivery(item.id!)"
                >
                  Auto-submit
                </button>
              </template>
              <button
                class="rounded bg-surface-hover px-2 py-0.5 text-xs text-destructive hover:bg-surface"
                @click="dismissItem(item.id!)"
              >
                Descartar
              </button>
            </div>
            <p v-if="item.id && guideError[item.id]" class="text-destructive">{{ guideError[item.id] }}</p>
            <GuidePanel
              v-if="item.id && guides[item.id]"
              :guide="guides[item.id]"
              :loading="!!guideLoading[item.id]"
              :error="guideError[item.id]"
              @complete="completeStep(item.id!, $event)"
            />
            <div
              v-if="item.id && deliverResults[item.id]"
              class="rounded border border-border/60 bg-background p-2 text-xs"
            >
              <span v-if="deliverResults[item.id].error" class="text-destructive">
                {{ deliverResults[item.id].error }}
              </span>
              <template v-else>
                <div v-if="deliverResults[item.id].message" class="text-muted-foreground">
                  {{ deliverResults[item.id].message }}
                </div>
                <div v-if="deliverResults[item.id].reason" class="text-warning">
                  {{ deliverResults[item.id].reason }}
                </div>
                <div v-if="deliverResults[item.id].package_path" class="mt-1 break-all text-muted-foreground">
                  Paquete: {{ deliverResults[item.id].package_path }}
                </div>
                <div v-if="deliverResults[item.id].files?.length" class="mt-1 text-muted-foreground">
                  Archivos: {{ deliverResults[item.id].files?.join(', ') }}
                </div>
                <a
                  v-if="deliverResults[item.id].submission_url"
                  :href="deliverResults[item.id].submission_url"
                  target="_blank"
                  rel="noopener noreferrer"
                  class="mt-1 inline-block text-primary hover:underline"
                >
                  URL de submission ↗
                </a>
              </template>
            </div>
          </div>
        </li>
      </ul>
      <p v-else class="text-sm text-muted-foreground">
        {{ readyOnly ? 'Ningún item listo para entregar.' : 'WorkBank vacío.' }}
      </p>
    </div>

    <div v-if="tab === 'income' && !loading && income" class="space-y-4">
      <p v-if="income.workbank?.note" class="text-xs text-muted-foreground">{{ income.workbank.note }}</p>

      <div v-if="income.workbank?.reward_by_currency" class="flex flex-wrap gap-2">
        <span
          v-for="(total, cur) in income.workbank.reward_by_currency"
          :key="cur"
          class="rounded bg-surface-hover px-3 py-1 text-sm"
        >
          {{ total }} {{ cur }} <span class="text-xs text-muted-foreground">anunciado</span>
        </span>
      </div>

      <table v-if="income.workbank?.by_status && Object.keys(income.workbank.by_status).length" class="w-full text-sm">
        <thead>
          <tr class="border-b border-border text-left text-xs text-muted-foreground">
            <th class="py-2 pr-3">Estado</th>
            <th class="py-2 pr-3 text-right">Items</th>
            <th class="py-2 text-right">Recompensa anunciada</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(b, status) in income.workbank.by_status" :key="status" class="border-b border-border/50">
            <td class="py-2 pr-3">{{ status }}</td>
            <td class="py-2 pr-3 text-right">{{ b.count }}</td>
            <td class="py-2 text-right font-medium">{{ b.reward_total }}</td>
          </tr>
        </tbody>
      </table>
      <p v-else class="text-sm text-muted-foreground">WorkBank vacío — sin recompensas anunciadas.</p>

      <div v-if="income.revenue_pipeline" class="rounded border border-border bg-surface p-4">
        <h3 class="mb-2 text-sm font-semibold">Bug bounty — pipeline de revenue</h3>
        <pre class="max-h-56 overflow-auto text-xs text-muted-foreground">{{
          JSON.stringify(income.revenue_pipeline, null, 2)
        }}</pre>
      </div>

      <div v-if="income.errors?.length" class="rounded bg-warning/10 p-3 text-sm text-warning">
        <div class="font-medium">Errores parciales:</div>
        <ul class="mt-1 list-inside list-disc text-xs">
          <li v-for="(e, i) in income.errors" :key="i">{{ e }}</li>
        </ul>
      </div>
    </div>

    <div v-if="tab === 'sources' && !loading">
      <p v-if="!sources.length" class="text-sm text-muted-foreground">Sin fuentes registradas.</p>
      <table v-else class="w-full text-sm">
        <thead>
          <tr class="border-b border-border text-left text-xs text-muted-foreground">
            <th class="py-2 pr-3">Fuente</th>
            <th class="py-2 pr-3">Categoría</th>
            <th class="py-2 pr-3">Estado</th>
            <th class="py-2 pr-3">Origen</th>
            <th class="py-2">Última vez</th>
          </tr>
        </thead>
        <tbody>
          <template v-for="(s, i) in sources" :key="i">
            <tr
              class="border-b border-border/50"
              :class="s.origin === 'catalog' ? 'cursor-pointer hover:bg-surface-hover/50' : ''"
              @click="s.origin === 'catalog' ? (expandedSource = expandedSource === i ? null : i) : null"
            >
              <td class="py-2 pr-3 font-medium">
                <a
                  v-if="s.url"
                  :href="s.url"
                  target="_blank"
                  rel="noopener noreferrer"
                  class="text-primary hover:underline"
                  @click.stop
                >
                  {{ s.name }} ↗
                </a>
                <template v-else>{{ s.name }}</template>
                <span
                  v-if="s.argentina_ok"
                  class="ml-1 rounded bg-success/20 px-1 text-xs text-success"
                  title="Compatible con métodos de pago desde Argentina"
                >
                  AR
                </span>
                <span v-if="s.origin === 'catalog'" class="ml-1 text-xs text-muted-foreground">
                  {{ expandedSource === i ? '▾' : '▸' }}
                </span>
              </td>
              <td class="py-2 pr-3 text-muted-foreground">{{ s.category ?? '—' }}</td>
              <td class="py-2 pr-3">{{ s.status ?? '—' }}</td>
              <td class="py-2 pr-3 text-muted-foreground">{{ s.origin ?? '—' }}</td>
              <td class="py-2 text-muted-foreground">{{ s.last_seen ?? '—' }}</td>
            </tr>
            <tr v-if="expandedSource === i && s.origin === 'catalog'" class="border-b border-border/50 bg-surface-hover/30">
              <td colspan="5" class="px-3 py-3">
                <div class="grid gap-2 text-xs sm:grid-cols-2">
                  <div v-if="s.description" class="sm:col-span-2 text-muted-foreground">{{ s.description }}</div>
                  <div><span class="font-medium">Tipo:</span> {{ s.type || '—' }}</div>
                  <div><span class="font-medium">Aplicar:</span> {{ s.apply_method || '—' }}</div>
                  <div>
                    <span class="font-medium">Calidad:</span>
                    {{ s.quality_score != null ? s.quality_score.toFixed(2) : '—' }}
                  </div>
                  <div><span class="font-medium">Pago est.:</span> {{ s.estimated_payout_range || '—' }}</div>
                  <div>
                    <span class="font-medium">Idioma/región:</span> {{ s.language || '—' }} / {{ s.region || '—' }}
                  </div>
                  <div>
                    <span class="font-medium">Requisitos:</span>
                    cuenta{{ s.requires_account ? ' ✓' : '' }}
                    {{ s.requires_portfolio ? '· portfolio ✓' : '' }}
                    {{ s.requires_interview ? '· entrevista ✓' : '' }}
                    <template v-if="!s.requires_account && !s.requires_portfolio && !s.requires_interview">ninguno especial</template>
                  </div>
                  <div v-if="s.credential_kind"><span class="font-medium">Credencial:</span> {{ s.credential_kind }}</div>
                  <div v-if="s.tags?.length" class="flex flex-wrap gap-1 sm:col-span-2">
                    <span
                      v-for="t in s.tags"
                      :key="t"
                      class="rounded bg-surface-hover px-1.5 py-0.5 text-xs text-muted-foreground"
                    >
                      {{ t }}
                    </span>
                  </div>
                </div>
              </td>
            </tr>
          </template>
        </tbody>
      </table>
    </div>
  </div>
</template>
