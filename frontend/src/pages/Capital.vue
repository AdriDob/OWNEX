<script setup lang="ts">
import { ref, onMounted, computed } from 'vue'
import { api, getRevenueMetrics, getEVRankedTargets, getPlatformsStatus } from '@/lib/api'
import type { RevenueMetricsData, EVTarget, PlatformStatus } from '@/lib/api'
import {
  Activity,
  AlertCircle,
  ArrowDownRight,
  ArrowUpRight,
  BarChart3,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  CircleDot,
  Clock,
  Coins,
  Crown,
  DollarSign,
  ExternalLink,
  Filter,
  Flag,
  Gauge,
  Gem,
  Layers,
  Link2,
  Loader2,
  MoreHorizontal,
  PieChart,
  RefreshCw,
  RotateCcw,
  Search,
  Settings,
  Shield,
  ShieldCheck,
  Star,
  Target,
  TrendingDown,
  TrendingUp,
  TriangleAlert,
  Wallet,
  XCircle,
  Zap,
  Zap as Zap2,
  Zap as ZapIcon,
} from '@lucide/vue'
import Card from '@/components/ui/Card.vue'
import CardHeader from '@/components/ui/CardHeader.vue'
import CardTitle from '@/components/ui/CardTitle.vue'
import CardContent from '@/components/ui/CardContent.vue'
import Badge from '@/components/ui/Badge.vue'
import Button from '@/components/ui/Button.vue'
import Input from '@/components/ui/Input.vue'
import Select from '@/components/ui/Select.vue'
import LoadingState from '@/components/ui/LoadingState.vue'
import Skeleton from '@/components/ui/Skeleton.vue'
import ErrorState from '@/components/ui/ErrorState.vue'
import EmptyState from '@/components/ui/EmptyState.vue'
import DataTable from '@/components/ui/DataTable.vue'
import Modal from '@/components/ui/Modal.vue'
import KPIBlock from '@/components/ui/KPIBlock.vue'
import ProvenanceBadge from '@/components/ui/ProvenanceBadge.vue'
import { useToast } from '@/composables/useToast'

const { toast } = useToast()

// ── Tabs ──
type Tab =
  | 'overview'
  | 'runway'
  | 'risk'
  | 'allocation'
  | 'forecasting'
  | 'diversification'
  | 'progressive-scaling'
  | 'targets'
  | 'programs'
  | 'pipeline'
  | 'platforms'
  | 'settings'
const activeTab = ref<Tab>('overview')

// ── State ──
const loading = ref(true)
const refreshing = ref(false)
const error = ref<string | null>(null)

const capitalData = ref<any>(null)
const revenueData = ref<RevenueMetricsData | null>(null)
const evTargets = ref<EVTarget[]>([])
const evLoading = ref(false)
const platforms = ref<PlatformStatus[]>([])
const platformsLoading = ref(false)
const portfolioData = ref<any>(null)
// Capital and monthly budget are explicitly declared by the user.
const capitalBudget = ref({
  available_capital_usd: 0,
  investable_capital_usd: 0,
  monthly_budget_usd: 0,
})
const capitalBudgetConfigured = ref(false)
const budgetSaving = ref(false)

// ── Capital Engines (runway / risk / allocation / forecasting / diversification) ──
const engines = ref<Record<string, any>>({})
const enginesLoading = ref(false)

async function fetchCapitalEngines() {
  enginesLoading.value = true
  const keys = ['runway', 'risk', 'allocation', 'forecasting', 'diversification'] as const
  const results = await Promise.allSettled(keys.map((k) => api.get<any>(`/api/capital/${k}`)))
  const next: Record<string, any> = {}
  results.forEach((r, i) => {
    if (r.status === 'fulfilled' && r.value) next[keys[i]] = r.value
  })
  engines.value = next
  enginesLoading.value = false
}

// Filters
const searchQuery = ref('')
const platformFilter = ref('')
const minEV = ref(0)
const sortField = ref<'rank' | 'ev' | 'reward' | 'prob' | 'effort'>('ev')
const sortAsc = ref(false)

// ── Fetch ──
async function fetchAll() {
  loading.value = true
  error.value = null
  try {
    const [capital, revenue, ev, plats, portfolio, budget] = await Promise.allSettled([
      api.get('/api/revenue/capital-dashboard'),
      getRevenueMetrics(),
      getEVRankedTargets(100),
      getPlatformsStatus(),
      api.get('/connection-manager/portfolio/detail'),
      api.get<any>('/api/capital/budget'),
    ])
    capitalData.value = capital.status === 'fulfilled' ? capital.value : null
    revenueData.value = revenue.status === 'fulfilled' ? revenue.value : null
    evTargets.value = ev.status === 'fulfilled' ? ev.value.ranked : []
    platforms.value = plats.status === 'fulfilled' ? plats.value.platforms : []
    portfolioData.value = portfolio.status === 'fulfilled' ? portfolio.value : null
    if (budget.status === 'fulfilled' && budget.value) {
      capitalBudget.value = {
        available_capital_usd: Number(budget.value.available_capital_usd || 0),
        investable_capital_usd: Number(budget.value.investable_capital_usd || 0),
        monthly_budget_usd: Number(budget.value.monthly_budget_usd || 0),
      }
      capitalBudgetConfigured.value = Boolean(budget.value.configured)
    }
  } catch (e: any) {
    error.value = e?.message || 'Failed to load capital data'
    toast.error('Error', error.value)
  } finally {
    loading.value = false
  }
}

async function refreshAll() {
  refreshing.value = true
  try {
    await fetchAll()
    await fetchCapitalEngines()
    toast.success('Actualizado', 'Datos de capital refrescados')
  } catch (e: any) {
    toast.error('Error', e?.message || 'No se pudo refrescar')
  } finally {
    refreshing.value = false
  }
}

async function refreshEVTargets() {
  evLoading.value = true
  try {
    const res = await getEVRankedTargets(100)
    evTargets.value = res.ranked
  } catch (e: any) {
    toast.error('Error', e?.message || 'No se pudo refrescar targets')
  } finally {
    evLoading.value = false
  }
}

// ── Computed ──
const platformColors: Record<string, string> = {
  hackerone: 'bg-success/20 text-success border-success/30',
  bugcrowd: 'bg-primary/20 text-primary border-primary/30',
  intigriti: 'bg-intigriti/20 text-intigriti border-purple-500/30',
  synack: 'bg-muted/20 text-muted-foreground border-border-light',
  yeswehack: 'bg-destructive/20 text-destructive border-pink-500/30',
  immunefi: 'bg-warning/20 text-warning border-warning/30',
  code4rena: 'bg-destructive/20 text-destructive border-destructive/30',
}

// EVTarget (GET /targets/ev-ranking) has no name/domain/platform/ev fields —
// normalize it into flat display rows so search/sort/table all work.
const targetRows = computed(() =>
  evTargets.value.map((t) => ({
    id: t.target_id,
    name: t.target_name,
    // Backend does not return domain — kept for search compatibility only.
    domain: '',
    ev: t.expected_value,
    reward: t.estimated_reward,
    prob: t.acceptance_probability,
    effort: t.attack_plan?.estimated_hours ?? null,
    platform: (t as EVTarget & { platform?: string | null }).platform ?? '',
    confidence: t.confidence,
    priority_score: t.priority_score,
  })),
)

const filteredTargets = computed(() => {
  let list = [...targetRows.value]
  if (searchQuery.value) {
    const q = searchQuery.value.toLowerCase()
    list = list.filter(t =>
      t.name.toLowerCase().includes(q) ||
      t.domain.toLowerCase().includes(q) ||
      t.platform.toLowerCase().includes(q)
    )
  }
  if (platformFilter.value) {
    list = list.filter(t => t.platform === platformFilter.value)
  }
  if (minEV.value > 0) {
    list = list.filter(t => t.ev >= minEV.value)
  }
  const dir = sortAsc.value ? 1 : -1
  return list.sort((a, b) => {
    const va = a[sortField.value] ?? 0
    const vb = b[sortField.value] ?? 0
    return (va < vb ? -1 : va > vb ? 1 : 0) * dir
  })
})

const platformsList = computed(() =>
  [...new Set(targetRows.value.map(t => t.platform).filter(Boolean))].sort(),
)

// Program ranking rows (GET /revenue/capital-dashboard → economic_memory.rank_programs()).
// Backend fields: program, platforms[], roi_score, accepted_rate,
// avg_payout_per_accepted, usd_per_hour, total_payout — NOT name/orion_score/avg_payout.
const programRows = computed(() =>
  programRanking.value.map((p: any, i: number) => ({
    rank: i + 1,
    program: p.program || '—',
    platform: Array.isArray(p.platforms) ? p.platforms.join(', ') : p.platform || '—',
    roi_score: p.roi_score != null && isFinite(Number(p.roi_score)) ? Number(p.roi_score).toFixed(1) : '—',
    accepted_rate: pct(p.accepted_rate),
    avg_payout: fmtCurrency(p.avg_payout_per_accepted),
    usd_per_hour: fmtCurrency(p.usd_per_hour),
    total_payout: fmtCurrency(p.total_payout),
  })),
)

// hot_targets items are PriorityResult.to_dict(): target_name, usd_per_hour,
// expected_value, acceptance_probability (0-1), attack_plan.estimated_hours.
const hotTargetRows = computed(() =>
  hotTargets.value.map((t: any, i: number) => ({
    ...t,
    rank: i + 1,
    name: t.target_name,
    ev: t.usd_per_hour,
    expected_value: t.expected_value,
    probability: t.acceptance_probability != null ? pct(t.acceptance_probability) : '—',
    effort_hours: t.attack_plan?.estimated_hours ?? '—',
  })),
)

const kpiCards = computed(() => {
  if (!capitalData.value) return []
  const cap = capitalData.value.capital || {}
  const targets = capitalData.value.targets || {}
  const econ = capitalData.value.economic_memory || {}
  // /api/revenue/capital-dashboard already embeds payout_summary + finding_pipeline
  // (core/revenue/metrics.py::capital_dashboard → full_dashboard). getRevenueMetrics()
  // is a client-side aggregate kept only as fallback.
  const pipeline = capitalData.value?.finding_pipeline || revenueData.value?.finding_pipeline || {}
  const usdPerHour = capitalData.value.usd_per_hour || 0
  const platformSpeed = capitalData.value.platform_speed_days || {}

  return [
    { label: 'Capital disponible', value: capitalBudgetConfigured.value ? fmtCurrency(capitalBudget.value.available_capital_usd) : 'Sin declarar', sub: 'Monto que ingresaste manualmente', icon: Wallet, color: 'text-success', bg: 'bg-success/10', trend: capitalBudgetConfigured.value ? 'Declarado' : 'Pendiente de carga', trendIcon: ArrowUpRight },
    { label: 'USD / Hora', value: `$${usdPerHour.toFixed(2)}`, sub: 'Basado en payouts históricos', icon: ZapIcon, color: 'text-warning', bg: 'bg-warning/10', trend: '+8%', trendIcon: ArrowUpRight },
    { label: 'Findings Totales', value: String(cap.total_findings || 0), sub: `Críticos: ${cap.critical_count || 0} · High: ${cap.high_count || 0}`, icon: Target, color: 'text-destructive', bg: 'bg-destructive/10', trend: `${cap.recent_30d_findings || 0} (30d)`, trendIcon: Activity },
    { label: 'Targets Activos', value: String(targets.total || 0), sub: `${targets.scanned_last_7d || 0} escaneados (7d)`, icon: Zap2, color: 'text-muted-foreground', bg: 'bg-muted/10', trend: `${Math.round((targets.scanned_last_7d || 0) / Math.max(targets.total || 1, 1) * 100)}% cobertura`, trendIcon: ArrowUpRight },
    { label: 'Tasa Aceptación', value: `${((pipeline.submissions?.acceptance_rate || 0) * 100).toFixed(1)}%`, sub: `${pipeline.submissions?.accepted || 0}/${pipeline.submissions?.total || 0} aceptados`, icon: CheckCircle2, color: 'text-success', bg: 'bg-success/10', trend: 'vs mes anterior', trendIcon: ArrowUpRight },
    { label: 'Programas Rastreados', value: String(econ.total_programs || 0), sub: `USD/h global: $${(econ.overall_usd_per_hour || 0).toFixed(2)}`, icon: Crown, color: 'text-intigriti', bg: 'bg-intigriti/10', trend: `${econ.overall_accepted_rate ? (econ.overall_accepted_rate * 100).toFixed(1) + '% accept' : ''}`, trendIcon: Gem },
    { label: 'Posiciones', value: String(portfolioData?.positions?.length || 0), sub: `${portfolioData?.cash_by_currency ? Object.keys(portfolioData.cash_by_currency).length + ' monedas' : ''}`, icon: Coins, color: 'text-intigriti', bg: 'bg-intigriti/10', trend: 'Cross-provider', trendIcon: Layers },
  ]
})

const hotTargets = computed(() => capitalData.value?.hot_targets || [])
const programRanking = computed(() => capitalData.value?.program_ranking || [])

// capital-dashboard (capitalData) carries the real series; getRevenueMetrics()
// returns empty arrays for these fields, so always prefer capitalData.
const monthlyRevenue = computed(() => capitalData.value?.monthly_revenue || [])
const roiByProgram = computed(() => capitalData.value?.roi_by_program || [])
const findingsByType = computed(() => capitalData.value?.findings_by_type || [])

function fmtCurrency(n: number | null | undefined): string {
  if (n == null) return '—'
  return '$' + Number(n).toLocaleString('en-US', { minimumFractionDigits: 0, maximumFractionDigits: 0 })
}

function fmtCurrency2(n: number | null | undefined): string {
  if (n == null) return '—'
  return '$' + Number(n).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

function pct(n: number | null | undefined): string {
  if (n == null) return '—'
  return (n * 100).toFixed(1) + '%'
}

const evColumns = [
  { key: 'rank', label: '#', width: '50px', align: 'center' as const },
  { key: 'name', label: 'Target', sortable: true },
  { key: 'ev', label: 'EV (USD/h)', sortable: true, align: 'right' as const },
  { key: 'reward', label: 'Est. Reward', sortable: true, align: 'right' as const },
  { key: 'prob', label: 'Accept %', sortable: true, align: 'right' as const },
  { key: 'effort', label: 'Effort (h)', sortable: true, align: 'right' as const },
  { key: 'platform', label: 'Platform' },
  { key: 'action', label: '', width: '90px', align: 'center' as const },
]

const programColumns = [
  { key: 'rank', label: '#', width: '50px', align: 'center' as const },
  { key: 'program', label: 'Program', sortable: true },
  { key: 'platform', label: 'Platform' },
  { key: 'roi_score', label: 'ROI Score', sortable: true, align: 'right' as const },
  { key: 'accepted_rate', label: 'Accept %', align: 'right' as const },
  { key: 'avg_payout', label: 'Avg Payout', align: 'right' as const },
  { key: 'usd_per_hour', label: 'USD/h', align: 'right' as const },
  { key: 'total_payout', label: 'Total', align: 'right' as const },
]

// ── Capital engine display helpers ──

function fmtMonths(v: any): string {
  if (v === null) return 'Sin agotamiento'
  if (v === undefined) return '—'
  const n = Number(v)
  if (!Number.isFinite(n)) return '—'
  return `${n.toLocaleString('en-US', { maximumFractionDigits: 1 })} meses`
}

function runwayStatusVariant(s?: string): 'success' | 'warning' | 'destructive' | 'default' {
  if (s === 'healthy') return 'success'
  if (s === 'warning') return 'warning'
  if (s === 'critical') return 'destructive'
  return 'default'
}

function riskLevelVariant(l?: string): 'destructive' | 'warning' | 'info' | 'success' {
  if (l === 'critical' || l === 'high') return 'destructive'
  if (l === 'medium') return 'warning'
  if (l === 'low') return 'success'
  return 'info'
}

const runwayBreakdownRows = computed(() => {
  const b = engines.value.runway?.breakdown || {}
  const labels: Record<string, string> = {
    available_cash: 'Efectivo disponible',
    invested_capital: 'Capital invertido',
    monthly_burn: 'Burn mensual',
    essential_burn: 'Burn esencial',
    discretionary_burn: 'Burn discrecional',
    expected_income: 'Ingreso esperado/mes',
    net_monthly: 'Flujo neto mensual',
  }
  return Object.entries(labels).map(([k, label]) => ({
    label,
    value: b[k] != null ? fmtCurrency(Number(b[k])) : '—',
  }))
})

const runwayProjectionRows = computed(() => {
  const p = engines.value.runway?.projection || {}
  const labels: Record<string, string> = {
    conservative: 'Conservador',
    base: 'Base',
    optimistic: 'Optimista',
  }
  return Object.entries(labels)
    .filter(([k]) => p[k])
    .map(([k, label]) => ({
      scenario: label,
      months: fmtMonths(p[k].months),
      amount: p[k].amount != null && Number.isFinite(Number(p[k].amount)) ? fmtCurrency(Number(p[k].amount)) : '—',
    }))
})

const riskFactorRows = computed(() => {
  const factors = engines.value.risk?.factors || {}
  return Object.entries(factors).map(([name, f]: [string, any]) => ({
    factor: f?.name || name,
    score: f?.score != null ? Number(f.score).toFixed(0) : '—',
    weight: f?.weight != null ? `${Math.round(Number(f.weight) * 100)}%` : '—',
    description: f?.description || '',
  }))
})

const riskRecommendations = computed<string[]>(() => engines.value.risk?.recommendations || [])

const allocationRows = computed(() => {
  const recs = engines.value.allocation?.recommendations || []
  return recs.map((r: any) => ({
    action: r.action || '',
    priority: r.priority || '—',
    amount: r.amount != null ? fmtCurrency(Number(r.amount)) : '—',
    expected_impact: r.expected_impact != null ? fmtCurrency(Number(r.expected_impact)) : '—',
    risk: r.risk || '—',
    confidence: r.confidence != null ? `${Math.round(Number(r.confidence) * 100)}%` : '—',
    rationale: r.rationale || '',
  }))
})

const forecastRows = computed(() => {
  const horizons = engines.value.forecasting?.horizons || {}
  return Object.entries(horizons)
    .sort(([a], [b]) => Number(a.split('_')[1]) - Number(b.split('_')[1]))
    .map(([key, h]: [string, any]) => ({
      month: `Mes ${key.split('_')[1]}`,
      p10: fmtCurrency(h?.p10),
      p50: fmtCurrency(h?.p50),
      p90: fmtCurrency(h?.p90),
    }))
})

const diversificationMetricRows = computed(() => {
  const d = engines.value.diversification
  if (!d) return []
  return [
    { label: 'Fuentes de ingreso', value: String(d.total_sources ?? 0) },
    { label: 'Fuente principal', value: d.top_source_pct != null ? `${d.top_source_pct}%` : '—' },
    { label: 'Top 3 fuentes', value: d.top_3_pct != null ? `${d.top_3_pct}%` : '—' },
    { label: 'HHI', value: d.hhi != null ? Number(d.hhi).toFixed(3) : '—' },
  ]
})

const diversificationSourceRows = computed(() => {
  const bySource = engines.value.diversification?.by_source || {}
  return Object.entries(bySource).map(([name, s]: [string, any]) => ({
    source: name,
    platform: s?.platform || '—',
    amount: s?.amount != null ? fmtCurrency(Number(s.amount)) : '—',
    pct: s?.pct != null ? `${s.pct}%` : '—',
  }))
})

const diversificationRecs = computed<any[]>(() => engines.value.diversification?.recommendations || [])

const pipelineColumns = [
  { key: 'stage', label: 'Etapa' },
  { key: 'total', label: 'Total', align: 'right' as const },
  { key: 'confirmed', label: 'Confirmados', align: 'right' as const },
  { key: 'rejected', label: 'Rechazados', align: 'right' as const },
  { key: 'pending', label: 'Pendientes', align: 'right' as const },
  { key: 'rate', label: 'Tasa', align: 'right' as const },
]

const platformSpeedColumns = [
  { key: 'platform', label: 'Plataforma' },
  { key: 'status', label: 'Estado' },
  { key: 'avg_days', label: 'Días Prom. Payout', align: 'right' as const },
  { key: 'last_sync', label: 'Último Sync' },
  { key: 'earnings', label: 'Earnings', align: 'right' as const },
]

const platformSpeedData = computed(() => {
  const speed = capitalData.value?.platform_speed_days || {}
  return platforms.value.map(p => ({
    platform: p.name,
    status: p.connected ? '🟢 Conectado' : '🔴 Desconectado',
    avg_days: speed[p.name] ? speed[p.name].toFixed(1) : '—',
    last_sync: p.last_sync ? new Date(p.last_sync).toLocaleDateString() : 'Nunca',
    earnings: p.earnings ? fmtCurrency(p.earnings) : '—',
  }))
})

onMounted(async () => {
  await fetchAll()
  await fetchCapitalEngines()
})

// ── Actions ──
async function saveCapitalBudget() {
  if (capitalBudget.value.investable_capital_usd > capitalBudget.value.available_capital_usd) {
    toast.error('Presupuesto inválido', 'El monto para invertir no puede superar el capital disponible.')
    return
  }
  budgetSaving.value = true
  try {
    const saved = await api.put<{ configured?: boolean }>('/api/capital/budget', capitalBudget.value)
    capitalBudgetConfigured.value = Boolean(saved?.configured)
    toast.success('Presupuesto guardado', 'Los análisis usarán estos importes declarados por vos.')
    await fetchCapitalEngines()
  } catch (e: any) {
    toast.error('Error', e?.message || 'No se pudo guardar el presupuesto')
  } finally {
    budgetSaving.value = false
  }
}

async function scanTarget(targetId: number) {
  try {
    await api.post<{ success?: boolean }>(`/targets/${targetId}/scan`, { mode: 'quick' })
    toast.success('Scan iniciado', `Target ${targetId} en cola`)
  } catch (e: any) {
    toast.error('Error', e?.message || 'No se pudo iniciar scan')
  }
}
</script>

<template>
  <div class="space-y-6 p-6">
    <!-- ═══ HEADER ═══ -->
    <div class="flex flex-col sm:flex-row sm:items-end sm:justify-between gap-4 mb-2">
      <div>
        <h1 class="text-2xl font-bold tracking-tight text-foreground">Capital Dashboard</h1>
        <p class="text-muted-foreground text-sm">
          Presupuesto declarado · Análisis de capital · EV Targets · Programs · Work pipeline
        </p>
      </div>
      <div class="flex items-center gap-2">
        <Button variant="outline" size="sm" @click="refreshAll" :disabled="refreshing" class="gap-1">
          <RotateCcw :class="refreshing ? 'animate-spin' : ''" class="h-4 w-4" />
          Refrescar Todo
        </Button>
        <Button variant="outline" size="sm" @click="refreshEVTargets" :disabled="evLoading" class="gap-1">
          <Loader2 :class="evLoading ? 'animate-spin' : ''" class="h-4 w-4" />
          Targets EV
        </Button>
      </div>
    </div>

    <!-- ═══ TABS ═══ -->
    <div class="flex flex-wrap gap-1 border-b border-border/40 pb-1">
      <button
        v-for="tab in ['overview', 'runway', 'risk', 'allocation', 'forecasting', 'diversification', 'progressive-scaling', 'targets', 'programs', 'pipeline', 'platforms', 'settings']"
        :key="tab"
        @click="activeTab = tab as Tab"
        class="px-3 py-1.5 text-sm font-medium rounded-t-md transition-colors border-b-2 border-transparent
          hover:text-foreground/80 focus:outline-none focus:ring-2 focus:ring-ring"
        :class="activeTab === tab
          ? 'text-primary border-primary bg-primary/5'
          : 'text-muted-foreground hover:bg-accent/30'"
      >
        {{ tab.charAt(0).toUpperCase() + tab.slice(1).replace('-', ' ') }}
      </button>
    </div>

    <!-- ═══ V5.2: leyenda de procedencia — qué significa cada número ═══ -->
    <div class="flex flex-wrap items-center gap-x-3 gap-y-1.5 rounded-lg border border-border/30 bg-surface/20 px-3 py-2">
      <span class="font-mono text-[9px] font-bold uppercase tracking-wider text-muted-foreground">Procedencia:</span>
      <span class="flex items-center gap-1 font-mono text-[9px] text-muted-foreground">
        <ProvenanceBadge token="real" /> payouts/pipe histórico registrado
      </span>
      <span class="flex items-center gap-1 font-mono text-[9px] text-muted-foreground">
        <ProvenanceBadge token="estimated" /> EV targets y hot targets (modelo)
      </span>
      <span class="flex items-center gap-1 font-mono text-[9px] text-muted-foreground">
        <ProvenanceBadge token="projection" /> forecasting/runway (escenario)
      </span>
      <span class="flex items-center gap-1 font-mono text-[9px] text-muted-foreground">
        <ProvenanceBadge token="derived" /> risk/allocation/diversification (derivado)
      </span>
    </div>

    <!-- ═══ ERROR STATE ═══ -->
    <ErrorState v-if="error && !capitalData" :message="error" @retry="fetchAll" />

    <!-- ═══ LOADING STATE ═══ -->
    <div v-if="loading" class="space-y-4">
      <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6 gap-4">
        <Skeleton v-for="i in 6" :key="i" class="h-24" />
      </div>
      <Skeleton class="h-64" />
    </div>

    <!-- ═══ CONTENT ═══ -->
    <div v-else class="space-y-6">

      <!-- ═══ OVERVIEW TAB ═══ -->
      <div v-if="activeTab === 'overview'" class="space-y-6 animate-fade-in">
        <!-- KPI Grid -->
        <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6 gap-4">
          <KPIBlock
            v-for="kpi in kpiCards"
            :key="kpi.label"
            :label="kpi.label"
            :value="kpi.value"
            :sub="kpi.sub"
            :icon="kpi.icon"
            :color="kpi.color"
            :bg="kpi.bg"
            :trend="kpi.trend"
            :trend-icon="kpi.trendIcon"
          />
        </div>

        <Card>
          <CardHeader>
            <CardTitle class="flex items-center gap-2"><Wallet class="h-4 w-4 text-primary" /> Tu presupuesto y capital</CardTitle>
            <p class="text-xs text-muted-foreground">
              Lo cargás y actualizás vos. OWNEX no consulta tus cuentas ni necesita comprobar cobros para ayudarte a planificar.
            </p>
          </CardHeader>
          <CardContent class="space-y-4">
            <div class="grid grid-cols-1 sm:grid-cols-3 gap-4">
              <div class="space-y-2">
                <label class="text-xs font-medium">Capital disponible (USD)</label>
                <Input v-model.number="capitalBudget.available_capital_usd" type="number" min="0" step="0.01" />
              </div>
              <div class="space-y-2">
                <label class="text-xs font-medium">Capital destinado a invertir (USD)</label>
                <Input v-model.number="capitalBudget.investable_capital_usd" type="number" min="0" step="0.01" />
              </div>
              <div class="space-y-2">
                <label class="text-xs font-medium">Gasto / presupuesto mensual (USD)</label>
                <Input v-model.number="capitalBudget.monthly_budget_usd" type="number" min="0" step="0.01" />
              </div>
            </div>
            <div class="flex flex-wrap items-center justify-between gap-3">
              <p class="text-[10px] text-muted-foreground">
                El monto para invertir no puede superar el capital disponible. Los cálculos usan estos valores manuales.
              </p>
              <Button @click="saveCapitalBudget" :disabled="budgetSaving || capitalBudget.investable_capital_usd > capitalBudget.available_capital_usd">
                {{ budgetSaving ? 'Guardando…' : 'Guardar presupuesto' }}
              </Button>
            </div>
            <Badge v-if="capitalBudgetConfigured" variant="success">Presupuesto declarado guardado</Badge>
            <Badge v-else variant="outline">Todavía no cargaste tu presupuesto</Badge>
          </CardContent>
        </Card>

        <!-- Charts Row -->
        <div class="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <!-- Monthly Revenue -->
          <Card>
            <CardHeader class="flex flex-row items-center justify-between">
              <CardTitle class="flex items-center gap-2">
                <BarChart3 class="h-4 w-4" /> Ingresos Mensuales
              </CardTitle>
            </CardHeader>
            <CardContent>
              <div class="h-64" v-if="monthlyRevenue.length > 0">
                <canvas ref="monthlyChart"></canvas>
              </div>
              <EmptyState v-else icon="BarChart3" title="Sin datos mensuales" description="Ejecuta hunts para generar historial" />
            </CardContent>
          </Card>

          <!-- Findings by Type -->
          <Card>
            <CardHeader class="flex flex-row items-center justify-between">
              <CardTitle class="flex items-center gap-2">
                <TriangleAlert class="h-4 w-4" /> Findings por Tipo
              </CardTitle>
            </CardHeader>
            <CardContent>
              <div class="h-64" v-if="findingsByType.length > 0">
                <canvas ref="findingsChart"></canvas>
              </div>
              <EmptyState v-else icon="TriangleAlert" title="Sin findings" description="No hay findings registrados aún" />
            </CardContent>
          </Card>
        </div>

        <!-- Hot Targets + Program Ranking -->
        <div class="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <!-- Hot Targets -->
          <Card>
            <CardHeader class="flex flex-row items-center justify-between">
              <CardTitle class="flex items-center gap-2">
                <Zap class="h-4 w-4 text-warning" /> Targets Calientes (Top EV)
                <ProvenanceBadge token="estimated" />
              </CardTitle>
            </CardHeader>
            <CardContent>
              <DataTable
                v-if="hotTargetRows.length > 0"
                :columns="[
                  { key: 'rank', label: '#', width: '40px', align: 'center' },
                  { key: 'name', label: 'Target' },
                  { key: 'ev', label: 'EV (USD/h)', align: 'right' },
                  { key: 'expected_value', label: 'Expected $', align: 'right' },
                  { key: 'probability', label: 'Prob %', align: 'right' },
                  { key: 'effort_hours', label: 'Esfuerzo (h)', align: 'right' },
                ]"
                :items="hotTargetRows"
              />
              <EmptyState v-else icon="Zap" title="Sin targets calientes" description="Añade targets y ejecuta --hunt" />
            </CardContent>
          </Card>

          <!-- Top Programs -->
          <Card>
            <CardHeader class="flex flex-row items-center justify-between">
              <CardTitle class="flex items-center gap-2">
                <Crown class="h-4 w-4 text-warning" /> Top Programas por ROI
              </CardTitle>
            </CardHeader>
            <CardContent>
              <DataTable
                v-if="programRows.length > 0"
                :columns="programColumns"
                :items="programRows"
              />
              <EmptyState v-else icon="Crown" title="Sin programas" description="Añade programas en Inteligencia Económica" />
            </CardContent>
          </Card>
        </div>

        <!-- Platform Speed -->
        <Card>
          <CardHeader class="flex flex-row items-center justify-between">
            <CardTitle class="flex items-center gap-2">
              <Clock class="h-4 w-4" /> Velocidad de Payout por Plataforma
            </CardTitle>
          </CardHeader>
          <CardContent>
            <DataTable
              v-if="platformSpeedData.length > 0"
              :columns="platformSpeedColumns"
              :items="platformSpeedData"
            />
            <EmptyState v-else icon="Clock" title="Sin datos de velocidad" description="Conecta plataformas y registra payouts" />
            </CardContent>
          </Card>
      </div>

      <!-- ═══ RUNWAY TAB ═══ -->
      <div v-else-if="activeTab === 'runway'" class="space-y-6 animate-fade-in">
        <div v-if="enginesLoading" class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <Skeleton v-for="i in 4" :key="i" class="h-20" />
        </div>
        <template v-else-if="engines.runway && engines.runway.status !== 'needs_user_budget'">
          <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <div class="rounded-xl border border-border/40 bg-surface/30 p-4">
              <span class="text-[10px] font-mono uppercase tracking-wider text-muted-foreground">Runway</span>
              <p class="text-xl font-bold font-mono text-warning mt-1">{{ fmtMonths(engines.runway.runway_months) }}</p>
              <p class="text-[10px] text-muted-foreground mt-1">{{ engines.runway.runway_unlimited ? 'Sin límite' : `${engines.runway.runway_days} días` }}</p>
            </div>
            <div class="rounded-xl border border-border/40 bg-surface/30 p-4">
              <span class="text-[10px] font-mono uppercase tracking-wider text-muted-foreground">Burn mensual</span>
              <p class="text-xl font-bold font-mono text-destructive mt-1">{{ fmtCurrency(engines.runway.monthly_burn) }}</p>
              <p class="text-[10px] text-muted-foreground mt-1">Gasto total</p>
            </div>
            <div class="rounded-xl border border-border/40 bg-surface/30 p-4">
              <span class="text-[10px] font-mono uppercase tracking-wider text-muted-foreground">Efectivo disponible</span>
              <p class="text-xl font-bold font-mono text-success mt-1">{{ fmtCurrency(engines.runway.available_cash) }}</p>
              <p class="text-[10px] text-muted-foreground mt-1">Invertido: {{ fmtCurrency(engines.runway.invested_capital) }}</p>
            </div>
            <div class="flex flex-col justify-center rounded-xl border border-border/40 bg-surface/30 p-4">
              <span class="text-[10px] font-mono uppercase tracking-wider text-muted-foreground">Estado</span>
              <Badge :variant="runwayStatusVariant(engines.runway.status)" size="md" class="mt-2 w-fit">{{ engines.runway.status || '—' }}</Badge>
            </div>
          </div>
          <div class="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <Card>
              <CardHeader><CardTitle class="flex items-center gap-2"><Gauge class="h-4 w-4 text-warning" /> Desglose</CardTitle></CardHeader>
              <CardContent class="p-0">
                <DataTable :columns="[{ key: 'label', label: 'Concepto' }, { key: 'value', label: 'Valor', align: 'right' }]" :items="runwayBreakdownRows" />
              </CardContent>
            </Card>
            <Card>
              <CardHeader><CardTitle class="flex items-center gap-2"><BarChart3 class="h-4 w-4 text-primary" /> Proyección</CardTitle></CardHeader>
              <CardContent class="p-0">
                <DataTable :columns="[{ key: 'scenario', label: 'Escenario' }, { key: 'months', label: 'Runway', align: 'right' }, { key: 'amount', label: 'Capital final', align: 'right' }]" :items="runwayProjectionRows" />
              </CardContent>
            </Card>
          </div>
        </template>
        <Card v-else>
          <CardContent class="p-0">
            <EmptyState icon="Gauge" title="Sin datos de runway" description="Cargá tu capital disponible y tu presupuesto mensual en la pestaña Overview." />
          </CardContent>
        </Card>
      </div>

      <!-- ═══ RISK TAB ═══ -->
      <div v-else-if="activeTab === 'risk'" class="space-y-6 animate-fade-in">
        <div v-if="enginesLoading" class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <Skeleton v-for="i in 4" :key="i" class="h-20" />
        </div>
        <template v-else-if="engines.risk && engines.risk.status !== 'needs_user_budget'">
          <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <div class="rounded-xl border border-border/40 bg-surface/30 p-4">
              <span class="text-[10px] font-mono uppercase tracking-wider text-muted-foreground">Risk Score</span>
              <p class="text-xl font-bold font-mono mt-1" :class="engines.risk.score >= 50 ? 'text-destructive' : 'text-success'">{{ engines.risk.score != null ? Number(engines.risk.score).toFixed(0) : '—' }}</p>
              <p class="text-[10px] text-muted-foreground mt-1">0-100, mayor = más riesgo</p>
            </div>
            <div class="flex flex-col justify-center rounded-xl border border-border/40 bg-surface/30 p-4">
              <span class="text-[10px] font-mono uppercase tracking-wider text-muted-foreground">Nivel de riesgo</span>
              <Badge :variant="riskLevelVariant(engines.risk.level)" size="md" class="mt-2 w-fit uppercase">{{ engines.risk.level || '—' }}</Badge>
            </div>
            <div class="rounded-xl border border-border/40 bg-surface/30 p-4">
              <span class="text-[10px] font-mono uppercase tracking-wider text-muted-foreground">Factores evaluados</span>
              <p class="text-xl font-bold font-mono text-foreground mt-1">{{ Object.keys(engines.risk.factors || {}).length }}</p>
              <p class="text-[10px] text-muted-foreground mt-1">Dimensiones de riesgo</p>
            </div>
            <div class="rounded-xl border border-border/40 bg-surface/30 p-4">
              <span class="text-[10px] font-mono uppercase tracking-wider text-muted-foreground">Recomendaciones</span>
              <p class="text-xl font-bold font-mono text-warning mt-1">{{ riskRecommendations.length }}</p>
              <p class="text-[10px] text-muted-foreground mt-1">Acciones sugeridas</p>
            </div>
          </div>
          <div class="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <Card>
              <CardHeader><CardTitle class="flex items-center gap-2"><ShieldCheck class="h-4 w-4 text-destructive" /> Factores de riesgo</CardTitle></CardHeader>
              <CardContent class="p-0">
                <DataTable
                  v-if="riskFactorRows.length"
                  :columns="[{ key: 'factor', label: 'Factor' }, { key: 'score', label: 'Score', align: 'right' }, { key: 'weight', label: 'Peso', align: 'right' }, { key: 'description', label: 'Descripción' }]"
                  :items="riskFactorRows"
                />
                <EmptyState v-else icon="ShieldCheck" title="Sin factores" description="No hay datos de riesgo disponibles" />
              </CardContent>
            </Card>
            <Card>
              <CardHeader><CardTitle class="flex items-center gap-2"><CheckCircle2 class="h-4 w-4 text-success" /> Recomendaciones</CardTitle></CardHeader>
              <CardContent>
                <ul v-if="riskRecommendations.length" class="space-y-2">
                  <li v-for="(r, i) in riskRecommendations" :key="i" class="flex items-start gap-2 text-sm text-muted-foreground">
                    <span class="text-primary mt-0.5">•</span>{{ r }}
                  </li>
                </ul>
                <EmptyState v-else icon="CheckCircle2" title="Sin recomendaciones" description="El nivel de riesgo actual no requiere acciones" />
                <p v-if="engines.risk.timestamp" class="text-[10px] font-mono text-muted-foreground mt-3">Evaluado: {{ new Date(engines.risk.timestamp).toLocaleString() }}</p>
              </CardContent>
            </Card>
          </div>
        </template>
        <Card v-else>
          <CardContent class="p-0">
            <EmptyState icon="ShieldCheck" title="Sin datos de riesgo" description="Cargá cuánto capital destinás a invertir en la pestaña Overview." />
          </CardContent>
        </Card>
      </div>

      <!-- ═══ ALLOCATION TAB ═══ -->
      <div v-else-if="activeTab === 'allocation'" class="space-y-6 animate-fade-in">
        <div v-if="enginesLoading" class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <Skeleton v-for="i in 4" :key="i" class="h-20" />
        </div>
        <template v-else-if="engines.allocation && engines.allocation.status !== 'needs_user_budget'">
          <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <div class="rounded-xl border border-border/40 bg-surface/30 p-4">
              <span class="text-[10px] font-mono uppercase tracking-wider text-muted-foreground">Capital asignado</span>
              <p class="text-xl font-bold font-mono text-primary mt-1">{{ fmtCurrency(engines.allocation.total_allocated) }}</p>
              <p class="text-[10px] text-muted-foreground mt-1">Suma de recomendaciones</p>
            </div>
            <div class="rounded-xl border border-border/40 bg-surface/30 p-4">
              <span class="text-[10px] font-mono uppercase tracking-wider text-muted-foreground">Capital sin asignar</span>
              <p class="text-xl font-bold font-mono text-success mt-1">{{ fmtCurrency(engines.allocation.remaining_cash) }}</p>
              <p class="text-[10px] text-muted-foreground mt-1">Sin asignar</p>
            </div>
            <div class="rounded-xl border border-border/40 bg-surface/30 p-4">
              <span class="text-[10px] font-mono uppercase tracking-wider text-muted-foreground">Recomendaciones</span>
              <p class="text-xl font-bold font-mono text-warning mt-1">{{ allocationRows.length }}</p>
              <p class="text-[10px] text-muted-foreground mt-1">Reglas evaluadas</p>
            </div>
            <div v-if="engines.allocation.primary_recommendation" class="rounded-xl border border-border/40 bg-surface/30 p-4">
              <span class="text-[10px] font-mono uppercase tracking-wider text-muted-foreground">Prioridad principal</span>
              <p class="text-xl font-bold font-mono text-intigriti mt-1">{{ engines.allocation.primary_recommendation.priority || '—' }}</p>
              <p class="text-[10px] text-muted-foreground mt-1 truncate">{{ engines.allocation.primary_recommendation.action || '' }}</p>
            </div>
          </div>
          <Card v-if="engines.allocation.primary_recommendation">
            <CardHeader><CardTitle class="flex items-center gap-2"><Crown class="h-4 w-4 text-warning" /> Recomendación principal</CardTitle></CardHeader>
            <CardContent>
              <p class="text-sm font-medium text-foreground">{{ engines.allocation.primary_recommendation.action }}</p>
              <p class="text-xs text-muted-foreground mt-1">{{ engines.allocation.primary_recommendation.rationale }}</p>
              <div class="flex gap-2 mt-2">
                <Badge v-if="engines.allocation.primary_recommendation.amount" variant="info" size="xs">{{ fmtCurrency(engines.allocation.primary_recommendation.amount) }}</Badge>
                <Badge v-if="engines.allocation.primary_recommendation.risk" variant="outline" size="xs">Riesgo: {{ engines.allocation.primary_recommendation.risk }}</Badge>
                <Badge v-if="engines.allocation.primary_recommendation.confidence" variant="success" size="xs">Confianza: {{ Math.round(Number(engines.allocation.primary_recommendation.confidence) * 100) }}%</Badge>
              </div>
            </CardContent>
          </Card>
          <Card>
            <CardHeader><CardTitle class="flex items-center gap-2"><PieChart class="h-4 w-4 text-primary" /> Todas las recomendaciones</CardTitle></CardHeader>
            <CardContent class="p-0">
              <DataTable
                v-if="allocationRows.length"
                :columns="[{ key: 'action', label: 'Acción' }, { key: 'priority', label: 'Prioridad' }, { key: 'amount', label: 'Monto', align: 'right' }, { key: 'expected_impact', label: 'Impacto esperado', align: 'right' }, { key: 'risk', label: 'Riesgo' }, { key: 'confidence', label: 'Confianza', align: 'right' }]"
                :items="allocationRows"
              />
              <EmptyState v-else icon="PieChart" title="Sin recomendaciones" description="No se generaron reglas de asignación" />
            </CardContent>
          </Card>
        </template>
        <Card v-else>
          <CardContent class="p-0">
            <EmptyState icon="PieChart" title="Sin datos de asignación" description="Cargá tu presupuesto y el monto destinado a inversión en la pestaña Overview." />
          </CardContent>
        </Card>
      </div>

      <!-- ═══ FORECASTING TAB ═══ -->
      <div v-else-if="activeTab === 'forecasting'" class="space-y-6 animate-fade-in">
        <div v-if="enginesLoading" class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <Skeleton v-for="i in 4" :key="i" class="h-20" />
        </div>
        <template v-else-if="engines.forecasting && engines.forecasting.status !== 'needs_user_budget'">
          <Card>
            <CardHeader class="flex flex-row items-center justify-between">
              <CardTitle class="flex items-center gap-2"><BarChart3 class="h-4 w-4 text-primary" /> Capital Forecasting <ProvenanceBadge token="projection" /></CardTitle>
              <Badge variant="outline">Monte Carlo P10 / P50 / P90</Badge>
            </CardHeader>
            <CardContent class="p-0">
              <DataTable
                v-if="forecastRows.length"
                :columns="[{ key: 'month', label: 'Horizonte' }, { key: 'p10', label: 'P10 (pesimista)', align: 'right' }, { key: 'p50', label: 'P50 (mediana)', align: 'right' }, { key: 'p90', label: 'P90 (optimista)', align: 'right' }]"
                :items="forecastRows"
              />
              <EmptyState v-else icon="BarChart3" title="Sin proyecciones" description="El motor de forecasting no generó horizontes" />
            </CardContent>
          </Card>
          <Card v-if="engines.forecasting.methodology || engines.forecasting.assumptions">
            <CardHeader><CardTitle class="flex items-center gap-2"><Activity class="h-4 w-4" /> Metodología</CardTitle></CardHeader>
            <CardContent class="space-y-1">
              <p v-if="engines.forecasting.methodology" class="text-xs text-muted-foreground">{{ engines.forecasting.methodology }}</p>
              <p v-if="engines.forecasting.assumptions" class="text-xs text-muted-foreground">{{ engines.forecasting.assumptions }}</p>
            </CardContent>
          </Card>
        </template>
        <Card v-else>
          <CardContent class="p-0">
            <EmptyState icon="BarChart3" title="Sin datos de forecasting" description="Cargá cuánto capital destinás a invertir en la pestaña Overview." />
          </CardContent>
        </Card>
      </div>

      <!-- ═══ DIVERSIFICATION TAB ═══ -->
      <div v-else-if="activeTab === 'diversification'" class="space-y-6 animate-fade-in">
        <div v-if="enginesLoading" class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <Skeleton v-for="i in 4" :key="i" class="h-20" />
        </div>
        <template v-else-if="engines.diversification">
          <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <div v-for="m in diversificationMetricRows" :key="m.label" class="rounded-xl border border-border/40 bg-surface/30 p-4">
              <span class="text-[10px] font-mono uppercase tracking-wider text-muted-foreground">{{ m.label }}</span>
              <p class="text-xl font-bold font-mono text-foreground mt-1">{{ m.value }}</p>
            </div>
          </div>
          <div class="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <Card>
              <CardHeader><CardTitle class="flex items-center gap-2"><Layers class="h-4 w-4 text-success" /> Fuentes de ingreso</CardTitle></CardHeader>
              <CardContent class="p-0">
                <DataTable
                  v-if="diversificationSourceRows.length"
                  :columns="[{ key: 'source', label: 'Fuente' }, { key: 'platform', label: 'Plataforma' }, { key: 'amount', label: 'Monto', align: 'right' }, { key: 'pct', label: '%', align: 'right' }]"
                  :items="diversificationSourceRows"
                />
                <EmptyState v-else icon="Layers" title="Sin fuentes" description="No hay fuentes de ingreso registradas" />
              </CardContent>
            </Card>
            <Card>
              <CardHeader><CardTitle class="flex items-center gap-2"><Target class="h-4 w-4 text-primary" /> Recomendaciones</CardTitle></CardHeader>
              <CardContent>
                <ul v-if="diversificationRecs.length" class="space-y-3">
                  <li v-for="(r, i) in diversificationRecs" :key="i" class="border-b border-border/20 pb-2 last:border-0">
                    <div class="flex items-center gap-2">
                      <span class="text-sm font-medium text-foreground">{{ r.action }}</span>
                      <Badge :variant="r.priority === 'high' ? 'destructive' : r.priority === 'medium' ? 'warning' : 'info'" size="xs">{{ r.priority }}</Badge>
                    </div>
                    <p class="text-xs text-muted-foreground mt-1">{{ r.rationale }}</p>
                    <p class="text-[10px] font-mono text-muted-foreground mt-1">
                      <template v-if="r.effort">Esfuerzo: {{ r.effort }}</template>
                      <template v-if="r.timeline"> · {{ r.timeline }}</template>
                      <template v-if="r.estimated_impact"> · Impacto est.: {{ fmtCurrency(r.estimated_impact) }}</template>
                    </p>
                  </li>
                </ul>
                <EmptyState v-else icon="Target" title="Sin recomendaciones" description="La diversificación actual es adecuada" />
              </CardContent>
            </Card>
          </div>
        </template>
        <Card v-else>
          <CardContent class="p-0">
            <EmptyState icon="Layers" title="Sin datos de diversificación" description="El motor de diversificación no devolvió datos." />
          </CardContent>
        </Card>
      </div>

      <!-- ═══ TARGETS TAB (EV Ranked) ═══ -->
      <div v-else-if="activeTab === 'targets'" class="space-y-4 animate-fade-in">
        <div class="flex flex-wrap gap-3 items-center">
          <div class="relative flex-1 min-w-[200px]">
            <Search class="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
            <Input
              v-model="searchQuery"
              placeholder="Buscar target, dominio, plataforma..."
              class="pl-10"
            />
          </div>
          <Select v-model="platformFilter" :options="[{ value: '', label: 'Todas' }, ...platformsList.map(p => ({ value: p, label: p }))]" placeholder="Plataforma" class="w-40" />
          <Input v-model.number="minEV" type="number" placeholder="Min EV" class="w-28" step="1" min="0" />
          <ProvenanceBadge token="estimated" />
          <Button variant="outline" size="sm" @click="refreshEVTargets" :disabled="evLoading" class="gap-1">
            <Loader2 :class="evLoading ? 'animate-spin' : ''" class="h-4 w-4" />
            Refrescar
          </Button>
        </div>

        <Card>
          <CardContent class="p-0">
            <DataTable
              v-if="filteredTargets.length > 0"
              :columns="evColumns"
              :items="filteredTargets.map((t, i) => ({
                ...t,
                rank: i + 1,
                reward: fmtCurrency(t.reward),
                ev: fmtCurrency(t.ev),
                prob: pct(t.prob),
                platform: t.platform || '—',
              }))"
            >
              <template #cell-action="{ item }">
                <button class="text-primary hover:underline text-sm" @click="scanTarget(item.id)">Scan</button>
              </template>
            </DataTable>
            <EmptyState v-else icon="Target" title="Sin targets" description="Ajusta filtros o añade targets" />
          </CardContent>
        </Card>

        <div class="flex items-center justify-between text-sm text-muted-foreground">
          <span>{{ filteredTargets.length }} de {{ evTargets.length }} targets</span>
        </div>
      </div>

      <!-- ═══ PROGRAMS TAB ═══ -->
      <div v-else-if="activeTab === 'programs'" class="space-y-4 animate-fade-in">
        <Card>
          <CardHeader class="flex flex-row items-center justify-between">
            <CardTitle>Programas Rastreados (Economic Memory)</CardTitle>
          </CardHeader>
          <CardContent class="p-0">
            <DataTable
              v-if="programRows.length > 0"
              :columns="programColumns"
              :items="programRows"
            />
            <EmptyState v-else icon="Crown" title="Sin programas" description="Añade programas en /program-catalog" />
          </CardContent>
        </Card>
      </div>

      <!-- ═══ PIPELINE TAB ═══ -->
      <div v-else-if="activeTab === 'pipeline'" class="space-y-4 animate-fade-in">
        <div class="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <!-- Finding Pipeline -->
          <Card>
            <CardHeader>
              <CardTitle class="flex items-center gap-2">
                <Target class="h-4 w-4" /> Pipeline de Findings
              </CardTitle>
            </CardHeader>
            <CardContent>
              <DataTable
                v-if="capitalData?.finding_pipeline"
                :columns="pipelineColumns"
                :items="[
                  { stage: 'Findings', ...capitalData.finding_pipeline.findings, rate: pct(capitalData.finding_pipeline.findings.confirmation_rate) },
                  { stage: 'Submissions', ...capitalData.finding_pipeline.submissions, rate: pct(capitalData.finding_pipeline.submissions.acceptance_rate) },
                ]"
              />
            </CardContent>
          </Card>

          <!-- ROI by Program -->
          <Card>
            <CardHeader>
              <CardTitle class="flex items-center gap-2">
                <PieChart class="h-4 w-4" /> ROI por Programa
              </CardTitle>
            </CardHeader>
            <CardContent>
              <DataTable
                v-if="roiByProgram.length > 0"
                :columns="[
                  { key: 'program', label: 'Programa' },
                  { key: 'platforms', label: 'Plataformas' },
                  { key: 'total_payout', label: 'Total Payout', align: 'right' },
                  { key: 'count', label: 'Reportes', align: 'right' },
                ]"
                :items="roiByProgram.map(r => ({
                  ...r,
                  platforms: r.platforms.join(', '),
                  total_payout: fmtCurrency(r.total_payout),
                }))"
              />
              <EmptyState v-else icon="PieChart" title="Sin ROI" description="Registra payouts para ver ROI" />
            </CardContent>
          </Card>
        </div>

        <!-- Findings by Vuln Type -->
        <Card>
          <CardHeader>
            <CardTitle class="flex items-center gap-2">
              <TriangleAlert class="h-4 w-4" /> Findings por Tipo de Vulnerabilidad
            </CardTitle>
          </CardHeader>
          <CardContent>
            <DataTable
              v-if="findingsByType.length > 0"
              :columns="[
                { key: 'vuln_type', label: 'Tipo' },
                { key: 'total', label: 'Total', align: 'right' },
                { key: 'confirmed', label: 'Confirmados', align: 'right' },
                { key: 'rejected', label: 'Rechazados', align: 'right' },
                { key: 'confirmation_rate', label: 'Tasa Confirmación', align: 'right' },
              ]"
              :items="findingsByType.map(f => ({
                ...f,
                confirmation_rate: pct(f.confirmation_rate),
              }))"
            />
            <EmptyState v-else icon="TriangleAlert" title="Sin findings" description="Ejecuta validaciones para poblar" />
          </CardContent>
        </Card>
      </div>

      <!-- ═══ PLATFORMS TAB ═══ -->
      <div v-else-if="activeTab === 'platforms'" class="space-y-4 animate-fade-in">
        <Card>
          <CardHeader class="flex flex-row items-center justify-between">
            <CardTitle class="flex items-center gap-2">
              <Link2 class="h-4 w-4" /> Plataformas de Bug Bounty
            </CardTitle>
            <Button variant="outline" size="sm" @click="fetchAll" :disabled="platformsLoading">
              <RotateCcw :class="platformsLoading ? 'animate-spin' : ''" class="h-4 w-4" />
            </Button>
          </CardHeader>
          <CardContent class="p-0">
            <DataTable
              v-if="platforms.length > 0"
              :columns="[
                { key: 'name', label: 'Plataforma' },
                { key: 'connected', label: 'Estado' },
                { key: 'username', label: 'Usuario' },
                { key: 'earnings', label: 'Earnings', align: 'right' },
                { key: 'pending', label: 'Pendiente', align: 'right' },
                { key: 'last_sync', label: 'Último Sync' },
              ]"
              :items="platforms.map(p => ({
                ...p,
                connected: p.connected ? '🟢 Conectado' : '🔴 Desconectado',
                earnings: fmtCurrency(p.earnings),
                pending: fmtCurrency(p.pending),
                last_sync: p.last_sync ? new Date(p.last_sync).toLocaleString() : 'Nunca',
              }))"
            />
            <EmptyState v-else icon="Link2" title="Sin plataformas" description="Conecta HackerOne, Bugcrowd, Intigriti en Settings" />
          </CardContent>
        </Card>

        <!-- Platform Speed Detail -->
        <Card>
          <CardHeader>
            <CardTitle class="flex items-center gap-2">
              <Clock class="h-4 w-4" /> Velocidad de Payout (días promedio)
            </CardTitle>
          </CardHeader>
          <CardContent>
            <DataTable
              v-if="platformSpeedData.length > 0"
              :columns="platformSpeedColumns"
              :items="platformSpeedData"
            />
            <EmptyState v-else icon="Clock" title="Sin datos de velocidad" description="Registra payouts confirmados con fechas" />
          </CardContent>
        </Card>
      </div>

      <!-- ═══ PROGRESSIVE SCALING TAB ═══ -->
      <div v-else-if="activeTab === 'progressive-scaling'" class="space-y-6 animate-fade-in">
        <router-view />
      </div>

      <!-- ═══ SETTINGS TAB ═══ -->
      <div v-else-if="activeTab === 'settings'" class="space-y-6 animate-fade-in">
        <Card>
          <CardHeader>
            <CardTitle>Configuración de Capital Dashboard</CardTitle>
          </CardHeader>
          <CardContent class="space-y-4">
            <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div class="space-y-2">
                <label class="text-sm font-medium">Umbral EV Mínimo (USD/h)</label>
                <Input v-model.number="minEV" type="number" step="1" min="0" placeholder="0" />
              </div>
              <div class="space-y-2">
                <label class="text-sm font-medium">Targets por página</label>
                <Input :model-value="100" disabled />
              </div>
            </div>
            <div class="flex items-center gap-4">
              <label class="flex items-center gap-2 cursor-pointer">
                <input type="checkbox" class="rounded border-border" />
                <span class="text-sm">Auto-refresh cada 5 min</span>
              </label>
              <label class="flex items-center gap-2 cursor-pointer">
                <input type="checkbox" class="rounded border-border" />
                <span class="text-sm">Notificaciones de payouts nuevos</span>
              </label>
            </div>
          </CardContent>
        </Card>
      </div>

    </div>
  </div>
</template>

<style scoped>
/* Chart containers */
canvas {
  max-height: 300px;
}

/* Fade in animation */
.animate-fade-in {
  animation: fadeIn 0.2s ease-out;
}
@keyframes fadeIn {
  from { opacity: 0; transform: translateY(4px); }
  to { opacity: 1; transform: translateY(0); }
}

/* DataTable overrides */
:deep(.datatable-cell) {
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 200px;
}
:deep(.datatable-cell.platform) {
  max-width: 120px;
}
</style>