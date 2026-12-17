<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { api } from '@/lib/api'

interface LabStrategy {
  id?: string
  name?: string
  strategy_type?: string
  risk_level?: string
  active?: boolean
  paused?: boolean
}

interface LabData {
  phase?: string
  spec?: string
  loop_implemented?: boolean
  strategies_total?: number
  strategies?: LabStrategy[]
  capabilities?: {
    strategy_catalog?: boolean
    ma_crossover_backtest?: string
    adapters_registered?: Array<{ name?: string; enabled?: boolean; initialized?: boolean }>
  }
  errors?: string[]
}

interface BacktestResult {
  symbol?: string
  short_ma?: number
  long_ma?: number
  initial_capital?: number
  final_equity?: number
  total_return_pct?: number
  trades?: number
  time_in_market_pct?: number
  buy_and_hold_return_pct?: number
}

const data = ref<LabData | null>(null)
const loading = ref(false)
const error = ref<string | null>(null)

const symbol = ref('BTC/USD')
const shortMa = ref(20)
const longMa = ref(50)
const capital = ref(10000)
const running = ref(false)
const backtest = ref<BacktestResult | null>(null)
const backtestError = ref<string | null>(null)

async function load() {
  loading.value = true
  error.value = null
  try {
    data.value = await api.get<LabData>('/api/workspace/invest/lab')
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'Error cargando Income Lab'
  } finally {
    loading.value = false
  }
}

async function runBacktest() {
  running.value = true
  backtestError.value = null
  backtest.value = null
  try {
    const res = await api.post<{ success?: boolean; result?: BacktestResult; detail?: string }>(
      '/api/investment/backtest',
      { symbol: symbol.value, short_ma: shortMa.value, long_ma: longMa.value, initial_capital: capital.value },
    )
    if (res?.result) backtest.value = res.result
    else backtestError.value = res?.detail ?? 'Respuesta inesperada del backtest'
  } catch (e) {
    backtestError.value = e instanceof Error ? e.message : 'Error en backtest'
  } finally {
    running.value = false
  }
}

onMounted(load)
</script>

<template>
  <div class="space-y-4">
    <div class="flex items-center justify-between">
      <div>
        <h2 class="text-lg font-semibold">Income Lab</h2>
        <p class="text-xs text-muted-foreground">
          Investigación y simulación de estrategias — nunca opera con dinero real.
        </p>
      </div>
      <button class="rounded bg-surface-hover px-3 py-1 text-sm" :disabled="loading" @click="load">
        {{ loading ? 'Cargando…' : 'Actualizar' }}
      </button>
    </div>

    <p v-if="error" class="rounded bg-destructive/10 p-3 text-sm text-destructive">{{ error }}</p>

    <template v-if="data">
      <div class="rounded border border-warning/30 bg-warning/10 p-4">
        <div class="flex items-center gap-2">
          <span class="rounded bg-warning/20 px-2 py-0.5 text-xs font-medium text-warning">EN DESARROLLO</span>
          <span class="text-sm font-medium">Laboratorio completo: especificado, aún no implementado</span>
        </div>
        <p class="mt-2 text-xs text-muted-foreground">
          El ciclo Investigar → Evaluar → Simular → Comparar → Informar está especificado en
          <code>{{ data.spec }}</code> y en construcción. Hoy podés usar el catálogo de estrategias
          y el backtest determinista de medias móviles que sí está operativo.
        </p>
      </div>

      <div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <div class="rounded border border-border bg-surface p-4">
          <div class="text-xs text-muted-foreground">Estrategias en catálogo</div>
          <div class="mt-1 text-xl font-bold">{{ data.strategies_total ?? 0 }}</div>
        </div>
        <div class="rounded border border-border bg-surface p-4">
          <div class="text-xs text-muted-foreground">Adaptadores registrados</div>
          <div class="mt-1 text-xl font-bold">{{ data.capabilities?.adapters_registered?.length ?? 0 }}</div>
        </div>
        <div class="rounded border border-border bg-surface p-4">
          <div class="text-xs text-muted-foreground">Loop autónomo</div>
          <div class="mt-1 text-lg font-bold text-warning">{{ data.loop_implemented ? 'Activo' : 'No implementado' }}</div>
        </div>
        <div class="rounded border border-border bg-surface p-4">
          <div class="text-xs text-muted-foreground">Backtest MA-crossover</div>
          <div class="mt-1 text-lg font-bold text-success">Disponible</div>
        </div>
      </div>

      <div class="grid gap-4 lg:grid-cols-2">
        <div class="rounded border border-border bg-surface p-4">
          <h3 class="mb-2 text-sm font-semibold">Backtest — cruce de medias móviles</h3>
          <p class="mb-3 text-xs text-muted-foreground">
            Simulación determinista sobre datos reales del exchange (CCXT). Resultado simulado —
            no es una predicción ni ingreso.
          </p>
          <div class="grid grid-cols-2 gap-2 sm:grid-cols-4">
            <label class="col-span-2 text-xs text-muted-foreground">
              Símbolo
              <input
                v-model="symbol"
                type="text"
                class="mt-1 w-full rounded border border-border bg-background px-2 py-1.5 text-sm text-foreground"
                placeholder="BTC/USD"
              />
            </label>
            <label class="text-xs text-muted-foreground">
              MA corta
              <input
                v-model.number="shortMa"
                type="number"
                min="1"
                class="mt-1 w-full rounded border border-border bg-background px-2 py-1.5 text-sm text-foreground"
              />
            </label>
            <label class="text-xs text-muted-foreground">
              MA larga
              <input
                v-model.number="longMa"
                type="number"
                min="2"
                class="mt-1 w-full rounded border border-border bg-background px-2 py-1.5 text-sm text-foreground"
              />
            </label>
            <label class="col-span-2 text-xs text-muted-foreground">
              Capital inicial (simulado, USD)
              <input
                v-model.number="capital"
                type="number"
                min="1"
                class="mt-1 w-full rounded border border-border bg-background px-2 py-1.5 text-sm text-foreground"
              />
            </label>
            <div class="col-span-2 flex items-end">
              <button
                class="w-full rounded bg-primary px-3 py-1.5 text-sm font-medium text-primary-foreground disabled:opacity-50"
                :disabled="running || !symbol || shortMa >= longMa"
                @click="runBacktest"
              >
                {{ running ? 'Simulando…' : 'Simular' }}
              </button>
            </div>
          </div>
          <p v-if="shortMa >= longMa" class="mt-1 text-xs text-destructive">MA corta debe ser menor que MA larga.</p>

          <p v-if="backtestError" class="mt-3 rounded bg-destructive/10 p-2 text-xs text-destructive">{{ backtestError }}</p>
          <div v-if="backtest" class="mt-3 grid grid-cols-2 gap-2 text-sm sm:grid-cols-3">
            <div class="rounded bg-background p-2">
              <div class="text-xs text-muted-foreground">Retorno total</div>
              <div
                class="font-bold"
                :class="(backtest.total_return_pct ?? 0) >= 0 ? 'text-success' : 'text-destructive'"
              >
                {{ backtest.total_return_pct }}%
              </div>
            </div>
            <div class="rounded bg-background p-2">
              <div class="text-xs text-muted-foreground">Buy &amp; hold</div>
              <div class="font-bold">{{ backtest.buy_and_hold_return_pct }}%</div>
            </div>
            <div class="rounded bg-background p-2">
              <div class="text-xs text-muted-foreground">Trades</div>
              <div class="font-bold">{{ backtest.trades }}</div>
            </div>
            <div class="rounded bg-background p-2">
              <div class="text-xs text-muted-foreground">Equity final</div>
              <div class="font-bold">${{ backtest.final_equity }}</div>
            </div>
            <div class="rounded bg-background p-2">
              <div class="text-xs text-muted-foreground">Tiempo en mercado</div>
              <div class="font-bold">{{ backtest.time_in_market_pct }}%</div>
            </div>
            <div class="rounded bg-background p-2">
              <div class="text-xs text-muted-foreground">Parámetros</div>
              <div class="text-xs font-bold">{{ backtest.short_ma }}/{{ backtest.long_ma }} · {{ backtest.symbol }}</div>
            </div>
          </div>
        </div>

        <div class="rounded border border-border bg-surface p-4">
          <h3 class="mb-2 text-sm font-semibold">Catálogo de estrategias</h3>
          <div v-if="data.strategies?.length" class="space-y-1.5">
            <div
              v-for="s in data.strategies"
              :key="s.id"
              class="flex items-center justify-between rounded border border-border bg-background px-3 py-2 text-sm"
            >
              <div>
                <span class="font-medium">{{ s.name ?? s.id }}</span>
                <span class="ml-2 text-xs text-muted-foreground">{{ s.strategy_type }}</span>
              </div>
              <div class="flex items-center gap-2">
                <span
                  class="rounded px-1.5 py-0.5 text-xs"
                  :class="{
                    'bg-destructive/20 text-destructive': s.risk_level === 'high',
                    'bg-warning/20 text-warning': s.risk_level === 'moderate',
                    'bg-success/20 text-success': s.risk_level === 'low',
                  }"
                >{{ s.risk_level ?? '—' }}</span>
                <span class="text-xs text-muted-foreground">{{ s.active ? 'activa' : s.paused ? 'pausada' : 'inactiva' }}</span>
              </div>
            </div>
          </div>
          <p v-else class="text-xs text-muted-foreground">Sin estrategias registradas.</p>

          <h3 class="mb-2 mt-4 text-sm font-semibold">Adaptadores</h3>
          <div v-if="data.capabilities?.adapters_registered?.length" class="space-y-1">
            <div
              v-for="a in data.capabilities.adapters_registered"
              :key="a.name"
              class="flex items-center justify-between rounded bg-background px-3 py-1.5 text-xs"
            >
              <span class="font-medium">{{ a.name }}</span>
              <span :class="a.initialized ? 'text-success' : 'text-muted-foreground'">
                {{ a.initialized ? 'inicializado' : a.enabled ? 'registrado' : 'deshabilitado' }}
              </span>
            </div>
          </div>
        </div>
      </div>
    </template>
    <p v-else-if="loading" class="text-sm text-muted-foreground">Cargando…</p>
  </div>
</template>
