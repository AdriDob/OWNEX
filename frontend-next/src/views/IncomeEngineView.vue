<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import AppShell from '@/components/AppShell.vue'
import Panel from '@/components/ui/Panel.vue'
import ObjectView from '@/components/ui/ObjectView.vue'
import ProvenanceBadge from '@/components/ui/ProvenanceBadge.vue'
import DataState from '@/components/ui/DataState.vue'
import { useEndpoint } from '@/lib/useEndpoint'
import { api } from '@/lib/api'
import { ref as vueRef } from 'vue'

type Tab = 'workbank' | 'live' | 'store'
const tab = ref<Tab>('workbank')

// ── WorkBank (root-mounted /direct-work) ────────────────────────────
interface WorkBankResponse {
  ready_to_deliver?: number
  needs_access?: number
  delivered?: number
  total_in_bank?: number
  items?: Record<string, unknown>[]
  targets?: Record<string, unknown>
  persistence_error?: string | null
}
const wbStatusFilter = ref('')
const workbank = useEndpoint<WorkBankResponse>('/direct-work/workbank')
const deliverPending = useEndpoint<{ count?: number; items?: Record<string, unknown>[] }>('/direct-work/deliver/pending')

const wbItems = computed(() => {
  const items = workbank.data.value?.items ?? []
  const f = wbStatusFilter.value
  if (!f) return items
  return items.filter((i) => String(i.status ?? '') === f || String(i.kind ?? '') === f)
})
const wbStatuses = computed(() => {
  const set = new Set<string>()
  for (const i of workbank.data.value?.items ?? []) {
    if (i.status) set.add(String(i.status))
  }
  return [...set].sort()
})

// ── Live opportunities (/api/discovery/live/*) ──────────────────────
const liveStatus = ref('')
const livePlatform = ref('')
const liveSearch = ref('')
const live = useEndpoint<{ opportunities?: Record<string, unknown>[] }>('/api/discovery/live/opportunities', {
  params: () => ({ status: liveStatus.value || undefined, platform: livePlatform.value || undefined, limit: 200 }),
})
watch([liveStatus, livePlatform], () => live.reload())
const liveStats = useEndpoint<Record<string, unknown>>('/api/discovery/live/stats')
const scanning = vueRef(false)
const scanResult = vueRef<Record<string, unknown> | null>(null)
const scanError = vueRef<string | null>(null)

async function runScan() {
  scanning.value = true
  scanError.value = null
  try {
    scanResult.value = await api.post<Record<string, unknown>>('/api/discovery/live/scan', {})
    live.reload()
    liveStats.reload()
  } catch (e) {
    scanError.value = e instanceof Error ? e.message : 'Scan falló'
  } finally {
    scanning.value = false
  }
}

const liveItems = computed(() => {
  let items = live.data.value?.opportunities ?? []
  const q = liveSearch.value.trim().toLowerCase()
  if (q) items = items.filter((i) => JSON.stringify(i).toLowerCase().includes(q))
  return items
})

// ── Opportunity store (/api/opportunities — scored targets) ─────────
const storeSearch = ref('')
const storeSort = ref('roi')
const store = useEndpoint<{ items?: Record<string, unknown>[]; total?: number }>('/api/opportunities', {
  params: () => ({ search: storeSearch.value || undefined, sort_by: storeSort.value, sort_order: 'desc', limit: 200 }),
})
watch([storeSearch, storeSort], () => store.reload())

const money = (v: unknown): string => {
  const n = typeof v === 'number' ? v : Number(v)
  if (!Number.isFinite(n)) return '—'
  return `$${n.toLocaleString('en-US', { maximumFractionDigits: 2 })}`
}
</script>

<template>
  <AppShell>
    <div class="space-y-4">
      <div>
        <h1 class="text-lg font-bold text-foreground">Income Engine</h1>
        <p class="text-xs text-muted-foreground">
          Oportunidades reales: WorkBank (zero-barrier), pipeline live (fetch-confirmed) y store rankeado.
          Rewards "advertised" nunca son income — ver badge de procedencia.
        </p>
      </div>

      <div class="flex gap-1 rounded-lg border border-border bg-surface p-1 w-fit">
        <button
          v-for="t in ([['workbank', 'WorkBank'], ['live', 'Live Pipeline'], ['store', 'Store / ROI']] as const)"
          :key="t[0]"
          class="rounded px-4 py-1.5 text-sm transition-colors"
          :class="tab === t[0] ? 'bg-primary/20 font-medium text-foreground' : 'text-muted-foreground hover:text-foreground'"
          @click="tab = t[0]"
        >
          {{ t[1] }}
        </button>
      </div>

      <!-- ═══ WorkBank ═══ -->
      <template v-if="tab === 'workbank'">
        <div class="grid grid-cols-2 gap-3 sm:grid-cols-5">
          <div class="rounded border border-border bg-surface p-3 text-center">
            <p class="text-xl font-bold text-foreground">{{ workbank.data.value?.total_in_bank ?? '—' }}</p>
            <p class="text-[10px] uppercase text-muted-foreground">En banco</p>
          </div>
          <div class="rounded border border-success/40 bg-success/10 p-3 text-center">
            <p class="text-xl font-bold text-success">{{ workbank.data.value?.ready_to_deliver ?? '—' }}</p>
            <p class="text-[10px] uppercase text-muted-foreground">Listos p/ entregar</p>
          </div>
          <div class="rounded border border-warning/40 bg-warning/10 p-3 text-center">
            <p class="text-xl font-bold text-warning">{{ workbank.data.value?.needs_access ?? '—' }}</p>
            <p class="text-[10px] uppercase text-muted-foreground">Necesitan acceso</p>
          </div>
          <div class="rounded border border-info/40 bg-info/10 p-3 text-center">
            <p class="text-xl font-bold text-info">{{ workbank.data.value?.delivered ?? '—' }}</p>
            <p class="text-[10px] uppercase text-muted-foreground">Entregados</p>
          </div>
          <div class="rounded border border-border bg-surface p-3 text-center">
            <p class="text-xl font-bold text-muted-foreground">{{ deliverPending.data.value?.count ?? '—' }}</p>
            <p class="text-[10px] uppercase text-muted-foreground">Cola de entrega</p>
          </div>
        </div>

        <div class="flex flex-wrap items-center gap-2">
          <input
            v-model="wbStatusFilter"
            placeholder="Filtrar por estado…"
            class="w-56 rounded border border-border bg-surface px-3 py-1.5 text-sm text-foreground outline-none focus:border-primary"
          />
          <select
            v-model="wbStatusFilter"
            class="rounded border border-border bg-surface px-2 py-1.5 text-sm text-foreground"
          >
            <option value="">Todos los estados</option>
            <option v-for="s in wbStatuses" :key="s" :value="s">{{ s }}</option>
          </select>
          <button
            class="rounded border border-border px-3 py-1.5 text-xs text-muted-foreground hover:text-foreground"
            @click="workbank.reload(); deliverPending.reload()"
          >
            ↻ Actualizar
          </button>
        </div>

        <Panel
          title="Ítems del WorkBank"
          endpoint="GET /direct-work/workbank"
          :status="workbank.status.value"
          :error="workbank.error.value"
          :empty="wbItems.length === 0"
          empty-message="WorkBank vacío — corré un ciclo con POST /direct-work/workbank/cycle"
          @retry="workbank.reload"
        >
          <ul class="space-y-2">
            <li
              v-for="item in wbItems"
              :key="String(item.id)"
              class="flex flex-wrap items-center gap-3 rounded border border-border bg-background/60 p-3"
            >
              <div class="min-w-0 flex-1">
                <div class="flex items-center gap-2">
                  <RouterLink
                    :to="{ name: 'opportunity-detail', params: { kind: 'workbank', id: String(item.id) } }"
                    class="truncate text-sm font-medium text-foreground hover:text-primary"
                  >
                    {{ item.title }}
                  </RouterLink>
                  <ProvenanceBadge :record="item" />
                </div>
                <p class="mt-0.5 text-xs text-muted-foreground">
                  {{ item.platform }} · {{ item.category }} · {{ item.kind }}
                  <template v-if="item.reward"> · {{ money(item.reward) }}</template>
                </p>
              </div>
              <span class="rounded bg-surface px-2 py-0.5 text-[10px] uppercase text-muted-foreground">
                {{ item.status }}
              </span>
            </li>
          </ul>
        </Panel>

        <Panel
          title="Cola de entrega (deliver/pending)"
          endpoint="GET /direct-work/deliver/pending"
          :status="deliverPending.status.value"
          :error="deliverPending.error.value"
          :empty="(deliverPending.data.value?.items?.length ?? 0) === 0"
          empty-message="Nada listo para entregar ahora"
          @retry="deliverPending.reload"
        >
          <ObjectView :value="deliverPending.data.value" />
        </Panel>
      </template>

      <!-- ═══ Live pipeline ═══ -->
      <template v-else-if="tab === 'live'">
        <div class="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <div
            v-for="(v, k) in (liveStats.data.value ?? {})"
            :key="k"
            class="rounded border border-border bg-surface p-3 text-center"
          >
            <p class="text-xl font-bold text-foreground">{{ typeof v === 'object' ? JSON.stringify(v) : v }}</p>
            <p class="text-[10px] uppercase text-muted-foreground">{{ k }}</p>
          </div>
        </div>

        <div class="flex flex-wrap items-center gap-2">
          <input
            v-model="liveSearch"
            placeholder="Buscar en resultados…"
            class="w-56 rounded border border-border bg-surface px-3 py-1.5 text-sm text-foreground outline-none focus:border-primary"
          />
          <input
            v-model="liveStatus"
            placeholder="status (discovered|ready|paid…)"
            class="w-52 rounded border border-border bg-surface px-3 py-1.5 text-sm text-foreground outline-none focus:border-primary"
          />
          <input
            v-model="livePlatform"
            placeholder="platform"
            class="w-36 rounded border border-border bg-surface px-3 py-1.5 text-sm text-foreground outline-none focus:border-primary"
          />
          <button
            :disabled="scanning"
            class="rounded bg-primary px-3 py-1.5 text-xs font-semibold text-primary-foreground disabled:opacity-50"
            @click="runScan"
          >
            {{ scanning ? 'Escaneando…' : '▶ Scan live (fetchers reales)' }}
          </button>
        </div>
        <p v-if="scanError" class="text-xs text-destructive">{{ scanError }}</p>
        <ObjectView v-if="scanResult" :value="scanResult" />

        <Panel
          title="Oportunidades live (fetch-confirmed)"
          endpoint="GET /api/discovery/live/opportunities"
          :status="live.status.value"
          :error="live.error.value"
          :empty="liveItems.length === 0"
          empty-message="Sin oportunidades live — corré un scan"
          @retry="live.reload"
        >
          <ul class="space-y-2">
            <li
              v-for="opp in liveItems"
              :key="String(opp.id)"
              class="flex flex-wrap items-center gap-3 rounded border border-border bg-background/60 p-3"
            >
              <div class="min-w-0 flex-1">
                <div class="flex items-center gap-2">
                  <RouterLink
                    :to="{ name: 'opportunity-detail', params: { kind: 'live', id: String(opp.id) } }"
                    class="truncate text-sm font-medium text-foreground hover:text-primary"
                  >
                    {{ opp.title }}
                  </RouterLink>
                  <ProvenanceBadge :value="opp.payment_state ?? opp.status" />
                </div>
                <p class="mt-0.5 text-xs text-muted-foreground">
                  {{ opp.platform }} · {{ opp.category }}
                  <template v-if="opp.reward"> · {{ money(opp.reward) }} {{ opp.currency }}</template>
                  · reward = advertised, no income
                </p>
              </div>
              <span class="rounded bg-surface px-2 py-0.5 text-[10px] uppercase text-muted-foreground">
                {{ opp.status }}
              </span>
            </li>
          </ul>
        </Panel>
      </template>

      <!-- ═══ Store ═══ -->
      <template v-else>
        <div class="flex flex-wrap items-center gap-2">
          <input
            v-model="storeSearch"
            placeholder="Buscar target…"
            class="w-64 rounded border border-border bg-surface px-3 py-1.5 text-sm text-foreground outline-none focus:border-primary"
          />
          <select
            v-model="storeSort"
            class="rounded border border-border bg-surface px-2 py-1.5 text-sm text-foreground"
          >
            <option value="roi">ROI</option>
            <option value="risk">Risk</option>
            <option value="name">Name</option>
          </select>
        </div>
        <Panel
          title="Oportunidades rankeadas (targets con superficie)"
          endpoint="GET /api/opportunities"
          :status="store.status.value"
          :error="store.error.value"
          :empty="(store.data.value?.items?.length ?? 0) === 0"
          empty-message="Sin targets con endpoints — agregá targets primero"
          @retry="store.reload"
        >
          <ul class="space-y-2">
            <li
              v-for="o in store.data.value?.items ?? []"
              :key="String(o.id ?? o.target_id ?? o.name)"
              class="flex flex-wrap items-center gap-3 rounded border border-border bg-background/60 p-3"
            >
              <div class="min-w-0 flex-1">
                <RouterLink
                  :to="{ name: 'opportunity-detail', params: { kind: 'store', id: String(o.id ?? o.target_id ?? '') } }"
                  class="truncate text-sm font-medium text-foreground hover:text-primary"
                >
                  {{ o.name ?? o.title ?? o.domain ?? String(o.id) }}
                </RouterLink>
                <p class="mt-0.5 text-xs text-muted-foreground">
                  <template v-if="o.domain">{{ o.domain }} · </template>
                  <template v-if="o.endpoint_count !== undefined">{{ o.endpoint_count }} endpoints · </template>
                  <template v-if="o.finding_count !== undefined">{{ o.finding_count }} findings</template>
                </p>
              </div>
              <ProvenanceBadge :record="o" />
            </li>
          </ul>
          <p v-if="store.data.value?.total !== undefined" class="mt-3 text-xs text-muted-foreground">
            Total: {{ store.data.value.total }}
          </p>
        </Panel>
      </template>
    </div>
  </AppShell>
</template>
