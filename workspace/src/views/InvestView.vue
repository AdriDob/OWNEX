<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'

import { api } from '@/lib/api'

interface AccountCard {
  name?: string
  title?: string
  type?: string
  provenance?: string
  provenance_label?: string
  balance?: number | string | null
  currency?: string
  status?: string
  last_sync?: string | null
}

interface InvestSummary {
  accounts?: AccountCard[]
  totals?: Record<string, unknown>
  provenance?: string
}

interface Portfolio {
  snapshot?: {
    total_capital?: number
    deployed?: number
    available?: number
    total_pnl?: number
    total_pnl_pct?: number
    deployment_rate?: number
    strategies?: Record<string, {
      strategy_id?: string
      allocated_usd?: number
      deployed_usd?: number
      pnl_usd?: number
      roi_pct?: number
    }>
  }
  exposure?: Record<string, unknown>
  strategies?: unknown[]
  errors?: string[]
}

type InvestTab = 'cuentas' | 'portfolio'

const props = defineProps<{ fixedTab?: InvestTab }>()

interface Patrimony {
  totals_by_currency?: Record<string, number>
  available_capital?: Record<string, number>
  usd_equivalent?: { total_usd?: number }
}

const tab = ref<InvestTab>(props.fixedTab ?? 'cuentas')
const summary = ref<InvestSummary | null>(null)
const patrimony = ref<Patrimony | null>(null)
const portfolio = ref<Portfolio | null>(null)
const loading = ref(false)
const error = ref<string | null>(null)

async function loadPortfolio() {
  loading.value = true
  error.value = null
  try {
    portfolio.value = await api.get<Portfolio>('/api/workspace/invest/portfolio')
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'Error cargando portfolio'
  } finally {
    loading.value = false
  }
}

function selectTab(t: InvestTab) {
  tab.value = t
  if (t === 'cuentas' && !summary.value) void loadSummary()
  if (t === 'portfolio' && !portfolio.value) void loadPortfolio()
}

watch(
  () => props.fixedTab,
  (t) => {
    if (t && t !== tab.value) selectTab(t)
  },
)

async function loadSummary() {
  loading.value = true
  error.value = null
  try {
    const [s, p] = await Promise.all([
      api.get<InvestSummary>('/api/workspace/invest/summary'),
      api.get<Patrimony>('/api/workspace/invest/patrimony').catch(() => null),
    ])
    summary.value = s
    patrimony.value = p
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'Error cargando Invest'
  } finally {
    loading.value = false
  }
}

onMounted(() => selectTab(tab.value))
</script>

<template>
  <div class="space-y-4">
    <div class="flex items-center gap-2">
      <template v-if="!fixedTab">
        <button
          v-for="t in (['cuentas', 'portfolio'] as const)"
          :key="t"
          class="rounded px-3 py-1.5 text-sm capitalize transition-colors"
          :class="tab === t ? 'bg-primary/20 text-foreground' : 'text-muted-foreground hover:bg-surface-hover'"
          @click="selectTab(t)"
        >
          {{ t === 'cuentas' ? 'Overview' : 'Portfolio' }}
        </button>
      </template>
      <span v-else class="text-sm font-semibold text-muted-foreground">
        {{ fixedTab === 'cuentas' ? 'Overview' : 'Portfolio' }}
      </span>
      <span v-if="loading" class="ml-auto text-xs text-muted-foreground">Cargando…</span>
    </div>

    <p v-if="error" class="rounded bg-destructive/10 p-3 text-sm text-destructive">{{ error }}</p>

    <template v-if="tab === 'cuentas'">
      <p v-if="!loading && !summary" class="text-sm text-muted-foreground">Sin datos de invest disponibles.</p>
      <template v-else-if="summary">
      <div v-if="patrimony" class="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
        <span class="rounded border border-border bg-surface px-2 py-1">
          Patrimonio:
          <span class="text-foreground font-medium">
            <template v-if="patrimony.usd_equivalent?.total_usd">
              ${patrimony.usd_equivalent.total_usd }} USD
            </template>
            <template v-else>
              <template v-for="(v, c) in patrimony.totals_by_currency" :key="c">{{ v }} {{ c }} </template>
            </template>
          </span>
        </span>
        <span class="rounded border border-border bg-surface px-2 py-1">
          Disponible:
          <span class="text-foreground font-medium">
            <template v-for="(v, c) in patrimony.available_capital" :key="c">{{ v }} {{ c }} </template>
          </span>
        </span>
      </div>
      <div v-if="summary.accounts?.length" class="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        <div
          v-for="(acc, i) in summary.accounts"
          :key="i"
          class="rounded border border-border bg-surface p-4"
        >
          <div class="flex items-center justify-between">
            <span class="text-sm font-medium">{{ acc.title ?? acc.name ?? acc.type ?? 'Cuenta' }}</span>
            <span
              class="rounded px-1.5 py-0.5 text-xs"
              :class="acc.provenance === 'external_api' ? 'bg-success/20 text-success' : 'bg-warning/20 text-warning'"
            >
              {{ acc.provenance_label ?? acc.provenance ?? 'UNKNOWN' }}
            </span>
          </div>
          <div class="mt-2 text-xl font-bold">
            {{ acc.balance ?? '—' }}
            <span v-if="acc.currency" class="text-sm font-normal text-muted-foreground">{{ acc.currency }}</span>
          </div>
          <div class="mt-1 text-xs text-muted-foreground">
            {{ acc.type ?? '' }} · {{ acc.status ?? 'sin estado' }} · sync: {{ acc.last_sync ?? '—' }}
          </div>
        </div>
      </div>
      <p v-else class="text-sm text-muted-foreground">
        No hay cuentas conectadas. Los balances solo se muestran con procedencia verificada.
      </p>
      </template>
    </template>

    <div v-if="tab === 'portfolio' && !loading && portfolio" class="space-y-4">
      <div v-if="portfolio.errors?.length" class="rounded bg-warning/10 p-3 text-sm text-warning">
        <div class="font-medium">Errores parciales:</div>
        <ul class="mt-1 list-inside list-disc text-xs">
          <li v-for="(e, i) in portfolio.errors" :key="i">{{ e }}</li>
        </ul>
      </div>

      <div v-if="portfolio.snapshot" class="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <div class="rounded border border-border bg-surface p-4">
          <div class="text-xs text-muted-foreground">Capital total</div>
          <div class="mt-1 text-xl font-bold">${{ portfolio.snapshot.total_capital ?? '—' }}</div>
        </div>
        <div class="rounded border border-border bg-surface p-4">
          <div class="text-xs text-muted-foreground">Desplegado</div>
          <div class="mt-1 text-xl font-bold">${{ portfolio.snapshot.deployed ?? '—' }}</div>
          <div class="text-xs text-muted-foreground">{{ portfolio.snapshot.deployment_rate ?? '—' }}% deployment</div>
        </div>
        <div class="rounded border border-border bg-surface p-4">
          <div class="text-xs text-muted-foreground">Disponible</div>
          <div class="mt-1 text-xl font-bold">${{ portfolio.snapshot.available ?? '—' }}</div>
        </div>
        <div class="rounded border border-border bg-surface p-4">
          <div class="text-xs text-muted-foreground">PnL total</div>
          <div
            class="mt-1 text-xl font-bold"
            :class="(portfolio.snapshot.total_pnl ?? 0) >= 0 ? 'text-success' : 'text-destructive'"
          >
            ${{ portfolio.snapshot.total_pnl ?? '—' }}
          </div>
          <div class="text-xs text-muted-foreground">{{ portfolio.snapshot.total_pnl_pct ?? '—' }}%</div>
        </div>
      </div>

      <div v-if="portfolio.snapshot?.strategies && Object.keys(portfolio.snapshot.strategies).length" class="space-y-2">
        <h3 class="text-sm font-semibold">Estrategias</h3>
        <div class="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          <div
            v-for="(s, id) in portfolio.snapshot.strategies"
            :key="id"
            class="rounded border border-border bg-surface p-3"
          >
            <div class="flex items-center justify-between">
              <span class="text-sm font-medium">{{ s.strategy_id ?? id }}</span>
              <span
                class="text-xs font-medium"
                :class="(s.pnl_usd ?? 0) >= 0 ? 'text-success' : 'text-destructive'"
              >
                ${{ s.pnl_usd ?? 0 }} ({{ s.roi_pct ?? 0 }}%)
              </span>
            </div>
            <div class="mt-1 text-xs text-muted-foreground">
              Asignado: ${{ s.allocated_usd ?? 0 }} · Desplegado: ${{ s.deployed_usd ?? 0 }}
            </div>
          </div>
        </div>
      </div>

      <div v-if="portfolio.exposure" class="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
        <span
          v-for="(v, k) in portfolio.exposure"
          :key="k"
          class="rounded border border-border bg-surface px-2 py-0.5"
        >
          {{ k }}: <span class="text-foreground">{{ typeof v === 'boolean' ? (v ? 'sí' : 'no') : v }}</span>
        </span>
      </div>
      <p class="text-xs text-muted-foreground">
        Snapshot del InvestmentManager — estado interno del motor de estrategias.
      </p>
    </div>
    <p v-if="tab === 'portfolio' && loading" class="text-sm text-muted-foreground">Cargando…</p>
  </div>
</template>
