<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { api } from '@/lib/api'

interface StrategyStat {
  sharpe?: number
  win_rate?: number
  profit_factor?: number
  total_trades?: number
  unhedged_trades?: number
  incomplete_trades?: number
  current_drawdown_pct?: number
  max_drawdown_pct?: number
  is_drawdown?: boolean
  should_pause?: boolean
  is_healthy?: boolean
}

interface Attribution {
  key?: { strategy_id?: string }
  total_trades?: number
  net_pnl_complete?: number
  gross_pnl_complete?: number
  win_rate_explicit?: number | null
  excluded_reasons?: Record<string, number>
}

interface TradeEvent {
  timestamp?: string
  event_type?: string
  strategy_id?: string
  [k: string]: unknown
}

interface TradesData {
  status?: {
    total_capital?: number
    deployed?: number
    available?: number
    paused?: boolean
    active_strategies?: string[]
    paused_strategies?: string[]
    summary?: {
      total_trades?: number
      winning_trades?: number
      incomplete_trades?: number
      total_pnl?: number
      win_rate?: number
      data_trust?: string
      strategies?: Record<string, StrategyStat>
    }
  }
  metrics?: { strategies?: Record<string, StrategyStat> }
  attribution?: Attribution[]
  pnl_chart?: Array<Record<string, unknown>>
  events?: TradeEvent[]
  provenance?: { level?: string; trades?: number }
  errors?: string[]
}

const data = ref<TradesData | null>(null)
const loading = ref(false)
const error = ref<string | null>(null)

const pct = (v?: number | null) => (v == null ? '—' : `${(v * 100).toFixed(1)}%`)
const money = (v?: number | null) => (v == null ? '—' : `$${Number(v).toFixed(2)}`)

async function load() {
  loading.value = true
  error.value = null
  try {
    data.value = await api.get<TradesData>('/api/workspace/invest/trades')
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'Error cargando trades'
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<template>
  <div class="space-y-4">
    <div class="flex items-center justify-between">
      <div>
        <h2 class="text-lg font-semibold">Trades</h2>
        <p class="text-xs text-muted-foreground">
          Resultados del InvestmentManager — simulación/paper, nunca ingreso cobrado.
        </p>
      </div>
      <button class="rounded bg-surface-hover px-3 py-1 text-sm" :disabled="loading" @click="load">
        {{ loading ? 'Cargando…' : 'Actualizar' }}
      </button>
    </div>

    <p v-if="error" class="rounded bg-destructive/10 p-3 text-sm text-destructive">{{ error }}</p>
    <div v-if="data?.errors?.length" class="rounded bg-warning/10 p-3 text-sm text-warning">
      <div class="font-medium">Errores parciales:</div>
      <ul class="mt-1 list-inside list-disc text-xs">
        <li v-for="(e, i) in data.errors" :key="i">{{ e }}</li>
      </ul>
    </div>

    <template v-if="data?.status">
      <div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <div class="rounded border border-border bg-surface p-4">
          <div class="text-xs text-muted-foreground">Estado global</div>
          <div class="mt-1 text-lg font-bold" :class="data.status.paused ? 'text-warning' : 'text-success'">
            {{ data.status.paused ? 'Pausado' : 'Activo' }}
          </div>
          <div class="text-xs text-muted-foreground">
            Capital: ${{ data.status.total_capital ?? 0 }} · Desplegado: ${{ data.status.deployed ?? 0 }}
          </div>
        </div>
        <div class="rounded border border-border bg-surface p-4">
          <div class="text-xs text-muted-foreground">Trades totales</div>
          <div class="mt-1 text-xl font-bold">{{ data.status.summary?.total_trades ?? 0 }}</div>
          <div class="text-xs text-muted-foreground">
            Ganadores: {{ data.status.summary?.winning_trades ?? 0 }}
            <template v-if="data.status.summary?.incomplete_trades">
              · incompletos: {{ data.status.summary.incomplete_trades }}
            </template>
          </div>
        </div>
        <div class="rounded border border-border bg-surface p-4">
          <div class="text-xs text-muted-foreground">Win rate</div>
          <div class="mt-1 text-xl font-bold">{{ pct(data.status.summary?.win_rate) }}</div>
        </div>
        <div class="rounded border border-border bg-surface p-4">
          <div class="text-xs text-muted-foreground">PnL total (bruto registrado)</div>
          <div
            class="mt-1 text-xl font-bold"
            :class="(data.status.summary?.total_pnl ?? 0) >= 0 ? 'text-success' : 'text-destructive'"
          >
            {{ money(data.status.summary?.total_pnl) }}
          </div>
          <div class="text-xs text-muted-foreground">
            trust: {{ data.status.summary?.data_trust ?? '—' }} · provenance: {{ data.provenance?.level ?? '—' }}
          </div>
        </div>
      </div>

      <div v-if="data.attribution?.length" class="rounded border border-border bg-surface p-4">
        <h3 class="mb-2 text-sm font-semibold">Atribución por estrategia</h3>
        <table class="w-full text-sm">
          <thead>
            <tr class="text-left text-xs text-muted-foreground">
              <th class="pb-1">Estrategia</th>
              <th class="pb-1 text-right">Trades</th>
              <th class="pb-1 text-right">PnL neto completo</th>
              <th class="pb-1 text-right">Win rate</th>
              <th class="pb-1 text-right">Excluidos</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="a in data.attribution" :key="a.key?.strategy_id" class="border-t border-border/50">
              <td class="py-1.5 font-medium">{{ a.key?.strategy_id ?? '—' }}</td>
              <td class="py-1.5 text-right">{{ a.total_trades ?? 0 }}</td>
              <td
                class="py-1.5 text-right font-medium"
                :class="(a.net_pnl_complete ?? 0) >= 0 ? 'text-success' : 'text-destructive'"
              >
                {{ money(a.net_pnl_complete) }}
              </td>
              <td class="py-1.5 text-right">{{ pct(a.win_rate_explicit) }}</td>
              <td class="py-1.5 text-right text-xs text-muted-foreground">
                <template v-if="a.excluded_reasons">
                  {{ Object.entries(a.excluded_reasons).map(([k, v]) => `${k}:${v}`).join(', ') }}
                </template>
                <template v-else>—</template>
              </td>
            </tr>
          </tbody>
        </table>
        <p class="mt-2 text-xs text-muted-foreground">
          "PnL neto completo" solo suma trades con moneda declarada — los excluidos se muestran con su razón.
        </p>
      </div>

      <div v-if="data.metrics?.strategies && Object.keys(data.metrics.strategies).length" class="rounded border border-border bg-surface p-4">
        <h3 class="mb-2 text-sm font-semibold">Métricas por estrategia</h3>
        <div class="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          <div
            v-for="(s, id) in data.metrics.strategies"
            :key="id"
            class="rounded border border-border bg-background p-3"
          >
            <div class="flex items-center justify-between">
              <span class="text-sm font-medium">{{ id }}</span>
              <span
                class="rounded px-1.5 py-0.5 text-xs"
                :class="s.is_healthy ? 'bg-success/20 text-success' : 'bg-destructive/20 text-destructive'"
              >
                {{ s.should_pause ? 'pausar' : s.is_healthy ? 'sana' : 'revisar' }}
              </span>
            </div>
            <div class="mt-1 grid grid-cols-3 gap-1 text-xs text-muted-foreground">
              <span>Sharpe <b class="text-foreground">{{ s.sharpe ?? '—' }}</b></span>
              <span>Win <b class="text-foreground">{{ pct(s.win_rate) }}</b></span>
              <span>PF <b class="text-foreground">{{ s.profit_factor ?? '—' }}</b></span>
              <span>Trades <b class="text-foreground">{{ s.total_trades ?? 0 }}</b></span>
              <span>DD actual <b class="text-foreground">{{ s.current_drawdown_pct ?? 0 }}%</b></span>
              <span>DD máx <b class="text-foreground">{{ s.max_drawdown_pct ?? 0 }}%</b></span>
            </div>
          </div>
        </div>
      </div>

      <div v-if="data.events?.length" class="rounded border border-border bg-surface p-4">
        <h3 class="mb-2 text-sm font-semibold">Eventos recientes</h3>
        <ul class="space-y-1 text-xs">
          <li v-for="(ev, i) in data.events" :key="i" class="flex gap-2 text-muted-foreground">
            <span class="shrink-0">{{ ev.timestamp ?? '—' }}</span>
            <span class="shrink-0 font-medium text-foreground">{{ ev.event_type ?? 'event' }}</span>
            <span>{{ ev.strategy_id ?? '' }}</span>
          </li>
        </ul>
      </div>
      <p v-else-if="data" class="text-xs text-muted-foreground">Sin eventos recientes registrados.</p>
    </template>
    <p v-else-if="loading" class="text-sm text-muted-foreground">Cargando…</p>
  </div>
</template>
