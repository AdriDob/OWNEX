<script setup lang="ts">
import { computed, ref } from 'vue'
import AppShell from '@/components/AppShell.vue'
import Panel from '@/components/ui/Panel.vue'
import ObjectView from '@/components/ui/ObjectView.vue'
import ProvenanceBadge from '@/components/ui/ProvenanceBadge.vue'
import { useEndpoint } from '@/lib/useEndpoint'
import { api } from '@/lib/api'

// Connection manager — account states per provider (NO secrets returned by API).
interface Account {
  provider?: string
  provider_name?: string
  state?: string
  status?: string
  domain?: string
  source_count?: number
  email?: string
  last_sync_at?: string | null
  [k: string]: unknown
}
interface AccountsResponse {
  accounts?: Account[]
  summary?: { total?: number; by_state?: Record<string, number> }
}
const accounts = useEndpoint<AccountsResponse>('/api/connection-manager/accounts')
const providerStatus = useEndpoint<Record<string, unknown>>('/api/platforms/status')

const stateFilter = ref('')
const accountList = computed(() => {
  const list = accounts.data.value?.accounts ?? []
  const f = stateFilter.value
  if (!f) return list
  return list.filter((a) => String(a.state ?? a.status ?? '') === f)
})
const states = computed(() => {
  const set = new Set<string>()
  for (const a of accounts.data.value?.accounts ?? []) {
    const s = a.state ?? a.status
    if (s) set.add(String(s))
  }
  return [...set].sort()
})

// Per-provider live status drill-down (read-only).
const selectedProvider = ref<string | null>(null)
const providerDetail = useEndpoint<Record<string, unknown>>(
  () => `/api/connection-manager/accounts/${selectedProvider.value}/status`,
  { immediate: false },
)
function inspect(provider: string) {
  selectedProvider.value = provider
  providerDetail.reload()
}

// Sync action (real endpoint, no secrets in UI).
const syncBusy = ref<string | null>(null)
const syncMsg = ref<Record<string, string>>({})
async function sync(provider: string) {
  syncBusy.value = provider
  try {
    const res = await api.post<Record<string, unknown>>(`/api/connection-manager/accounts/${provider}/sync`, {})
    syncMsg.value = { ...syncMsg.value, [provider]: `sync ok: ${JSON.stringify(res).slice(0, 120)}` }
    accounts.reload()
  } catch (e) {
    syncMsg.value = { ...syncMsg.value, [provider]: e instanceof Error ? e.message : 'sync falló' }
  } finally {
    syncBusy.value = null
  }
}
</script>

<template>
  <AppShell>
    <div class="space-y-4">
      <div>
        <h1 class="text-lg font-bold text-foreground">Integrations &amp; Credentials</h1>
        <p class="text-xs text-muted-foreground">
          Estado de conexiones por proveedor — la API nunca devuelve secretos.
          Solo acciones read-only + sync explícito.
        </p>
      </div>

      <div class="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <div class="rounded border border-border bg-surface p-3 text-center">
          <p class="text-xl font-bold text-foreground">{{ accounts.data.value?.summary?.total ?? '—' }}</p>
          <p class="text-[10px] uppercase text-muted-foreground">Proveedores</p>
        </div>
        <div
          v-for="(n, s) in (accounts.data.value?.summary?.by_state ?? {})"
          :key="s"
          class="rounded border border-border bg-surface p-3 text-center"
        >
          <p class="text-xl font-bold text-foreground">{{ n }}</p>
          <p class="text-[10px] uppercase text-muted-foreground">{{ s }}</p>
        </div>
      </div>

      <div class="flex flex-wrap items-center gap-2">
        <select
          v-model="stateFilter"
          class="rounded border border-border bg-surface px-2 py-1.5 text-sm text-foreground"
        >
          <option value="">Todos los estados</option>
          <option v-for="s in states" :key="s" :value="s">{{ s }}</option>
        </select>
        <button class="rounded border border-border px-3 py-1.5 text-xs text-muted-foreground hover:text-foreground" @click="accounts.reload()">
          ↻ Actualizar
        </button>
      </div>

      <div class="grid grid-cols-1 gap-4 xl:grid-cols-2">
        <Panel
          title="Cuentas por proveedor"
          endpoint="GET /api/connection-manager/accounts"
          :status="accounts.status.value"
          :error="accounts.error.value"
          :empty="accountList.length === 0"
          empty-message="Sin proveedores catalogados"
          @retry="accounts.reload"
        >
          <ul class="space-y-2">
            <li
              v-for="a in accountList"
              :key="String(a.provider ?? a.provider_name)"
              class="rounded border border-border bg-background/60 p-3"
            >
              <div class="flex flex-wrap items-center justify-between gap-2">
                <div class="min-w-0">
                  <p class="text-sm font-medium text-foreground">{{ a.provider ?? a.provider_name }}</p>
                  <p class="text-xs text-muted-foreground">
                    {{ a.domain ?? '' }}
                    <template v-if="a.source_count !== undefined"> · {{ a.source_count }} fuentes</template>
                    <template v-if="a.email"> · {{ a.email }}</template>
                    <template v-if="a.last_sync_at"> · sync {{ a.last_sync_at }}</template>
                  </p>
                </div>
                <div class="flex items-center gap-2">
                  <ProvenanceBadge :value="a.state ?? a.status" />
                  <button
                    class="rounded border border-border px-2 py-0.5 text-[10px] text-muted-foreground hover:text-foreground"
                    @click="inspect(String(a.provider ?? a.provider_name))"
                  >
                    estado
                  </button>
                  <button
                    :disabled="syncBusy === String(a.provider ?? a.provider_name)"
                    class="rounded border border-border px-2 py-0.5 text-[10px] text-muted-foreground hover:text-foreground disabled:opacity-50"
                    @click="sync(String(a.provider ?? a.provider_name))"
                  >
                    {{ syncBusy === String(a.provider ?? a.provider_name) ? '…' : 'sync' }}
                  </button>
                </div>
              </div>
              <p v-if="syncMsg[String(a.provider ?? a.provider_name)]" class="mt-1 text-[10px] text-muted-foreground">
                {{ syncMsg[String(a.provider ?? a.provider_name)] }}
              </p>
            </li>
          </ul>
        </Panel>

        <div class="space-y-4">
          <Panel
            :title="selectedProvider ? `Estado: ${selectedProvider}` : 'Estado de proveedor'"
            :endpoint="selectedProvider ? `GET /api/connection-manager/accounts/${selectedProvider}/status` : '—'"
            :status="selectedProvider ? providerDetail.status.value : 'empty'"
            :error="providerDetail.error.value"
            :empty="!selectedProvider"
            empty-message="Elegí un proveedor para ver session_health y detalle de cuenta"
            @retry="providerDetail.reload"
          >
            <ObjectView :value="providerDetail.data.value" />
          </Panel>

          <Panel
            title="Plataformas (status global)"
            endpoint="GET /api/platforms/status"
            :status="providerStatus.status.value"
            :error="providerStatus.error.value"
            :empty="providerStatus.status.value === 'empty'"
            @retry="providerStatus.reload"
          >
            <ObjectView :value="providerStatus.data.value" />
          </Panel>
        </div>
      </div>
    </div>
  </AppShell>
</template>
