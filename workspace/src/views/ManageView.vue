<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'

import { api } from '@/lib/api'

interface Budget {
  category?: string
  allocated?: string | number
  spent?: string | number
  period?: string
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

interface ManageSummary {
  capital?: Record<string, unknown>
  budgets?: Budget[]
  transaction_count?: number
  freedom?: Record<string, unknown>
  errors?: string[]
}

type ManageTab = 'resumen' | 'transacciones' | 'presupuestos'

const props = defineProps<{ fixedTab?: ManageTab }>()

const tab = ref<ManageTab>(props.fixedTab ?? 'resumen')
const summary = ref<ManageSummary | null>(null)
const transactions = ref<Transaction[]>([])
const budgets = ref<Budget[]>([])
const loading = ref(false)
const error = ref<string | null>(null)

async function loadSummary() {
  loading.value = true
  error.value = null
  try {
    const [s, b] = await Promise.all([
      api.get<ManageSummary>('/api/workspace/manage/summary'),
      api.get<{ budgets?: Budget[] }>('/api/workspace/manage/budgets'),
    ])
    summary.value = s
    budgets.value = b.budgets ?? s.budgets ?? []
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'Error cargando Manage'
  } finally {
    loading.value = false
  }
}

async function loadTransactions() {
  loading.value = true
  error.value = null
  try {
    const res = await api.get<{ transactions?: Transaction[] }>('/api/workspace/manage/transactions', { limit: 100 })
    transactions.value = res.transactions ?? []
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'Error cargando transacciones'
  } finally {
    loading.value = false
  }
}

function selectTab(t: ManageTab) {
  tab.value = t
  if (t === 'resumen' && !summary.value) void loadSummary()
  if (t === 'transacciones' && !transactions.value.length) void loadTransactions()
  if (t === 'presupuestos' && !budgets.value.length) void loadSummary()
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
  <div class="space-y-4">
    <div class="flex items-center gap-2">
      <template v-if="!fixedTab">
        <button
          v-for="t in (['resumen', 'transacciones', 'presupuestos'] as const)"
          :key="t"
          class="rounded px-3 py-1.5 text-sm capitalize transition-colors"
          :class="tab === t ? 'bg-primary/20 text-foreground' : 'text-muted-foreground hover:bg-surface-hover'"
          @click="selectTab(t)"
        >
          {{ t === 'resumen' ? 'Resumen' : t === 'transacciones' ? 'Transacciones' : 'Presupuestos' }}
        </button>
      </template>
      <span v-else class="text-sm font-semibold text-muted-foreground">
        {{ fixedTab === 'resumen' ? 'Resumen' : fixedTab === 'transacciones' ? 'Ledger' : 'Presupuesto' }}
      </span>
      <span v-if="loading" class="ml-auto text-xs text-muted-foreground">Cargando…</span>
    </div>

    <p v-if="error" class="rounded bg-destructive/10 p-3 text-sm text-destructive">{{ error }}</p>

    <div v-if="tab === 'resumen' && !loading && summary" class="space-y-4">
      <div v-if="summary.errors?.length" class="rounded bg-warning/10 p-3 text-sm text-warning">
        <div class="font-medium">Fuentes con error (datos parciales):</div>
        <ul class="mt-1 list-inside list-disc text-xs">
          <li v-for="(e, i) in summary.errors" :key="i">{{ e }}</li>
        </ul>
      </div>

      <div v-if="summary.capital" class="rounded border border-border bg-surface p-4">
        <h3 class="mb-2 text-sm font-semibold">Capital unificado</h3>
        <pre class="max-h-64 overflow-auto text-xs text-muted-foreground">{{
          JSON.stringify(summary.capital, null, 2)
        }}</pre>
      </div>

      <div class="grid gap-3 sm:grid-cols-2">
        <div class="rounded border border-border bg-surface p-4">
          <h3 class="mb-2 text-sm font-semibold">Libertad financiera</h3>
          <pre v-if="summary.freedom" class="max-h-48 overflow-auto text-xs text-muted-foreground">{{
            JSON.stringify(summary.freedom, null, 2)
          }}</pre>
          <p v-else class="text-sm text-muted-foreground">Sin datos de freedom progress.</p>
        </div>
        <div class="rounded border border-border bg-surface p-4">
          <h3 class="mb-2 text-sm font-semibold">Transacciones</h3>
          <div class="text-2xl font-bold">{{ summary.transaction_count ?? '—' }}</div>
          <div class="text-xs text-muted-foreground">registradas en finance store</div>
        </div>
      </div>
    </div>

    <div v-if="tab === 'transacciones' && !loading">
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
            <td class="py-2 pr-3 text-muted-foreground">{{ (t.date ?? '').slice(0, 10) }}</td>
            <td class="py-2 pr-3">{{ t.description ?? '—' }}</td>
            <td class="py-2 pr-3 text-muted-foreground">{{ t.category ?? '—' }}</td>
            <td class="py-2 pr-3 text-muted-foreground">{{ t.source ?? '—' }}</td>
            <td
              class="py-2 text-right font-medium"
              :class="t.type === 'income' ? 'text-success' : 'text-destructive'"
            >
              {{ t.amount }} {{ t.currency }}
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <div v-if="tab === 'presupuestos' && !loading">
      <p v-if="!budgets.length" class="text-sm text-muted-foreground">
        Sin presupuestos configurados. Se crean vía POST /finance/budgets.
      </p>
      <table v-else class="w-full text-sm">
        <thead>
          <tr class="border-b border-border text-left text-xs text-muted-foreground">
            <th class="py-2 pr-3">Categoría</th>
            <th class="py-2 pr-3">Período</th>
            <th class="py-2 text-right">Asignado</th>
            <th class="py-2 text-right">Gastado</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(b, i) in budgets" :key="i" class="border-b border-border/50">
            <td class="py-2 pr-3">{{ b.category ?? '—' }}</td>
            <td class="py-2 pr-3 text-muted-foreground">{{ b.period ?? '—' }}</td>
            <td class="py-2 text-right">{{ b.allocated ?? '—' }}</td>
            <td class="py-2 text-right">{{ b.spent ?? '—' }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>
