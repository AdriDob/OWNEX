<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { api } from '@/lib/api'

interface Payout {
  id?: number
  platform?: string
  program?: string | null
  amount?: number
  currency?: string
  status?: string
  paid_at?: string | null
  created_at?: string | null
  external_id?: string | null
}

interface Submission {
  id?: number
  report_id?: number
  platform?: string
  external_id?: string | null
  status?: string
  submitted_at?: string
  last_update?: string
}

interface Milestone {
  usd: number
  reached: boolean
  progress_pct: number
}

interface IncomeLedger {
  workbank?: {
    by_status?: Record<string, { count: number; reward_total: number }>
    reward_by_currency?: Record<string, number>
    note?: string
  }
  revenue_pipeline?: {
    total_payouts?: number
    total_earned?: number
    pending_payouts?: number
    pending_amount?: number
    active_submissions?: number
    by_platform?: Record<string, unknown>
  }
  payouts?: Payout[]
  submissions?: Submission[]
  milestones?: Record<string, Milestone[]>
  collected_by_currency?: Record<string, number>
  milestones_note?: string
  errors?: string[]
}

const MILESTONE_LABELS: Record<number, string> = {
  1: 'Primer dólar',
  100: '$100',
  500: '$500',
  1000: '$1.000',
}

const data = ref<IncomeLedger | null>(null)
const loading = ref(false)
const error = ref<string | null>(null)

const confirmedPayouts = computed(() => (data.value?.payouts ?? []).filter((p) => p.status === 'confirmed'))
const pendingPayouts = computed(() => (data.value?.payouts ?? []).filter((p) => p.status === 'pending'))
const activeSubmissions = computed(() =>
  (data.value?.submissions ?? []).filter((s) =>
    ['submitted', 'under_review', 'triaged'].includes(s.status ?? ''),
  ),
)

function fmtDate(iso?: string | null): string {
  if (!iso) return '—'
  return iso.slice(0, 10)
}

async function load() {
  loading.value = true
  error.value = null
  try {
    data.value = await api.get<IncomeLedger>('/api/workspace/earn/income')
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'Error cargando ingresos'
  } finally {
    loading.value = false
  }
}

onMounted(() => void load())
</script>

<template>
  <div class="space-y-5">
    <div class="flex items-center justify-between">
      <div>
        <h2 class="text-lg font-semibold">Ingresos</h2>
        <p class="text-xs text-muted-foreground">
          Solo el dinero cobrado y verificado cuenta como ingreso. Recompensas anunciadas, pendientes y aprobadas se muestran por separado.
        </p>
      </div>
      <button class="rounded bg-surface-hover px-3 py-1 text-sm" :disabled="loading" @click="load">
        Actualizar
      </button>
    </div>

    <p v-if="error" class="rounded bg-destructive/10 p-3 text-sm text-destructive">{{ error }}</p>
    <p v-if="loading" class="text-sm text-muted-foreground">Cargando…</p>

    <template v-if="data">
      <!-- Hitos: solo sobre cobrado verificado -->
      <div v-if="data.milestones && Object.keys(data.milestones).length" class="space-y-2">
        <h3 class="text-sm font-semibold">Hitos de ingresos</h3>
        <div
          v-for="(milestones, currency) in data.milestones"
          :key="currency"
          class="rounded border border-border bg-surface p-3"
        >
          <div class="mb-2 text-xs font-medium text-muted-foreground">
            {{ currency === 'USD' ? 'Dólares' : currency }} cobrados: {{ data.collected_by_currency?.[currency] ?? 0 }}
          </div>
          <div class="flex flex-wrap gap-2">
            <div
              v-for="m in milestones"
              :key="m.usd"
              class="flex-1 min-w-[90px] rounded border px-2 py-2 text-center"
              :class="m.reached ? 'border-success/50 bg-success/10' : 'border-border bg-background'"
            >
              <div class="text-xs" :class="m.reached ? 'text-success' : 'text-muted-foreground'">
                {{ m.reached ? '✓' : '○' }} {{ MILESTONE_LABELS[m.usd] ?? `$${m.usd}` }}
              </div>
              <div class="mt-1 h-1.5 overflow-hidden rounded bg-surface-hover">
                <div
                  class="h-full rounded transition-all"
                  :class="m.reached ? 'bg-success' : 'bg-primary'"
                  :style="{ width: `${m.progress_pct}%` }"
                />
              </div>
              <div class="mt-1 text-[10px] text-muted-foreground">{{ m.progress_pct }}%</div>
            </div>
          </div>
        </div>
        <p v-if="data.milestones_note" class="text-xs text-muted-foreground">{{ data.milestones_note }}</p>
      </div>

      <!-- Cobrado y verificado -->
      <div class="space-y-2">
        <h3 class="text-sm font-semibold text-success">
          Cobrado y verificado
          <span class="text-xs font-normal text-muted-foreground">({{ confirmedPayouts.length }})</span>
        </h3>
        <div v-if="!confirmedPayouts.length" class="rounded border border-border bg-surface p-4 text-sm text-muted-foreground">
          Todavía no hay ingresos cobrados. Los pagos confirmados por las plataformas aparecen acá con fecha y evidencia.
        </div>
        <table v-else class="w-full text-sm">
          <thead>
            <tr class="border-b border-border text-left text-xs text-muted-foreground">
              <th class="py-2 pr-3">Fecha</th>
              <th class="py-2 pr-3">Plataforma</th>
              <th class="py-2 pr-3">Programa</th>
              <th class="py-2 pr-3">Evidencia</th>
              <th class="py-2 text-right">Monto</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="p in confirmedPayouts" :key="p.id" class="border-b border-border/50">
              <td class="py-2 pr-3 text-muted-foreground">{{ fmtDate(p.paid_at ?? p.created_at) }}</td>
              <td class="py-2 pr-3">{{ p.platform ?? '—' }}</td>
              <td class="py-2 pr-3 text-muted-foreground">{{ p.program ?? '—' }}</td>
              <td class="py-2 pr-3 text-xs text-muted-foreground">{{ p.external_id ?? '—' }}</td>
              <td class="py-2 text-right font-medium text-success">{{ p.amount }} {{ p.currency }}</td>
            </tr>
          </tbody>
        </table>
      </div>

      <!-- Pagos pendientes de confirmación -->
      <div v-if="pendingPayouts.length" class="space-y-2">
        <h3 class="text-sm font-semibold text-warning">
          Pagos pendientes de confirmación
          <span class="text-xs font-normal text-muted-foreground">({{ pendingPayouts.length }})</span>
        </h3>
        <table class="w-full text-sm">
          <thead>
            <tr class="border-b border-border text-left text-xs text-muted-foreground">
              <th class="py-2 pr-3">Fecha</th>
              <th class="py-2 pr-3">Plataforma</th>
              <th class="py-2 pr-3">Programa</th>
              <th class="py-2 text-right">Monto</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="p in pendingPayouts" :key="p.id" class="border-b border-border/50">
              <td class="py-2 pr-3 text-muted-foreground">{{ fmtDate(p.created_at) }}</td>
              <td class="py-2 pr-3">{{ p.platform ?? '—' }}</td>
              <td class="py-2 pr-3 text-muted-foreground">{{ p.program ?? '—' }}</td>
              <td class="py-2 text-right font-medium text-warning">{{ p.amount }} {{ p.currency }}</td>
            </tr>
          </tbody>
        </table>
      </div>

      <!-- Recompensas en revisión (no son ingresos) -->
      <div v-if="activeSubmissions.length" class="space-y-2">
        <h3 class="text-sm font-semibold text-primary">
          Recompensas en revisión
          <span class="text-xs font-normal text-muted-foreground">({{ activeSubmissions.length }})</span>
        </h3>
        <p class="text-xs text-muted-foreground">
          Submissions enviadas esperando decisión de la plataforma. No son ingresos hasta que se confirmen.
        </p>
        <table class="w-full text-sm">
          <thead>
            <tr class="border-b border-border text-left text-xs text-muted-foreground">
              <th class="py-2 pr-3">Plataforma</th>
              <th class="py-2 pr-3">Estado</th>
              <th class="py-2 pr-3">Enviado</th>
              <th class="py-2 pr-3">Última act.</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="s in activeSubmissions" :key="s.id" class="border-b border-border/50">
              <td class="py-2 pr-3">{{ s.platform ?? '—' }}</td>
              <td class="py-2 pr-3">
                <span class="rounded bg-primary/15 px-1.5 py-0.5 text-xs text-primary">{{ s.status }}</span>
              </td>
              <td class="py-2 pr-3 text-muted-foreground">{{ fmtDate(s.submitted_at) }}</td>
              <td class="py-2 pr-3 text-muted-foreground">{{ fmtDate(s.last_update) }}</td>
            </tr>
          </tbody>
        </table>
      </div>

      <!-- Recompensas anunciadas por estado (potencial, no cobrado) -->
      <div v-if="data.workbank?.by_status && Object.keys(data.workbank.by_status).length" class="space-y-2">
        <h3 class="text-sm font-semibold text-muted-foreground">Recompensas anunciadas por estado</h3>
        <p v-if="data.workbank.note" class="text-xs text-muted-foreground">{{ data.workbank.note }}</p>
        <div class="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          <div
            v-for="(bucket, status) in data.workbank.by_status"
            :key="status"
            class="rounded border border-border bg-surface p-3"
          >
            <div class="text-xs text-muted-foreground">{{ status }}</div>
            <div class="mt-1 text-lg font-bold">{{ bucket.reward_total }}</div>
            <div class="text-xs text-muted-foreground">{{ bucket.count }} item{{ bucket.count === 1 ? '' : 's' }}</div>
          </div>
        </div>
      </div>

      <div v-if="data.errors?.length" class="rounded bg-warning/10 p-3 text-sm text-warning">
        <div class="font-medium">Errores parciales:</div>
        <ul class="mt-1 list-inside list-disc text-xs">
          <li v-for="(e, i) in data.errors" :key="i">{{ e }}</li>
        </ul>
      </div>
    </template>
  </div>
</template>
