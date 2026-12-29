<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { Activity, RefreshCw, ShieldCheck, TrendingUp } from '@lucide/vue'
import { api } from '@/lib/api'

type Bot = {
  id: string
  label: string
  state: string
  automated: boolean
  live_orders_enabled: boolean
  input_mode: string
}

type ProviderPolicy = {
  id: string
  mode: string
  public_data_read: boolean
  live_orders_enabled: boolean
  legal_review_required: boolean
  reason: string
}

type Scenario = {
  scenario_id: string
  created_at: string
  strategy: string
  mode: string
  result: Record<string, unknown>
}

type LimitlessMarket = {
  slug: string
  title: string
  status?: string
  volume?: string
  liquidity?: string
  url: string
}

type LimitlessSnapshot = {
  snapshot_id?: string
  market_slug: string
  captured_at: string
  source_timestamp_status: string
  source_freshness: string
  yes_asks: Array<{ price: string; size: string }>
  yes_bids: Array<{ price: string; size: string }>
  no_asks: Array<{ price: string; size: string }>
  no_bids: Array<{ price: string; size: string }>
  raw_response_sha256: string
}

type LabStatus = {
  mode: string
  live_order_enabled: boolean
  funds_transfer_enabled: boolean
  withdraw_enabled: boolean
  default_paper_budget_usd: string
  max_paper_capital_usd: string
  connected_market_data_providers: string[]
  automated_bots_running: number
  bots: Bot[]
  providers: ProviderPolicy[]
  limitless_read_only: {
    enabled: boolean
    mode: string
    legal_review_approved: boolean
    permission_mode: string
    public_data_read_enabled: boolean
    live_orders_enabled: false
    reason: string
  }
  disclaimer: string
}

const loading = ref(true)
const submitting = ref(false)
const error = ref('')
const status = ref<LabStatus | null>(null)
const scenarios = ref<Scenario[]>([])
const limitlessMarkets = ref<LimitlessMarket[]>([])
const limitlessSnapshots = ref<LimitlessSnapshot[]>([])
const capturedBook = ref<LimitlessSnapshot | null>(null)
const completeBookOverride = ref<{
  snapshot_id: string
  market_id: string
  captured_at: string
  source_provider: 'limitless'
  source_timestamp_status: string
  source_freshness: 'UNKNOWN'
} | null>(null)
const limitlessLoading = ref(false)
const capturingSlug = ref('')
const limitlessError = ref('')
const activeStrategy = ref<'complete-set' | 'market-making'>('complete-set')
const latestResult = ref<Record<string, unknown> | null>(null)

const completeForm = reactive({
  market_id: 'manual-market-snapshot',
  captured_at: '',
  requested_quantity: '1',
  budget_usd: '2.00',
  yes_price: '0.45',
  yes_size: '10',
  no_price: '0.45',
  no_size: '10',
  yes_fill_ratio: '1',
  no_fill_ratio: '1',
  fee_rate_bps: '100',
  gas_usd: '0.01',
})

const makerForm = reactive({
  market_id: 'manual-maker-snapshot',
  captured_at: '',
  filled_notional_usd: '2.00',
  round_trip_spread_bps: '30',
  total_fee_bps: '5',
  rebate_bps: '0',
  adverse_selection_bps: '15',
  gas_usd: '0',
})

const bots = computed(() => status.value?.bots ?? [])
const providers = computed(() => status.value?.providers ?? [])

async function refresh() {
  loading.value = true
  error.value = ''
  try {
    const [statusResponse, historyResponse, snapshotResponse] = await Promise.all([
      api.get<{ success: boolean; [key: string]: unknown }>('/prediction-intelligence/status'),
      api.get<{ success: boolean; scenarios: Scenario[] }>('/prediction-intelligence/scenarios?limit=25'),
      api.get<{ success: boolean; snapshots: LimitlessSnapshot[] }>('/prediction-intelligence/providers/limitless/snapshots?limit=25'),
    ])
    status.value = statusResponse as unknown as LabStatus
    scenarios.value = historyResponse.scenarios ?? []
    limitlessSnapshots.value = snapshotResponse.snapshots ?? []
  } catch (e: unknown) {
    error.value = e instanceof Error ? e.message : 'No se pudo cargar Prediction Bot Lab'
  } finally {
    loading.value = false
  }
}

async function runCompleteSet() {
  submitting.value = true
  error.value = ''
  latestResult.value = null
  try {
    const book = completeBookOverride.value
    const response = await api.post<{ success: boolean; scenario: Scenario }>(
      '/prediction-intelligence/simulate/complete-set',
      {
        market_id: book?.market_id ?? completeForm.market_id,
        captured_at: book?.captured_at ?? toUtcTimestamp(completeForm.captured_at),
        requested_quantity: completeForm.requested_quantity,
        budget_usd: completeForm.budget_usd,
        snapshot_id: book?.snapshot_id ?? null,
        yes_asks: book ? [] : [{ price: completeForm.yes_price, size: completeForm.yes_size }],
        no_asks: book ? [] : [{ price: completeForm.no_price, size: completeForm.no_size }],
        yes_fill_ratio: completeForm.yes_fill_ratio,
        no_fill_ratio: completeForm.no_fill_ratio,
        fee_rate_bps: completeForm.fee_rate_bps,
        gas_usd: completeForm.gas_usd,
        source_provider: book?.source_provider ?? 'manual_snapshot',
        source_timestamp_status: book?.source_timestamp_status ?? 'USER_SUPPLIED_TIMESTAMP',
        source_freshness: book?.source_freshness ?? 'UNKNOWN',
      },
    )
    latestResult.value = response.scenario.result
    await refresh()
  } catch (e: unknown) {
    error.value = e instanceof Error ? e.message : 'No se pudo calcular el escenario'
  } finally {
    submitting.value = false
  }
}

async function runMarketMaking() {
  submitting.value = true
  error.value = ''
  latestResult.value = null
  try {
    const response = await api.post<{ success: boolean; scenario: Scenario }>(
      '/prediction-intelligence/simulate/market-making',
      {
        market_id: makerForm.market_id,
        captured_at: toUtcTimestamp(makerForm.captured_at),
        filled_notional_usd: makerForm.filled_notional_usd,
        round_trip_spread_bps: makerForm.round_trip_spread_bps,
        total_fee_bps: makerForm.total_fee_bps,
        rebate_bps: makerForm.rebate_bps,
        adverse_selection_bps: makerForm.adverse_selection_bps,
        gas_usd: makerForm.gas_usd,
        evidence_kind: 'ASSUMPTION',
        evidence_reference: '',
      },
    )
    latestResult.value = response.scenario.result
    await refresh()
  } catch (e: unknown) {
    error.value = e instanceof Error ? e.message : 'No se pudo calcular el escenario'
  } finally {
    submitting.value = false
  }
}

function resultValue(key: string): string {
  const value = latestResult.value?.[key]
  return value === undefined || value === null ? '—' : String(value)
}

function formatDate(value: string): string {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString()
}

function toUtcTimestamp(value: string): string {
  const date = new Date(value)
  if (!value || Number.isNaN(date.getTime())) {
    throw new Error('Ingresá la fecha y hora real del snapshot del libro de órdenes.')
  }
  return date.toISOString()
}

async function loadLimitlessMarkets() {
  limitlessError.value = ''
  capturedBook.value = null
  if (!status.value?.limitless_read_only?.enabled) {
    limitlessError.value = status.value?.limitless_read_only?.reason || 'Limitless permanece bloqueado.'
    return
  }
  limitlessLoading.value = true
  try {
    const response = await api.get<{ success: boolean; markets: LimitlessMarket[] }>(
      '/prediction-intelligence/providers/limitless/markets?limit=10&page=1',
    )
    limitlessMarkets.value = response.markets ?? []
  } catch (e: unknown) {
    limitlessError.value = e instanceof Error ? e.message : 'No se pudieron consultar los mercados CLOB.'
  } finally {
    limitlessLoading.value = false
  }
}

function inspectSavedSnapshot(snapshot: LimitlessSnapshot) {
  capturedBook.value = snapshot
}

function loadSnapshotIntoCompleteSet(snapshot: LimitlessSnapshot) {
  limitlessError.value = ''
  if (!snapshot.snapshot_id) {
    limitlessError.value = 'Esta captura antigua no tiene un identificador local seguro. Capturá el libro nuevamente antes de simular.'
    return
  }
  if (!snapshot.yes_asks.length || !snapshot.no_asks.length) {
    limitlessError.value = 'El snapshot no tiene profundidad ask para ambas piernas; no se puede simular.'
    return
  }

  const capturedAt = new Date(snapshot.captured_at)
  if (Number.isNaN(capturedAt.getTime())) {
    limitlessError.value = 'La captura no contiene una fecha local válida.'
    return
  }

  const localDate = new Date(capturedAt.getTime() - capturedAt.getTimezoneOffset() * 60_000)
  completeForm.market_id = `limitless:${snapshot.market_slug}`
  completeForm.captured_at = localDate.toISOString().slice(0, 16)
  completeForm.yes_price = snapshot.yes_asks[0].price
  completeForm.yes_size = snapshot.yes_asks[0].size
  completeForm.no_price = snapshot.no_asks[0].price
  completeForm.no_size = snapshot.no_asks[0].size

  completeBookOverride.value = {
    snapshot_id: snapshot.snapshot_id,
    market_id: `limitless:${snapshot.market_slug}`,
    captured_at: snapshot.captured_at,
    source_provider: 'limitless',
    source_timestamp_status: snapshot.source_timestamp_status,
    source_freshness: 'UNKNOWN',
  }
  activeStrategy.value = 'complete-set'
  latestResult.value = null
}

function unlinkCompleteSetSnapshot() {
  completeBookOverride.value = null
}

async function captureLimitlessBook(slug: string) {
  limitlessError.value = ''
  capturingSlug.value = slug
  capturedBook.value = null
  try {
    const response = await api.post<{ success: boolean; snapshot: LimitlessSnapshot }>(
      `/prediction-intelligence/providers/limitless/capture/${encodeURIComponent(slug)}`,
      {},
    )
    capturedBook.value = response.snapshot
    const history = await api.get<{ success: boolean; snapshots: LimitlessSnapshot[] }>(
      '/prediction-intelligence/providers/limitless/snapshots?limit=25',
    )
    limitlessSnapshots.value = history.snapshots ?? []
  } catch (e: unknown) {
    limitlessError.value = e instanceof Error ? e.message : 'No se pudo guardar el snapshot del libro.'
  } finally {
    capturingSlug.value = ''
  }
}

onMounted(refresh)
</script>

<template>
  <main class="mx-auto max-w-7xl space-y-6 px-4 py-6">
    <header class="flex flex-wrap items-start justify-between gap-4">
      <div>
        <div class="mb-2 flex items-center gap-2 text-sm text-muted-foreground">
          <Activity class="h-4 w-4" />
          <span>OWNEX / Investment Hub / Prediction Intelligence</span>
        </div>
        <h1 class="text-2xl font-semibold tracking-tight text-white">Prediction Bot Lab</h1>
        <p class="mt-1 max-w-3xl text-sm text-muted-foreground">
          Laboratorio de dos estrategias: arbitraje de conjuntos completos y market making.
          En esta fase solo calcula escenarios; no conecta cuentas ni envía órdenes.
        </p>
      </div>
      <button
        class="inline-flex items-center gap-2 rounded-lg border border-white/10 px-3 py-2 text-sm text-white hover:bg-white/5 disabled:opacity-50"
        :disabled="loading"
        @click="refresh"
      >
        <RefreshCw class="h-4 w-4" :class="{ 'animate-spin': loading }" />
        Actualizar
      </button>
    </header>

    <section class="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
      <div class="rounded-xl border border-white/10 bg-white/[0.03] p-4">
        <p class="text-xs uppercase tracking-wide text-muted-foreground">Modo</p>
        <p class="mt-2 text-lg font-semibold text-white">{{ status?.mode ?? '—' }}</p>
        <p class="mt-1 text-xs text-muted-foreground">Solo simulación</p>
      </div>
      <div class="rounded-xl border border-white/10 bg-white/[0.03] p-4">
        <p class="text-xs uppercase tracking-wide text-muted-foreground">Presupuesto virtual inicial</p>
        <p class="mt-2 text-lg font-semibold text-white">USD {{ status?.default_paper_budget_usd ?? '2.00' }}</p>
        <p class="mt-1 text-xs text-muted-foreground">No representa fondos reales</p>
      </div>
      <div class="rounded-xl border border-white/10 bg-white/[0.03] p-4">
        <p class="text-xs uppercase tracking-wide text-muted-foreground">Límite por escenario</p>
        <p class="mt-2 text-lg font-semibold text-white">USD {{ status?.max_paper_capital_usd ?? '5.00' }}</p>
        <p class="mt-1 text-xs text-muted-foreground">Límite de simulación</p>
      </div>
      <div class="rounded-xl border border-white/10 bg-white/[0.03] p-4">
        <p class="text-xs uppercase tracking-wide text-muted-foreground">Bots automáticos activos</p>
        <p class="mt-2 text-lg font-semibold text-white">{{ status?.automated_bots_running ?? 0 }}</p>
        <p class="mt-1 text-xs text-muted-foreground">Aún no hay scheduler de bots</p>
      </div>
    </section>

    <div v-if="error" class="rounded-lg border border-red-500/30 bg-red-500/10 p-3 text-sm text-red-200">
      {{ error }}
    </div>

    <section class="grid gap-3 md:grid-cols-2">
      <article v-for="bot in bots" :key="bot.id" class="rounded-xl border border-white/10 bg-white/[0.02] p-4">
        <div class="flex items-center justify-between gap-3">
          <h2 class="font-medium text-white">{{ bot.label }}</h2>
          <span class="rounded bg-white/10 px-2 py-1 text-[10px] text-muted-foreground">{{ bot.state }}</span>
        </div>
        <p class="mt-2 text-xs text-muted-foreground">Entrada: {{ bot.input_mode }}</p>
        <div class="mt-3 flex flex-wrap gap-3 text-xs text-muted-foreground">
          <span>Automático: <strong class="text-white">{{ bot.automated ? 'sí' : 'no' }}</strong></span>
          <span>Órdenes reales: <strong class="text-white">{{ bot.live_orders_enabled ? 'sí' : 'no' }}</strong></span>
        </div>
      </article>
    </section>

    <section class="rounded-xl border border-emerald-500/20 bg-emerald-500/[0.04] p-4">
      <div class="flex items-center gap-2 text-emerald-300">
        <ShieldCheck class="h-4 w-4" />
        <h2 class="font-medium">Restricciones activas</h2>
      </div>
      <div class="mt-3 grid gap-2 text-sm text-muted-foreground sm:grid-cols-3">
        <p>Órdenes reales: <strong class="text-white">{{ status?.live_order_enabled ? 'habilitadas' : 'bloqueadas' }}</strong></p>
        <p>Transferencias: <strong class="text-white">{{ status?.funds_transfer_enabled ? 'habilitadas' : 'bloqueadas' }}</strong></p>
        <p>Retiros: <strong class="text-white">{{ status?.withdraw_enabled ? 'habilitados' : 'bloqueados' }}</strong></p>
      </div>
      <p class="mt-3 text-xs text-muted-foreground">{{ status?.disclaimer }}</p>
    </section>

    <section class="space-y-4">
      <div class="flex flex-wrap gap-2 border-b border-white/10 pb-3">
        <button
          class="rounded-lg px-4 py-2 text-sm"
          :class="activeStrategy === 'complete-set' ? 'bg-white/10 text-white' : 'text-muted-foreground hover:bg-white/5'"
          @click="activeStrategy = 'complete-set'; latestResult = null"
        >
          <TrendingUp class="mr-1 inline h-4 w-4" />
          Complete-Set Arbitrage
        </button>
        <button
          class="rounded-lg px-4 py-2 text-sm"
          :class="activeStrategy === 'market-making' ? 'bg-white/10 text-white' : 'text-muted-foreground hover:bg-white/5'"
          @click="activeStrategy = 'market-making'; latestResult = null"
        >
          <Activity class="mr-1 inline h-4 w-4" />
          Market Making
        </button>
      </div>

      <div v-if="activeStrategy === 'complete-set'" class="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(280px,0.8fr)]">
        <form class="rounded-xl border border-white/10 bg-white/[0.02] p-4" @submit.prevent="runCompleteSet">
          <h2 class="font-semibold text-white">Simular arbitraje YES + NO</h2>
          <p class="mt-1 text-sm text-muted-foreground">Introduce un snapshot observado. Los ratios de fill son hipótesis separadas para cada pierna.</p>
          <div v-if="completeBookOverride" class="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-white/10 bg-black/20 p-3">
            <div>
              <p class="text-sm font-medium text-white">Libro Limitless cargado · profundidad completa</p>
              <p class="mt-1 text-xs text-amber-200">Origen: UNKNOWN · costos no verificados · recepción local, no frescura del libro.</p>
            </div>
            <button type="button" class="rounded-lg border border-white/10 px-3 py-2 text-xs text-white" @click="unlinkCompleteSetSnapshot">
              Desvincular y editar manualmente
            </button>
          </div>
          <div class="mt-4 grid gap-3 sm:grid-cols-2">
            <label class="space-y-1 text-xs text-muted-foreground sm:col-span-2">
              ID / referencia del mercado
              <input v-model="completeForm.market_id" :disabled="!!completeBookOverride" required maxlength="160" class="w-full rounded-lg border border-white/10 bg-black/20 px-3 py-2 text-sm text-white" />
            </label>
            <label class="space-y-1 text-xs text-muted-foreground sm:col-span-2">
              Fecha y hora real del snapshot (hora local)
              <input v-model="completeForm.captured_at" :disabled="!!completeBookOverride" type="datetime-local" required class="w-full rounded-lg border border-white/10 bg-black/20 px-3 py-2 text-sm text-white" />
            </label>
            <label class="space-y-1 text-xs text-muted-foreground">
              YES ask (0–1)
              <input v-model="completeForm.yes_price" :disabled="!!completeBookOverride" type="number" min="0.000001" max="0.999999" step="0.000001" required class="w-full rounded-lg border border-white/10 bg-black/20 px-3 py-2 text-sm text-white" />
            </label>
            <label class="space-y-1 text-xs text-muted-foreground">
              YES size
              <input v-model="completeForm.yes_size" :disabled="!!completeBookOverride" type="number" min="0.000001" step="0.000001" required class="w-full rounded-lg border border-white/10 bg-black/20 px-3 py-2 text-sm text-white" />
            </label>
            <label class="space-y-1 text-xs text-muted-foreground">
              NO ask (0–1)
              <input v-model="completeForm.no_price" :disabled="!!completeBookOverride" type="number" min="0.000001" max="0.999999" step="0.000001" required class="w-full rounded-lg border border-white/10 bg-black/20 px-3 py-2 text-sm text-white" />
            </label>
            <label class="space-y-1 text-xs text-muted-foreground">
              NO size
              <input v-model="completeForm.no_size" :disabled="!!completeBookOverride" type="number" min="0.000001" step="0.000001" required class="w-full rounded-lg border border-white/10 bg-black/20 px-3 py-2 text-sm text-white" />
            </label>
            <label class="space-y-1 text-xs text-muted-foreground">
              Cantidad deseada (sets)
              <input v-model="completeForm.requested_quantity" type="number" min="0.000001" step="0.000001" required class="w-full rounded-lg border border-white/10 bg-black/20 px-3 py-2 text-sm text-white" />
            </label>
            <label class="space-y-1 text-xs text-muted-foreground">
              Presupuesto virtual (máx. USD 5)
              <input v-model="completeForm.budget_usd" type="number" min="0.01" max="5" step="0.01" required class="w-full rounded-lg border border-white/10 bg-black/20 px-3 py-2 text-sm text-white" />
            </label>
            <label class="space-y-1 text-xs text-muted-foreground">
              Ratio de fill YES (0–1)
              <input v-model="completeForm.yes_fill_ratio" type="number" min="0" max="1" step="0.01" required class="w-full rounded-lg border border-white/10 bg-black/20 px-3 py-2 text-sm text-white" />
            </label>
            <label class="space-y-1 text-xs text-muted-foreground">
              Ratio de fill NO (0–1)
              <input v-model="completeForm.no_fill_ratio" type="number" min="0" max="1" step="0.01" required class="w-full rounded-lg border border-white/10 bg-black/20 px-3 py-2 text-sm text-white" />
            </label>
            <label class="space-y-1 text-xs text-muted-foreground">
              Fees (basis points)
              <input v-model="completeForm.fee_rate_bps" type="number" min="0" max="5000" step="0.01" required class="w-full rounded-lg border border-white/10 bg-black/20 px-3 py-2 text-sm text-white" />
            </label>
            <label class="space-y-1 text-xs text-muted-foreground">
              Gas estimado (USD)
              <input v-model="completeForm.gas_usd" type="number" min="0" max="5" step="0.0001" required class="w-full rounded-lg border border-white/10 bg-black/20 px-3 py-2 text-sm text-white" />
            </label>
          </div>
          <p class="mt-4 text-xs text-muted-foreground">Las comisiones y el gas quedan como no verificados en esta fase. El resultado no puede aprobarse como edge de backtest hasta conectar una fuente verificadora.</p>
          <button :disabled="submitting" class="mt-5 rounded-lg bg-white px-4 py-2 text-sm font-semibold text-black disabled:opacity-50">
            {{ submitting ? 'Calculando…' : 'Calcular escenario paper' }}
          </button>
        </form>

        <aside class="rounded-xl border border-white/10 bg-white/[0.02] p-4">
          <h3 class="font-semibold text-white">Qué comprueba</h3>
          <ul class="mt-3 space-y-2 text-sm text-muted-foreground">
            <li>Consume profundidad ask por separado para YES y NO.</li>
            <li>Modela fills independientes; no asume atomicidad entre piernas.</li>
            <li>Aplica fees y gas al coste total.</li>
            <li>El inventario no cubierto recibe valor cero en el cálculo neto.</li>
            <li>Solo los sets completos reciben el payout asumido de USD 1.</li>
          </ul>
          <p class="mt-4 text-xs text-muted-foreground">Un resultado positivo no implica que exista una plataforma legalmente disponible ni que los fills simulados puedan ejecutarse.</p>
        </aside>
      </div>

      <div v-else class="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(280px,0.8fr)]">
        <form class="rounded-xl border border-white/10 bg-white/[0.02] p-4" @submit.prevent="runMarketMaking">
          <h2 class="font-semibold text-white">Estimar economía de market making</h2>
          <p class="mt-1 text-sm text-muted-foreground">Esta primera versión trabaja con hipótesis manuales y las marca como ASSUMPTION_ONLY.</p>
          <div class="mt-4 grid gap-3 sm:grid-cols-2">
            <label class="space-y-1 text-xs text-muted-foreground sm:col-span-2">
              ID / referencia del mercado
              <input v-model="makerForm.market_id" required maxlength="160" class="w-full rounded-lg border border-white/10 bg-black/20 px-3 py-2 text-sm text-white" />
            </label>
            <label class="space-y-1 text-xs text-muted-foreground sm:col-span-2">
              Fecha y hora real del snapshot (hora local)
              <input v-model="makerForm.captured_at" type="datetime-local" required class="w-full rounded-lg border border-white/10 bg-black/20 px-3 py-2 text-sm text-white" />
            </label>
            <label class="space-y-1 text-xs text-muted-foreground">
              Notional paper (USD, máx. 5)
              <input v-model="makerForm.filled_notional_usd" type="number" min="0.01" max="5" step="0.01" required class="w-full rounded-lg border border-white/10 bg-black/20 px-3 py-2 text-sm text-white" />
            </label>
            <label class="space-y-1 text-xs text-muted-foreground">
              Spread capturado (bps)
              <input v-model="makerForm.round_trip_spread_bps" type="number" min="0" max="5000" step="0.1" required class="w-full rounded-lg border border-white/10 bg-black/20 px-3 py-2 text-sm text-white" />
            </label>
            <label class="space-y-1 text-xs text-muted-foreground">
              Fees totales (bps)
              <input v-model="makerForm.total_fee_bps" type="number" min="0" max="5000" step="0.1" required class="w-full rounded-lg border border-white/10 bg-black/20 px-3 py-2 text-sm text-white" />
            </label>
            <label class="space-y-1 text-xs text-muted-foreground">
              Rebates (bps)
              <input v-model="makerForm.rebate_bps" type="number" min="0" max="5000" step="0.1" required class="w-full rounded-lg border border-white/10 bg-black/20 px-3 py-2 text-sm text-white" />
            </label>
            <label class="space-y-1 text-xs text-muted-foreground">
              Adverse selection (bps)
              <input v-model="makerForm.adverse_selection_bps" type="number" min="0" max="5000" step="0.1" required class="w-full rounded-lg border border-white/10 bg-black/20 px-3 py-2 text-sm text-white" />
            </label>
            <label class="space-y-1 text-xs text-muted-foreground">
              Gas / costes extra (USD)
              <input v-model="makerForm.gas_usd" type="number" min="0" max="5" step="0.0001" required class="w-full rounded-lg border border-white/10 bg-black/20 px-3 py-2 text-sm text-white" />
            </label>
          </div>
          <button :disabled="submitting" class="mt-5 rounded-lg bg-white px-4 py-2 text-sm font-semibold text-black disabled:opacity-50">
            {{ submitting ? 'Calculando…' : 'Calcular estimación' }}
          </button>
        </form>

        <aside class="rounded-xl border border-white/10 bg-white/[0.02] p-4">
          <h3 class="font-semibold text-white">Qué comprueba</h3>
          <ul class="mt-3 space-y-2 text-sm text-muted-foreground">
            <li>Spread bruto capturado por los fills introducidos.</li>
            <li>Fees, rebates, adverse selection y gas/costes.</li>
            <li>Resultado neto del escenario, sin anualizar.</li>
            <li>Las hipótesis no se consideran datos observados ni rendimiento histórico.</li>
          </ul>
          <p class="mt-4 text-xs text-muted-foreground">No hay integración de colas, probability-of-fill ni proveedor de datos en vivo en esta versión.</p>
        </aside>
      </div>
    </section>

    <section v-if="latestResult" class="rounded-xl border border-white/10 bg-white/[0.03] p-4">
      <h2 class="font-semibold text-white">Resultado de la simulación</h2>
      <div class="mt-3 flex flex-wrap items-center gap-2">
        <span class="rounded-full bg-white/10 px-3 py-1 text-xs font-medium text-white">{{ resultValue('status') }}</span>
        <span class="text-xs text-muted-foreground">PAPER ONLY · Sin órdenes reales</span>
      </div>
      <div class="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <div v-for="field in (activeStrategy === 'complete-set'
          ? ['total_cash_outlay_usd', 'matched_complete_sets', 'unhedged_quantity', 'net_if_complete_sets_redeem_usd']
          : ['filled_notional_usd', 'gross_spread_capture_usd', 'fees_usd', 'net_paper_pnl_usd'])"
          :key="field" class="rounded-lg bg-black/20 p-3">
          <p class="text-xs text-muted-foreground">{{ field.replaceAll('_', ' ') }}</p>
          <p class="mt-1 font-semibold text-white">{{ resultValue(field) }}</p>
        </div>
      </div>
      <p class="mt-3 text-sm text-muted-foreground">{{ resultValue('note') }}</p>
    </section>

    <section class="rounded-xl border border-white/10 bg-white/[0.02] p-4">
      <div class="mb-3 flex items-center justify-between gap-3">
        <div>
          <h2 class="font-semibold text-white">Registro de escenarios</h2>
          <p class="text-xs text-muted-foreground">Persistencia local separada del ledger financiero.</p>
        </div>
        <span class="text-xs text-muted-foreground">{{ scenarios.length }} registros</span>
      </div>
      <div v-if="scenarios.length === 0" class="py-6 text-center text-sm text-muted-foreground">
        Todavía no hay escenarios guardados.
      </div>
      <div v-else class="divide-y divide-white/10">
        <div v-for="scenario in scenarios" :key="scenario.scenario_id" class="flex flex-wrap items-center justify-between gap-3 py-3">
          <div>
            <p class="text-sm font-medium text-white">{{ scenario.strategy.replaceAll('_', ' ') }}</p>
            <p class="text-xs text-muted-foreground">{{ formatDate(scenario.created_at) }}</p>
          </div>
          <span class="rounded-full bg-white/10 px-2 py-1 text-xs text-muted-foreground">
            {{ String(scenario.result.status ?? 'PAPER_ONLY') }}
          </span>
        </div>
      </div>
    </section>

    <section class="rounded-xl border border-white/10 bg-white/[0.02] p-4">
      <h2 class="font-semibold text-white">Política de proveedores</h2>
      <p class="mt-1 text-xs text-muted-foreground">Un proveedor no aparece conectado por figurar en este catálogo.</p>
      <div class="mt-3 grid gap-2 md:grid-cols-2">
        <div v-for="provider in providers" :key="provider.id" class="rounded-lg border border-white/10 p-3">
          <div class="flex items-center justify-between gap-2">
            <p class="text-sm font-medium text-white">{{ provider.id }}</p>
            <span class="rounded bg-white/10 px-2 py-1 text-[10px] text-muted-foreground">{{ provider.mode }}</span>
          </div>
          <p class="mt-2 text-xs text-muted-foreground">{{ provider.reason }}</p>
        </div>
      </div>
    </section>

    <section class="space-y-4 rounded-xl border border-white/10 bg-white/[0.02] p-4">
      <div class="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 class="font-semibold text-white">Limitless · datos CLOB de solo lectura</h2>
          <p class="mt-1 max-w-3xl text-xs text-muted-foreground">
            Conector preparado, bloqueado por defecto. Necesita revisión legal argentina y permiso READ_ONLY/PUBLIC_DATA_READ.
            No conecta wallets ni permite órdenes, transferencias o retiros.
          </p>
        </div>
        <span class="rounded-full bg-white/10 px-3 py-1 text-xs text-muted-foreground">
          {{ status?.limitless_read_only?.mode ?? 'READ_ONLY_PENDING_REVIEW' }}
        </span>
      </div>
      <p class="text-sm text-muted-foreground">{{ status?.limitless_read_only?.reason }}</p>
      <div class="flex flex-wrap items-center gap-2">
        <button
          :disabled="!status?.limitless_read_only?.enabled || limitlessLoading"
          class="rounded-lg border border-white/10 px-3 py-2 text-sm text-white disabled:cursor-not-allowed disabled:opacity-40"
          @click="loadLimitlessMarkets"
        >
          {{ limitlessLoading ? 'Consultando…' : 'Consultar mercados CLOB' }}
        </button>
        <span class="text-xs text-muted-foreground">Permiso de lectura: {{ status?.limitless_read_only?.public_data_read_enabled ? 'habilitado' : 'bloqueado' }}</span>
      </div>
      <div v-if="limitlessError" class="rounded-lg border border-amber-500/20 bg-amber-500/5 p-3 text-sm text-amber-200">
        {{ limitlessError }}
      </div>
      <div v-if="limitlessMarkets.length" class="space-y-2">
        <article v-for="market in limitlessMarkets" :key="market.slug" class="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-white/10 p-3">
          <div class="min-w-0">
            <p class="text-sm font-medium text-white">{{ market.title }}</p>
            <p class="mt-1 break-all text-xs text-muted-foreground">{{ market.slug }} · {{ market.status || 'Estado no informado' }}</p>
            <p class="mt-1 text-xs text-muted-foreground">Volumen: {{ market.volume ?? '—' }} · Liquidez: {{ market.liquidity ?? '—' }}</p>
          </div>
          <button
            :disabled="!status?.limitless_read_only?.enabled || !!capturingSlug"
            class="rounded-lg border border-white/10 px-3 py-2 text-xs text-white disabled:opacity-40"
            @click="captureLimitlessBook(market.slug)"
          >
            {{ capturingSlug === market.slug ? 'Capturando…' : 'Capturar libro' }}
          </button>
        </article>
      </div>
      <div v-if="limitlessSnapshots.length" class="space-y-2">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <p class="text-sm font-medium text-white">Historial local de capturas</p>
          <span class="text-xs text-muted-foreground">{{ limitlessSnapshots.length }} snapshots</span>
        </div>
        <article
          v-for="snapshot in limitlessSnapshots"
          :key="snapshot.raw_response_sha256 + snapshot.captured_at"
          class="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-white/10 p-3"
        >
          <div class="min-w-0">
            <p class="text-sm font-medium text-white">{{ snapshot.market_slug }}</p>
            <p class="mt-1 text-xs text-muted-foreground">{{ formatDate(snapshot.captured_at) }} · origen: {{ snapshot.source_freshness }}</p>
            <p class="mt-1 break-all font-mono text-[10px] text-muted-foreground">{{ snapshot.raw_response_sha256 }}</p>
          </div>
          <div class="flex flex-wrap gap-2">
            <button
              class="rounded-lg border border-white/10 px-3 py-2 text-xs text-white"
              @click="inspectSavedSnapshot(snapshot)"
            >
              Ver snapshot
            </button>
            <button
              class="rounded-lg border border-white/10 px-3 py-2 text-xs text-white"
              :disabled="!snapshot.snapshot_id"
              @click="loadSnapshotIntoCompleteSet(snapshot)"
            >
              Usar en Complete-Set
            </button>
          </div>
        </article>
      </div>
      <p v-else class="text-xs text-muted-foreground">
        No hay capturas guardadas. El historial se lee desde el almacenamiento local de OWNEX y no consulta el proveedor.
      </p>
      <div v-if="capturedBook" class="rounded-lg border border-white/10 bg-black/20 p-3">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <p class="text-sm font-medium text-white">Snapshot guardado: {{ capturedBook.market_slug }}</p>
          <span class="rounded bg-white/10 px-2 py-1 text-[10px] text-muted-foreground">READ ONLY</span>
        </div>
        <p class="mt-1 text-xs text-muted-foreground">Capturado localmente: {{ formatDate(capturedBook.captured_at) }}</p>
        <p class="mt-1 text-xs text-amber-200">Frescura del origen: {{ capturedBook.source_freshness }} · {{ capturedBook.source_timestamp_status }}</p>
        <div class="mt-3 grid gap-2 sm:grid-cols-2">
          <div class="rounded bg-white/[0.03] p-2">
            <p class="text-xs text-muted-foreground">YES asks / NO asks</p>
            <p class="mt-1 text-sm text-white">{{ capturedBook.yes_asks.length }} / {{ capturedBook.no_asks.length }} niveles</p>
          </div>
          <div class="rounded bg-white/[0.03] p-2">
            <p class="text-xs text-muted-foreground">SHA-256 del raw snapshot</p>
            <p class="mt-1 break-all font-mono text-[10px] text-white">{{ capturedBook.raw_response_sha256 }}</p>
          </div>
        </div>
        <div class="mt-3 flex flex-wrap gap-2">
          <button class="rounded-lg bg-white px-3 py-2 text-xs font-semibold text-black" @click="loadSnapshotIntoCompleteSet(capturedBook)">
            Cargar libro completo en Complete-Set
          </button>
          <button class="rounded-lg border border-white/10 px-3 py-2 text-xs text-white" @click="inspectSavedSnapshot(capturedBook)">
            Mantener en vista
          </button>
        </div>
        <p class="mt-2 text-xs text-muted-foreground">El API no informa timestamp del libro. La hora mostrada es la recepción local y no certifica la antigüedad de la cotización.</p>
      </div>
    </section>

    <p class="text-xs leading-relaxed text-muted-foreground">
      El presupuesto de USD 2–5 es exclusivamente un límite de escenario virtual. No es capital depositado,
      una recomendación de inversión, una rentabilidad esperada ni una promesa de multiplicación. No conectes
      una wallet para esta fase: no existe un flujo de órdenes reales en este módulo.
    </p>
  </main>
</template>
