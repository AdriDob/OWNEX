<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'

import { api } from '@/lib/api'

interface Budget {
  category?: string
  allocated?: string | number
  spent?: string | number
  remaining?: string | number
  period?: string
  utilization_pct?: number
  [key: string]: unknown
}

interface Transaction {
  id?: string
  date?: string
  amount?: string | number
  currency?: string
  type?: string
  category?: string
  description?: string
  source?: string
}

interface LedgerEntry {
  id?: string
  event?: string
  amount?: number
  currency?: string
  description?: string
  source?: string
  platform?: string
  timestamp?: string
  reconciled?: boolean
}

interface Freedom {
  monthly_target?: string
  current_monthly_avg?: string
  recurring_income?: string
  active_income_systems?: number
  emergency_fund_months?: number
  progress_pct?: number
  months_to_target?: number
}

interface CapitalSnapshot {
  patrimonio_total?: number
  liquidez?: { disponible?: number; congelado?: number; pendiente?: number }
  canonical_pending_usd?: number
  data_trust?: { level?: string; reasons?: string[]; quarantined_entries?: number; quarantined_amount?: number }
  objetivo_libertad?: { meta_usd?: number; progreso?: number; restante?: number }
  ingresos_mes?: {
    total_mes?: number
    por_plataforma?: Record<string, number>
    por_tipo?: Record<string, number>
  }
  real_balance?: number
}

interface ManageSummary {
  capital?: CapitalSnapshot
  budgets?: Budget[]
  transaction_count?: number
  freedom?: Freedom
  errors?: string[]
}

interface RiskFactor {
  name?: string
  score?: number
  description?: string
  weight?: number
}

interface CapitalData {
  snapshot?: CapitalSnapshot
  runway?: {
    monthly_burn?: number
    available_cash?: number
    runway_months?: number | null
    runway_days?: number
    status?: string
    expected_monthly_income?: number
  }
  risk?: {
    score?: number
    level?: string
    factors?: Record<string, RiskFactor>
    recommendations?: string[]
  }
  allocation?: {
    primary_recommendation?: {
      action?: string
      priority?: string
      rationale?: string
      amount?: number
      confidence?: number
    }
    recommendations?: { action?: string; priority?: string; rationale?: string; amount?: number }[]
    total_allocated?: number
    remaining_cash?: number
    rationale?: string
  }
  forecast?: {
    horizons?: Record<string, { p10?: number; p50?: number; p90?: number; assumptions?: string }>
    methodology?: string
  }
  diversification?: {
    total_sources?: number
    top_source_pct?: number
    top_3_pct?: number
    hhi?: number
    by_source?: Record<string, { amount?: number; pct?: number; platform?: string }>
    recommendations?: { action?: string; priority?: string; rationale?: string }[]
  }
  errors?: string[]
}

interface KycRecord {
  id?: number
  platform?: string
  platform_name?: string
  status?: string
  kyc_level?: string
  documents_required?: string[]
}

interface DocumentItem {
  id?: number
  name?: string
  description?: string
  category?: string
  is_required?: boolean
  is_completed?: boolean
  completed_at?: string | null
}

interface TaxNote {
  id?: number
  country?: string
  title?: string
  description?: string
  category?: string
  platforms?: string[]
}

interface FinancialHub {
  kyc?: {
    summary?: {
      total?: number
      completed?: number
      in_progress?: number
      not_started?: number
      failed?: number
      progress_pct?: number
    }
    records?: KycRecord[]
  }
  documents?: {
    summary?: { total?: number; completed?: number; pending?: number; progress_pct?: number }
    items?: DocumentItem[]
  }
  tax?: { notes?: TaxNote[] }
  verification?: {
    progress?: { overall_progress_pct?: number; completed_items?: number; total_items?: number }
    pending?: {
      type?: string
      platform?: string
      platform_name?: string
      status?: string
      description?: string
    }[]
  }
  errors?: string[]
}

type ManageTab = 'resumen' | 'capital' | 'transacciones' | 'presupuestos' | 'financiero'

const props = defineProps<{ fixedTab?: ManageTab }>()

const TABS: { key: ManageTab; label: string }[] = [
  { key: 'resumen', label: 'Resumen' },
  { key: 'capital', label: 'Capital' },
  { key: 'transacciones', label: 'Ledger' },
  { key: 'presupuestos', label: 'Presupuesto' },
  { key: 'financiero', label: 'Financiero' },
]

const EXPENSE_CATEGORIES = [
  'housing',
  'food',
  'transport',
  'utilities',
  'healthcare',
  'education',
  'technology',
  'productivity',
  'business',
  'entertainment',
  'subscriptions',
  'taxes',
  'insurance',
  'savings',
  'investments',
  'other',
]

const tab = ref<ManageTab>(props.fixedTab ?? 'resumen')
const summary = ref<ManageSummary | null>(null)
const capital = ref<CapitalData | null>(null)
const ledger = ref<LedgerEntry[]>([])
const transactions = ref<Transaction[]>([])
const budgets = ref<Budget[]>([])
const hub = ref<FinancialHub | null>(null)

const loading = ref(false)
const error = ref<string | null>(null)

const form = ref({ category: 'technology', allocated: '', period: 'monthly' })
const savingBudget = ref(false)
const budgetMessage = ref<string | null>(null)

const docBusy = ref<number | null>(null)

const budgetTotal = computed(() =>
  budgets.value.reduce((acc, b) => acc + Number(b.allocated ?? 0), 0),
)
const budgetSpent = computed(() =>
  budgets.value.reduce((acc, b) => acc + Number(b.spent ?? 0), 0),
)

function money(v?: number | string | null): string {
  if (v === null || v === undefined || v === '') return '—'
  const n = Number(v)
  if (Number.isNaN(n)) return String(v)
  return n.toLocaleString('es-AR', { maximumFractionDigits: 2 })
}

function fmtDate(iso?: string | null): string {
  if (!iso) return '—'
  return iso.slice(0, 10)
}

function setError(e: unknown, fallback: string) {
  error.value = e instanceof Error ? e.message : fallback
}

async function loadSummary() {
  loading.value = true
  error.value = null
  try {
    const s = await api.get<ManageSummary>('/api/workspace/manage/summary')
    summary.value = s
    budgets.value = s.budgets ?? []
  } catch (e) {
    setError(e, 'Error cargando resumen de Manage')
  } finally {
    loading.value = false
  }
}

async function loadCapital() {
  loading.value = true
  error.value = null
  try {
    capital.value = await api.get<CapitalData>('/api/workspace/manage/capital')
  } catch (e) {
    setError(e, 'Error cargando capital')
  } finally {
    loading.value = false
  }
}

async function loadLedger() {
  loading.value = true
  error.value = null
  try {
    const [l, t] = await Promise.all([
      api.get<{ entries?: LedgerEntry[] }>('/api/workspace/manage/ledger', { limit: 100 }),
      api.get<{ transactions?: Transaction[] }>('/api/workspace/manage/transactions', { limit: 100 }),
    ])
    ledger.value = l.entries ?? []
    transactions.value = t.transactions ?? []
  } catch (e) {
    setError(e, 'Error cargando ledger')
  } finally {
    loading.value = false
  }
}

async function loadBudgets() {
  loading.value = true
  error.value = null
  try {
    const [b, s] = await Promise.all([
      api.get<{ budgets?: Budget[] }>('/api/workspace/manage/budgets'),
      api.get<ManageSummary>('/api/workspace/manage/summary'),
    ])
    budgets.value = b.budgets ?? []
    summary.value = s
  } catch (e) {
    setError(e, 'Error cargando presupuestos')
  } finally {
    loading.value = false
  }
}

async function loadHub() {
  loading.value = true
  error.value = null
  try {
    hub.value = await api.get<FinancialHub>('/api/workspace/manage/financial-hub')
  } catch (e) {
    setError(e, 'Error cargando hub financiero')
  } finally {
    loading.value = false
  }
}

function loadTab(t: ManageTab) {
  if (t === 'resumen') void loadSummary()
  else if (t === 'capital') void loadCapital()
  else if (t === 'transacciones') void loadLedger()
  else if (t === 'presupuestos') void loadBudgets()
  else void loadHub()
}

function selectTab(t: ManageTab) {
  tab.value = t
  loadTab(t)
}

async function createBudget() {
  savingBudget.value = true
  budgetMessage.value = null
  error.value = null
  try {
    const res = await api.post<{ budget?: Budget }>('/api/workspace/manage/budgets', {
      category: form.value.category,
      allocated: form.value.allocated,
      period: form.value.period,
    })
    budgetMessage.value = `Presupuesto guardado: ${res.budget?.category ?? form.value.category}`
    form.value.allocated = ''
    await loadBudgets()
  } catch (e) {
    setError(e, 'No se pudo guardar el presupuesto')
  } finally {
    savingBudget.value = false
  }
}

async function toggleDocument(doc: DocumentItem) {
  if (doc.id === undefined) return
  docBusy.value = doc.id
  error.value = null
  try {
    const action = doc.is_completed ? 'incomplete' : 'complete'
    await api.post(`/api/workspace/manage/financial-hub/documents/${doc.id}/${action}`)
    await loadHub()
  } catch (e) {
    setError(e, 'No se pudo actualizar el documento')
  } finally {
    docBusy.value = null
  }
}

watch(
  () => props.fixedTab,
  (t) => {
    if (t && t !== tab.value) selectTab(t)
  },
)

onMounted(() => selectTab(tab.value))
</script>

<template>
  <div class="space-y-5">
    <div class="flex items-center justify-between">
      <div>
        <h2 class="text-lg font-semibold">Manage</h2>
        <p class="text-xs text-muted-foreground">
          Capital, ledger canónico, presupuestos y documentación financiera. Los datos no verificados se muestran como tales.
        </p>
      </div>
      <div class="flex items-center gap-2">
        <span v-if="loading" class="text-xs text-muted-foreground">Cargando…</span>
        <button class="rounded bg-surface-hover px-3 py-1 text-sm" :disabled="loading" @click="loadTab(tab)">
          Actualizar
        </button>
      </div>
    </div>

    <div class="flex flex-wrap items-center gap-2">
      <template v-if="!fixedTab">
        <button
          v-for="t in TABS"
          :key="t.key"
          class="rounded px-3 py-1.5 text-sm transition-colors"
          :class="tab === t.key ? 'bg-primary/20 text-foreground' : 'text-muted-foreground hover:bg-surface-hover'"
          @click="selectTab(t.key)"
        >
          {{ t.label }}
        </button>
      </template>
      <span v-else class="text-sm font-semibold text-muted-foreground">
        {{ TABS.find((t) => t.key === fixedTab)?.label ?? fixedTab }}
      </span>
    </div>

    <p v-if="error" class="rounded bg-destructive/10 p-3 text-sm text-destructive">{{ error }}</p>

    <!-- RESUMEN -->
    <div v-if="tab === 'resumen' && summary" class="space-y-4">
      <div v-if="summary.errors?.length" class="rounded bg-warning/10 p-3 text-sm text-warning">
        <div class="font-medium">Fuentes con error (datos parciales):</div>
        <ul class="mt-1 list-inside list-disc text-xs">
          <li v-for="(e, i) in summary.errors" :key="i">{{ e }}</li>
        </ul>
      </div>

      <div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <div class="rounded border border-border bg-surface p-4">
          <div class="text-xs text-muted-foreground">Patrimonio total</div>
          <div class="mt-1 text-xl font-bold">${{ money(summary.capital?.patrimonio_total) }}</div>
        </div>
        <div class="rounded border border-border bg-surface p-4">
          <div class="text-xs text-muted-foreground">Liquidez disponible</div>
          <div class="mt-1 text-xl font-bold">${{ money(summary.capital?.liquidez?.disponible) }}</div>
        </div>
        <div class="rounded border border-border bg-surface p-4">
          <div class="text-xs text-muted-foreground">Ingresos del mes</div>
          <div class="mt-1 text-xl font-bold text-success">${{ money(summary.capital?.ingresos_mes?.total_mes) }}</div>
          <div class="mt-1 text-xs text-muted-foreground">
            {{
              Object.entries(summary.capital?.ingresos_mes?.por_plataforma ?? {})
                .map(([k, v]) => `${k}: $${money(v)}`)
                .join(' · ') || 'Sin movimientos este mes'
            }}
          </div>
        </div>
        <div class="rounded border border-border bg-surface p-4">
          <div class="text-xs text-muted-foreground">Transacciones</div>
          <div class="mt-1 text-xl font-bold">{{ summary.transaction_count ?? 0 }}</div>
        </div>
      </div>

      <div
        v-if="summary.capital?.data_trust?.level"
        class="rounded border p-4"
        :class="
          summary.capital.data_trust.level === 'FINANCIAL_DATA_UNTRUSTED'
            ? 'border-warning/50 bg-warning/10'
            : 'border-border bg-surface'
        "
      >
        <div class="flex items-center justify-between">
          <h3 class="text-sm font-semibold">Confianza de los datos</h3>
          <span class="text-xs font-medium">{{ summary.capital.data_trust.level }}</span>
        </div>
        <ul v-if="summary.capital.data_trust.reasons?.length" class="mt-2 list-inside list-disc text-xs text-muted-foreground">
          <li v-for="(r, i) in summary.capital.data_trust.reasons" :key="i">{{ r }}</li>
        </ul>
        <p class="mt-2 text-xs text-muted-foreground">
          Cuarentena: {{ summary.capital.data_trust.quarantined_entries ?? 0 }} entradas ·
          ${{ money(summary.capital.data_trust.quarantined_amount) }}
        </p>
      </div>

      <div class="grid gap-4 lg:grid-cols-2">
        <div class="rounded border border-border bg-surface p-4">
          <h3 class="mb-2 text-sm font-semibold">Libertad financiera</h3>
          <template v-if="summary.freedom">
            <dl class="space-y-1.5 text-sm">
              <div class="flex justify-between">
                <dt class="text-muted-foreground">Objetivo mensual</dt>
                <dd class="font-medium">${{ money(summary.freedom.monthly_target) }}</dd>
              </div>
              <div class="flex justify-between">
                <dt class="text-muted-foreground">Promedio actual</dt>
                <dd class="font-medium">${{ money(summary.freedom.current_monthly_avg) }}</dd>
              </div>
              <div class="flex justify-between">
                <dt class="text-muted-foreground">Ingreso recurrente</dt>
                <dd class="font-medium">${{ money(summary.freedom.recurring_income) }}</dd>
              </div>
              <div class="flex justify-between">
                <dt class="text-muted-foreground">Sistemas de ingreso activos</dt>
                <dd class="font-medium">{{ summary.freedom.active_income_systems ?? 0 }}</dd>
              </div>
              <div class="flex justify-between">
                <dt class="text-muted-foreground">Fondo de emergencia</dt>
                <dd class="font-medium">{{ summary.freedom.emergency_fund_months ?? 0 }} meses</dd>
              </div>
            </dl>
            <div class="mt-3">
              <div class="mb-1 flex justify-between text-xs text-muted-foreground">
                <span>Progreso hacia la meta</span>
                <span>{{ summary.freedom.progress_pct ?? 0 }}%</span>
              </div>
              <div class="h-2 overflow-hidden rounded bg-surface-hover">
                <div
                  class="h-full rounded bg-primary transition-all"
                  :style="{ width: `${Math.min(100, summary.freedom.progress_pct ?? 0)}%` }"
                />
              </div>
            </div>
          </template>
          <p v-else class="text-sm text-muted-foreground">Sin datos de freedom progress.</p>
        </div>

        <div class="rounded border border-border bg-surface p-4">
          <h3 class="mb-2 text-sm font-semibold">Objetivo de libertad</h3>
          <dl class="space-y-1.5 text-sm">
            <div class="flex justify-between">
              <dt class="text-muted-foreground">Meta</dt>
              <dd class="font-medium">${{ money(summary.capital?.objetivo_libertad?.meta_usd) }}</dd>
            </div>
            <div class="flex justify-between">
              <dt class="text-muted-foreground">Progreso</dt>
              <dd class="font-medium">{{ summary.capital?.objetivo_libertad?.progreso ?? 0 }}%</dd>
            </div>
            <div class="flex justify-between">
              <dt class="text-muted-foreground">Restante</dt>
              <dd class="font-medium">${{ money(summary.capital?.objetivo_libertad?.restante) }}</dd>
            </div>
            <div class="flex justify-between">
              <dt class="text-muted-foreground">Pendiente canónico</dt>
              <dd class="font-medium">${{ money(summary.capital?.canonical_pending_usd) }}</dd>
            </div>
          </dl>
          <p class="mt-3 text-xs text-muted-foreground">
            El capital solo cuenta cuando está verificado por el ledger canónico.
          </p>
        </div>
      </div>
    </div>

    <!-- CAPITAL -->
    <div v-if="tab === 'capital' && capital" class="space-y-4">
      <div v-if="capital.errors?.length" class="rounded bg-warning/10 p-3 text-sm text-warning">
        <div class="font-medium">Motores con error (datos parciales):</div>
        <ul class="mt-1 list-inside list-disc text-xs">
          <li v-for="(e, i) in capital.errors" :key="i">{{ e }}</li>
        </ul>
      </div>

      <div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <div class="rounded border border-border bg-surface p-4">
          <div class="text-xs text-muted-foreground">Runway</div>
          <div class="mt-1 text-xl font-bold">
            {{ capital.runway?.runway_months === null || capital.runway?.runway_months === undefined ? '∞' : capital.runway.runway_months }}
            <span class="text-sm font-normal text-muted-foreground">meses</span>
          </div>
          <div class="mt-1 text-xs" :class="capital.runway?.status === 'healthy' ? 'text-success' : 'text-warning'">
            {{ capital.runway?.status ?? '—' }}
          </div>
        </div>
        <div class="rounded border border-border bg-surface p-4">
          <div class="text-xs text-muted-foreground">Riesgo</div>
          <div class="mt-1 text-xl font-bold">{{ capital.risk?.score ?? '—' }}</div>
          <div class="mt-1 text-xs text-muted-foreground">{{ capital.risk?.level ?? '—' }}</div>
        </div>
        <div class="rounded border border-border bg-surface p-4">
          <div class="text-xs text-muted-foreground">Burn mensual</div>
          <div class="mt-1 text-xl font-bold">${{ money(capital.runway?.monthly_burn) }}</div>
        </div>
        <div class="rounded border border-border bg-surface p-4">
          <div class="text-xs text-muted-foreground">Asignado por el motor</div>
          <div class="mt-1 text-xl font-bold">${{ money(capital.allocation?.total_allocated) }}</div>
          <div class="mt-1 text-xs text-muted-foreground">Restante: ${{ money(capital.allocation?.remaining_cash) }}</div>
        </div>
      </div>

      <div class="grid gap-4 lg:grid-cols-2">
        <div class="rounded border border-border bg-surface p-4">
          <h3 class="mb-2 text-sm font-semibold">Factores de riesgo</h3>
          <div v-if="capital.risk?.factors" class="space-y-2">
            <div v-for="(f, key) in capital.risk.factors" :key="key" class="text-sm">
              <div class="flex justify-between">
                <span class="text-muted-foreground">{{ f.name ?? key }}</span>
                <span class="font-medium">{{ f.score ?? 0 }}</span>
              </div>
              <div class="text-xs text-muted-foreground">{{ f.description ?? '' }}</div>
            </div>
          </div>
          <p v-else class="text-sm text-muted-foreground">Sin datos de riesgo.</p>
          <ul v-if="capital.risk?.recommendations?.length" class="mt-3 list-inside list-disc text-xs text-warning">
            <li v-for="(r, i) in capital.risk.recommendations" :key="i">{{ r }}</li>
          </ul>
        </div>

        <div class="rounded border border-border bg-surface p-4">
          <h3 class="mb-2 text-sm font-semibold">Asignación recomendada</h3>
          <template v-if="capital.allocation?.primary_recommendation">
            <div class="text-sm font-medium">{{ capital.allocation.primary_recommendation.action }}</div>
            <p class="mt-1 text-xs text-muted-foreground">
              {{ capital.allocation.primary_recommendation.rationale }}
            </p>
            <dl class="mt-2 space-y-1 text-sm">
              <div class="flex justify-between">
                <dt class="text-muted-foreground">Monto</dt>
                <dd class="font-medium">${{ money(capital.allocation.primary_recommendation.amount) }}</dd>
              </div>
              <div class="flex justify-between">
                <dt class="text-muted-foreground">Prioridad</dt>
                <dd class="font-medium">{{ capital.allocation.primary_recommendation.priority ?? '—' }}</dd>
              </div>
              <div class="flex justify-between">
                <dt class="text-muted-foreground">Confianza</dt>
                <dd class="font-medium">{{ capital.allocation.primary_recommendation.confidence ?? '—' }}</dd>
              </div>
            </dl>
          </template>
          <p v-else class="text-sm text-muted-foreground">Sin recomendaciones de asignación.</p>
        </div>
      </div>

      <div class="grid gap-4 lg:grid-cols-2">
        <div class="rounded border border-border bg-surface p-4">
          <h3 class="mb-2 text-sm font-semibold">Pronóstico (Monte Carlo)</h3>
          <table v-if="capital.forecast?.horizons" class="w-full text-sm">
            <thead>
              <tr class="border-b border-border text-left text-xs text-muted-foreground">
                <th class="py-2 pr-3">Horizonte</th>
                <th class="py-2 text-right">P10</th>
                <th class="py-2 text-right">P50</th>
                <th class="py-2 text-right">P90</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="(h, key) in capital.forecast.horizons"
                :key="key"
                class="border-b border-border/50"
              >
                <td class="py-2 pr-3 text-muted-foreground">{{ key }}</td>
                <td class="py-2 text-right">${{ money(h.p10) }}</td>
                <td class="py-2 text-right font-medium">${{ money(h.p50) }}</td>
                <td class="py-2 text-right">${{ money(h.p90) }}</td>
              </tr>
            </tbody>
          </table>
          <p v-else class="text-sm text-muted-foreground">Sin pronóstico disponible.</p>
        </div>

        <div class="rounded border border-border bg-surface p-4">
          <h3 class="mb-2 text-sm font-semibold">Diversificación de ingresos</h3>
          <template v-if="capital.diversification">
            <dl class="space-y-1.5 text-sm">
              <div class="flex justify-between">
                <dt class="text-muted-foreground">Fuentes</dt>
                <dd class="font-medium">{{ capital.diversification.total_sources ?? 0 }}</dd>
              </div>
              <div class="flex justify-between">
                <dt class="text-muted-foreground">Fuente principal</dt>
                <dd class="font-medium">{{ capital.diversification.top_source_pct ?? 0 }}%</dd>
              </div>
              <div class="flex justify-between">
                <dt class="text-muted-foreground">Top 3</dt>
                <dd class="font-medium">{{ capital.diversification.top_3_pct ?? 0 }}%</dd>
              </div>
              <div class="flex justify-between">
                <dt class="text-muted-foreground">HHI</dt>
                <dd class="font-medium">{{ capital.diversification.hhi ?? 0 }}</dd>
              </div>
            </dl>
            <ul
              v-if="capital.diversification.recommendations?.length"
              class="mt-3 list-inside list-disc text-xs text-muted-foreground"
            >
              <li v-for="(r, i) in capital.diversification.recommendations" :key="i">
                {{ r.action }}
              </li>
            </ul>
          </template>
          <p v-else class="text-sm text-muted-foreground">Sin datos de diversificación.</p>
        </div>
      </div>
    </div>

    <!-- LEDGER -->
    <div v-if="tab === 'transacciones'" class="space-y-5">
      <div class="space-y-2">
        <h3 class="text-sm font-semibold">
          Ledger canónico
          <span class="text-xs font-normal text-muted-foreground">({{ ledger.length }})</span>
        </h3>
        <p class="text-xs text-muted-foreground">
          Fuente de verdad del capital: eventos de payout, retiros y conciliaciones.
        </p>
        <p v-if="!ledger.length" class="text-sm text-muted-foreground">Sin entradas en el ledger.</p>
        <table v-else class="w-full text-sm">
          <thead>
            <tr class="border-b border-border text-left text-xs text-muted-foreground">
              <th class="py-2 pr-3">Fecha</th>
              <th class="py-2 pr-3">Evento</th>
              <th class="py-2 pr-3">Descripción</th>
              <th class="py-2 pr-3">Fuente</th>
              <th class="py-2 pr-3">Conciliado</th>
              <th class="py-2 text-right">Monto</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="e in ledger" :key="e.id" class="border-b border-border/50">
              <td class="py-2 pr-3 text-muted-foreground">{{ fmtDate(e.timestamp) }}</td>
              <td class="py-2 pr-3">{{ e.event ?? '—' }}</td>
              <td class="py-2 pr-3 text-muted-foreground">{{ e.description ?? '—' }}</td>
              <td class="py-2 pr-3 text-muted-foreground">{{ e.source ?? e.platform ?? '—' }}</td>
              <td class="py-2 pr-3">
                <span :class="e.reconciled ? 'text-success' : 'text-warning'">
                  {{ e.reconciled ? 'sí' : 'no' }}
                </span>
              </td>
              <td class="py-2 text-right font-medium">
                {{ money(e.amount) }} {{ e.currency ?? 'USD' }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <div class="space-y-2">
        <h3 class="text-sm font-semibold">
          Transacciones de finanzas
          <span class="text-xs font-normal text-muted-foreground">({{ transactions.length }})</span>
        </h3>
        <p v-if="!transactions.length" class="text-sm text-muted-foreground">Sin transacciones.</p>
        <table v-else class="w-full text-sm">
          <thead>
            <tr class="border-b border-border text-left text-xs text-muted-foreground">
              <th class="py-2 pr-3">Fecha</th>
              <th class="py-2 pr-3">Descripción</th>
              <th class="py-2 pr-3">Categoría</th>
              <th class="py-2 pr-3">Fuente</th>
              <th class="py-2 text-right">Monto</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="t in transactions" :key="t.id" class="border-b border-border/50">
              <td class="py-2 pr-3 text-muted-foreground">{{ fmtDate(t.date) }}</td>
              <td class="py-2 pr-3">{{ t.description || '—' }}</td>
              <td class="py-2 pr-3 text-muted-foreground">{{ t.category || '—' }}</td>
              <td class="py-2 pr-3 text-muted-foreground">{{ t.source || '—' }}</td>
              <td
                class="py-2 text-right font-medium"
                :class="t.type === 'income' || t.type === 'reward' ? 'text-success' : 'text-destructive'"
              >
                {{ money(t.amount) }} {{ t.currency ?? 'USD' }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- PRESUPUESTOS -->
    <div v-if="tab === 'presupuestos'" class="space-y-4">
      <div class="rounded border border-border bg-surface p-4">
        <h3 class="mb-3 text-sm font-semibold">Nuevo presupuesto</h3>
        <form class="grid gap-3 sm:grid-cols-4" @submit.prevent="createBudget">
          <label class="text-xs text-muted-foreground">
            Categoría
            <select v-model="form.category" class="mt-1 w-full rounded border border-border bg-background px-2 py-1.5 text-sm">
              <option v-for="c in EXPENSE_CATEGORIES" :key="c" :value="c">{{ c }}</option>
            </select>
          </label>
          <label class="text-xs text-muted-foreground">
            Asignado (USD)
            <input
              v-model="form.allocated"
              type="number"
              min="0"
              step="0.01"
              required
              placeholder="0.00"
              class="mt-1 w-full rounded border border-border bg-background px-2 py-1.5 text-sm"
            />
          </label>
          <label class="text-xs text-muted-foreground">
            Período
            <select v-model="form.period" class="mt-1 w-full rounded border border-border bg-background px-2 py-1.5 text-sm">
              <option value="weekly">weekly</option>
              <option value="monthly">monthly</option>
              <option value="yearly">yearly</option>
            </select>
          </label>
          <div class="flex items-end">
            <button
              type="submit"
              class="w-full rounded bg-primary px-3 py-1.5 text-sm font-medium text-primary-foreground disabled:opacity-50"
              :disabled="savingBudget || !form.allocated"
            >
              {{ savingBudget ? 'Guardando…' : 'Guardar' }}
            </button>
          </div>
        </form>
        <p v-if="budgetMessage" class="mt-2 text-xs text-success">{{ budgetMessage }}</p>
      </div>

      <div class="grid gap-3 sm:grid-cols-3">
        <div class="rounded border border-border bg-surface p-4">
          <div class="text-xs text-muted-foreground">Categorías presupuestadas</div>
          <div class="mt-1 text-xl font-bold">{{ budgets.length }}</div>
        </div>
        <div class="rounded border border-border bg-surface p-4">
          <div class="text-xs text-muted-foreground">Total asignado</div>
          <div class="mt-1 text-xl font-bold">${{ money(budgetTotal) }}</div>
        </div>
        <div class="rounded border border-border bg-surface p-4">
          <div class="text-xs text-muted-foreground">Total gastado</div>
          <div class="mt-1 text-xl font-bold">${{ money(budgetSpent) }}</div>
        </div>
      </div>

      <p v-if="!budgets.length" class="text-sm text-muted-foreground">
        Sin presupuestos configurados. Creá el primero con el formulario de arriba.
      </p>
      <table v-else class="w-full text-sm">
        <thead>
          <tr class="border-b border-border text-left text-xs text-muted-foreground">
            <th class="py-2 pr-3">Categoría</th>
            <th class="py-2 pr-3">Período</th>
            <th class="py-2 pr-3">Utilización</th>
            <th class="py-2 text-right">Asignado</th>
            <th class="py-2 text-right">Gastado</th>
            <th class="py-2 text-right">Restante</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(b, i) in budgets" :key="i" class="border-b border-border/50">
            <td class="py-2 pr-3">{{ b.category ?? '—' }}</td>
            <td class="py-2 pr-3 text-muted-foreground">{{ b.period ?? '—' }}</td>
            <td class="py-2 pr-3">
              <div class="flex items-center gap-2">
                <div class="h-1.5 w-16 overflow-hidden rounded bg-surface-hover">
                  <div
                    class="h-full rounded"
                    :class="Number(b.utilization_pct ?? 0) > 100 ? 'bg-destructive' : 'bg-primary'"
                    :style="{ width: `${Math.min(100, Number(b.utilization_pct ?? 0))}%` }"
                  />
                </div>
                <span class="text-xs text-muted-foreground">{{ b.utilization_pct ?? 0 }}%</span>
              </div>
            </td>
            <td class="py-2 text-right">{{ money(b.allocated) }}</td>
            <td class="py-2 text-right">{{ money(b.spent) }}</td>
            <td class="py-2 text-right font-medium">{{ money(b.remaining) }}</td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- FINANCIERO -->
    <div v-if="tab === 'financiero' && hub" class="space-y-5">
      <div v-if="hub.errors?.length" class="rounded bg-warning/10 p-3 text-sm text-warning">
        <div class="font-medium">Fuentes con error (datos parciales):</div>
        <ul class="mt-1 list-inside list-disc text-xs">
          <li v-for="(e, i) in hub.errors" :key="i">{{ e }}</li>
        </ul>
      </div>

      <div class="grid gap-3 sm:grid-cols-3">
        <div class="rounded border border-border bg-surface p-4">
          <div class="text-xs text-muted-foreground">Verificación global</div>
          <div class="mt-1 text-xl font-bold">
            {{ hub.verification?.progress?.overall_progress_pct ?? 0 }}%
          </div>
          <div class="mt-1 text-xs text-muted-foreground">
            {{ hub.verification?.progress?.completed_items ?? 0 }} /
            {{ hub.verification?.progress?.total_items ?? 0 }} completados
          </div>
        </div>
        <div class="rounded border border-border bg-surface p-4">
          <div class="text-xs text-muted-foreground">KYC completado</div>
          <div class="mt-1 text-xl font-bold">
            {{ hub.kyc?.summary?.completed ?? 0 }} / {{ hub.kyc?.summary?.total ?? 0 }}
          </div>
          <div class="mt-1 text-xs text-muted-foreground">
            {{ hub.kyc?.summary?.in_progress ?? 0 }} en progreso
          </div>
        </div>
        <div class="rounded border border-border bg-surface p-4">
          <div class="text-xs text-muted-foreground">Documentos completados</div>
          <div class="mt-1 text-xl font-bold">
            {{ hub.documents?.summary?.completed ?? 0 }} / {{ hub.documents?.summary?.total ?? 0 }}
          </div>
          <div class="mt-1 text-xs text-muted-foreground">
            {{ hub.documents?.summary?.pending ?? 0 }} pendientes
          </div>
        </div>
      </div>

      <div class="space-y-2">
        <h3 class="text-sm font-semibold">KYC por plataforma</h3>
        <p v-if="!hub.kyc?.records?.length" class="text-sm text-muted-foreground">Sin registros KYC.</p>
        <table v-else class="w-full text-sm">
          <thead>
            <tr class="border-b border-border text-left text-xs text-muted-foreground">
              <th class="py-2 pr-3">Plataforma</th>
              <th class="py-2 pr-3">Estado</th>
              <th class="py-2 pr-3">Nivel</th>
              <th class="py-2 pr-3">Documentos requeridos</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="r in hub.kyc.records" :key="r.id" class="border-b border-border/50">
              <td class="py-2 pr-3">{{ r.platform_name ?? r.platform ?? '—' }}</td>
              <td class="py-2 pr-3">
                <span
                  :class="
                    r.status === 'completed'
                      ? 'text-success'
                      : r.status === 'in_progress'
                        ? 'text-warning'
                        : 'text-muted-foreground'
                  "
                >
                  {{ r.status ?? '—' }}
                </span>
              </td>
              <td class="py-2 pr-3 text-muted-foreground">{{ r.kyc_level ?? '—' }}</td>
              <td class="py-2 pr-3 text-xs text-muted-foreground">
                {{ r.documents_required?.join(', ') || '—' }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <div class="space-y-2">
        <h3 class="text-sm font-semibold">Documentos y cuentas de cobro</h3>
        <p v-if="!hub.documents?.items?.length" class="text-sm text-muted-foreground">Sin documentos.</p>
        <div v-else class="space-y-1.5">
          <div
            v-for="d in hub.documents.items"
            :key="d.id"
            class="flex items-start justify-between gap-3 rounded border border-border bg-surface p-3"
          >
            <div>
              <div class="text-sm font-medium">
                {{ d.name }}
                <span v-if="d.is_required" class="ml-1 text-xs text-warning">requerido</span>
              </div>
              <p class="mt-0.5 text-xs text-muted-foreground">{{ d.description }}</p>
              <div class="mt-1 text-[10px] uppercase tracking-wider text-muted-foreground">{{ d.category }}</div>
            </div>
            <button
              class="shrink-0 rounded px-2 py-1 text-xs transition-colors"
              :class="
                d.is_completed
                  ? 'bg-success/15 text-success hover:bg-success/25'
                  : 'bg-surface-hover text-muted-foreground hover:text-foreground'
              "
              :disabled="docBusy === d.id"
              @click="toggleDocument(d)"
            >
              {{ docBusy === d.id ? '…' : d.is_completed ? 'Completado ✓' : 'Marcar completo' }}
            </button>
          </div>
        </div>
      </div>

      <div class="space-y-2">
        <h3 class="text-sm font-semibold">Notas fiscales</h3>
        <p v-if="!hub.tax?.notes?.length" class="text-sm text-muted-foreground">Sin notas fiscales.</p>
        <div v-else class="space-y-2">
          <details
            v-for="n in hub.tax.notes"
            :key="n.id"
            class="rounded border border-border bg-surface p-3"
          >
            <summary class="cursor-pointer text-sm font-medium">
              {{ n.title }}
              <span class="ml-2 text-xs font-normal text-muted-foreground">{{ n.country }} · {{ n.category }}</span>
            </summary>
            <p class="mt-2 text-xs text-muted-foreground">{{ n.description }}</p>
          </details>
        </div>
      </div>

      <div v-if="hub.verification?.pending?.length" class="space-y-2">
        <h3 class="text-sm font-semibold">Pendientes de verificación</h3>
        <ul class="list-inside list-disc text-xs text-muted-foreground">
          <li v-for="(p, i) in hub.verification.pending" :key="i">
            {{ p.platform_name ?? p.platform ?? p.type }} — {{ p.description ?? p.status }}
          </li>
        </ul>
      </div>
    </div>
  </div>
</template>
