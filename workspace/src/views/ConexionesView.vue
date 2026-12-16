<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { api } from '@/lib/api'

interface ConnectionAccount {
  provider?: string
  domain?: string
  status?: string
  [key: string]: unknown
}

interface Connections {
  accounts?: ConnectionAccount[]
  by_domain?: Record<string, string[]>
}

interface Patrimony {
  totals?: Record<string, unknown>
  accounts?: { provider?: string; domain?: string; balance?: number | string | null; currency?: string }[]
  distribution?: Record<string, unknown>
  history?: unknown[]
  errors?: string[]
  [key: string]: unknown
}

const DOMAIN_LABELS: Record<string, string> = {
  broker_ar: 'Brokers Argentina',
  broker_global: 'Brokers globales',
  wallet: 'Wallets',
  exchange: 'Exchanges',
  prediction_market: 'Mercados de predicción',
  fintech: 'Fintech / AR',
  opportunity: 'Oportunidades',
}

const connections = ref<Connections | null>(null)
const patrimony = ref<Patrimony | null>(null)
const loading = ref(false)
const error = ref<string | null>(null)

async function load() {
  loading.value = true
  error.value = null
  try {
    const [c, p] = await Promise.all([
      api.get<Connections>('/api/workspace/invest/connections').catch(() => null),
      api.get<Patrimony>('/api/workspace/invest/patrimony', { record: false }).catch(() => null),
    ])
    connections.value = c
    patrimony.value = p
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'Error cargando conexiones'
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
        <h2 class="text-lg font-semibold">Conexiones</h2>
        <p class="text-xs text-muted-foreground">
          Cuentas conectadas y patrimonio unificado. Solo lectura — nunca se solicitan claves privadas.
        </p>
      </div>
      <button class="rounded bg-surface-hover px-3 py-1 text-sm" :disabled="loading" @click="load">
        Actualizar
      </button>
    </div>

    <p v-if="error" class="rounded bg-destructive/10 p-3 text-sm text-destructive">{{ error }}</p>
    <p v-if="loading" class="text-sm text-muted-foreground">Cargando…</p>

    <div v-if="patrimony?.totals" class="rounded border border-border bg-surface p-4">
      <h3 class="mb-2 text-sm font-semibold">Patrimonio total</h3>
      <pre class="max-h-48 overflow-auto text-xs text-muted-foreground">{{
        JSON.stringify(patrimony.totals, null, 2)
      }}</pre>
    </div>

    <div v-if="connections?.by_domain && Object.keys(connections.by_domain).length" class="space-y-3">
      <h3 class="text-sm font-semibold">Cuentas por dominio</h3>
      <div class="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
        <div
          v-for="(providers, domain) in connections.by_domain"
          :key="domain"
          class="rounded border border-border bg-surface p-3"
        >
          <div class="text-sm font-medium">{{ DOMAIN_LABELS[domain] ?? domain }}</div>
          <div class="mt-1 flex flex-wrap gap-1">
            <span
              v-for="p in providers"
              :key="p"
              class="rounded bg-surface-hover px-1.5 py-0.5 text-xs text-muted-foreground"
            >
              {{ p }}
            </span>
          </div>
        </div>
      </div>
    </div>

    <div v-if="connections?.accounts?.length" class="space-y-2">
      <h3 class="text-sm font-semibold">Detalle de cuentas</h3>
      <table class="w-full text-sm">
        <thead>
          <tr class="border-b border-border text-left text-xs text-muted-foreground">
            <th class="py-2 pr-3">Proveedor</th>
            <th class="py-2 pr-3">Dominio</th>
            <th class="py-2 pr-3">Estado</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(a, i) in connections.accounts" :key="i" class="border-b border-border/50">
            <td class="py-2 pr-3">{{ a.provider ?? '—' }}</td>
            <td class="py-2 pr-3 text-muted-foreground">{{ DOMAIN_LABELS[a.domain ?? ''] ?? a.domain ?? '—' }}</td>
            <td class="py-2 pr-3">
              <span
                class="rounded px-1.5 py-0.5 text-xs"
                :class="a.status === 'connected' || a.status === 'active' ? 'bg-success/20 text-success' : 'bg-warning/20 text-warning'"
              >
                {{ a.status ?? 'desconocido' }}
              </span>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <p v-if="!loading && !connections?.accounts?.length && !patrimony?.totals" class="text-sm text-muted-foreground">
      No hay conexiones configuradas todavía. Los conectores financieros se agregan desde el Connection Manager.
    </p>
  </div>
</template>
