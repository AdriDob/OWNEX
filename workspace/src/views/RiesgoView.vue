<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { api } from '@/lib/api'

interface RiskData {
  exposure?: {
    high_risk_deployed?: number
    max_allowed?: number
    within_limit?: boolean
    total_capital?: number
  }
  allocation?: Record<string, unknown>
  config?: {
    total_capital_usd?: number
    max_high_risk_pct?: number
    max_speculative_pct?: number
    emergency_reserve_pct?: number
    auto_rebalance?: boolean
    rebalance_threshold_pct?: number
    min_strategy_allocation_usd?: number
  }
  paused?: boolean
  active_strategies?: string[]
  paused_strategies?: string[]
  errors?: string[]
}

const data = ref<RiskData | null>(null)
const loading = ref(false)
const error = ref<string | null>(null)

async function load() {
  loading.value = true
  error.value = null
  try {
    data.value = await api.get<RiskData>('/api/workspace/invest/risk')
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'Error cargando riesgo'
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
        <h2 class="text-lg font-semibold">Riesgo</h2>
        <p class="text-xs text-muted-foreground">
          Límites de exposición y configuración de asignación del InvestmentManager.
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

    <template v-if="data">
      <div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <div class="rounded border border-border bg-surface p-4">
          <div class="text-xs text-muted-foreground">Estado global</div>
          <div class="mt-1 text-lg font-bold" :class="data.paused ? 'text-warning' : 'text-success'">
            {{ data.paused ? 'Pausado' : 'Operativo' }}
          </div>
        </div>
        <div class="rounded border border-border bg-surface p-4">
          <div class="text-xs text-muted-foreground">Capital configurado</div>
          <div class="mt-1 text-xl font-bold">${{ data.config?.total_capital_usd ?? 0 }}</div>
        </div>
        <div class="rounded border border-border bg-surface p-4">
          <div class="text-xs text-muted-foreground">Alto riesgo desplegado</div>
          <div class="mt-1 text-xl font-bold">
            ${{ data.exposure?.high_risk_deployed ?? 0 }}
            <span class="text-sm font-normal text-muted-foreground">/ máx ${{ data.exposure?.max_allowed ?? 0 }}</span>
          </div>
        </div>
        <div class="rounded border border-border bg-surface p-4">
          <div class="text-xs text-muted-foreground">Dentro del límite</div>
          <div
            class="mt-1 text-lg font-bold"
            :class="data.exposure?.within_limit ? 'text-success' : 'text-destructive'"
          >
            {{ data.exposure?.within_limit ? 'Sí' : 'NO' }}
          </div>
        </div>
      </div>

      <div class="grid gap-4 lg:grid-cols-2">
        <div class="rounded border border-border bg-surface p-4">
          <h3 class="mb-2 text-sm font-semibold">Límites de riesgo</h3>
          <dl class="space-y-1.5 text-sm">
            <div class="flex justify-between">
              <dt class="text-muted-foreground">Máx. alto riesgo</dt>
              <dd class="font-medium">{{ data.config?.max_high_risk_pct ?? '—' }}%</dd>
            </div>
            <div class="flex justify-between">
              <dt class="text-muted-foreground">Máx. especulativo</dt>
              <dd class="font-medium">{{ data.config?.max_speculative_pct ?? '—' }}%</dd>
            </div>
            <div class="flex justify-between">
              <dt class="text-muted-foreground">Reserva de emergencia</dt>
              <dd class="font-medium">{{ data.config?.emergency_reserve_pct ?? '—' }}%</dd>
            </div>
            <div class="flex justify-between">
              <dt class="text-muted-foreground">Auto-rebalance</dt>
              <dd class="font-medium">{{ data.config?.auto_rebalance ? 'sí' : 'no' }}</dd>
            </div>
            <div class="flex justify-between">
              <dt class="text-muted-foreground">Umbral rebalanceo</dt>
              <dd class="font-medium">{{ data.config?.rebalance_threshold_pct ?? '—' }}%</dd>
            </div>
            <div class="flex justify-between">
              <dt class="text-muted-foreground">Asignación mínima por estrategia</dt>
              <dd class="font-medium">${{ data.config?.min_strategy_allocation_usd ?? '—' }}</dd>
            </div>
          </dl>
          <p class="mt-3 text-xs text-muted-foreground">
            Los límites se aplican en el motor de inversión. El kill switch global
            (pausar/reanudar todo) está disponible vía API pero no se expone aquí
            para evitar acciones irreversibles desde esta vista.
          </p>
        </div>

        <div class="rounded border border-border bg-surface p-4">
          <h3 class="mb-2 text-sm font-semibold">Estrategias</h3>
          <div class="mb-2 text-xs text-muted-foreground">
            Activas: {{ data.active_strategies?.length ?? 0 }} · Pausadas: {{ data.paused_strategies?.length ?? 0 }}
          </div>
          <div v-if="data.active_strategies?.length" class="mb-2">
            <div class="mb-1 text-xs font-medium text-success">Activas</div>
            <div class="flex flex-wrap gap-1">
              <span
                v-for="s in data.active_strategies"
                :key="s"
                class="rounded bg-success/15 px-2 py-0.5 text-xs text-success"
              >{{ s }}</span>
            </div>
          </div>
          <div v-if="data.paused_strategies?.length">
            <div class="mb-1 text-xs font-medium text-warning">Pausadas</div>
            <div class="flex flex-wrap gap-1">
              <span
                v-for="s in data.paused_strategies"
                :key="s"
                class="rounded bg-warning/15 px-2 py-0.5 text-xs text-warning"
              >{{ s }}</span>
            </div>
          </div>
          <p v-if="!data.active_strategies?.length && !data.paused_strategies?.length" class="text-xs text-muted-foreground">
            Ninguna estrategia activa ni pausada en este momento.
          </p>
        </div>
      </div>
    </template>
  </div>
</template>
