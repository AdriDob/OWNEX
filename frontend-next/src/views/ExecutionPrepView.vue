<script setup lang="ts">
import { computed, ref } from 'vue'
import AppShell from '@/components/AppShell.vue'
import Panel from '@/components/ui/Panel.vue'
import ObjectView from '@/components/ui/ObjectView.vue'
import ProvenanceBadge from '@/components/ui/ProvenanceBadge.vue'
import DataState from '@/components/ui/DataState.vue'
import { useEndpoint } from '@/lib/useEndpoint'
import { api } from '@/lib/api'

interface QueueItem {
  item_id: string
  state: string
  payload: Record<string, unknown>
  history: string[]
}

const stateFilter = ref('')
const queue = useEndpoint<QueueItem[]>('/api/execution-queue', {
  params: () => ({ state: stateFilter.value || undefined }),
})
const transitions = useEndpoint<Record<string, unknown>>('/api/execution-queue/states/transitions')
const tracker = useEndpoint<Record<string, unknown>>('/api/execution/tracker/recent')

const selectedId = ref<string | null>(null)
const item = useEndpoint<QueueItem>(() => `/api/execution-queue/${selectedId.value ?? ''}`, {
  immediate: false,
})

function select(it: QueueItem) {
  selectedId.value = it.item_id
  item.reload()
}

// ── Manual transition (evidence-gated states are rejected by backend) ─
const targetState = ref('')
const transitionMsg = ref<string | null>(null)
const transitionBusy = ref(false)

async function doTransition() {
  if (!selectedId.value || !targetState.value) return
  transitionBusy.value = true
  transitionMsg.value = null
  try {
    await api.post(`/api/execution-queue/${selectedId.value}/transition`, { target_state: targetState.value })
    transitionMsg.value = `Transición a "${targetState.value}" registrada`
    item.reload()
    queue.reload()
  } catch (e) {
    transitionMsg.value = e instanceof Error ? e.message : 'Transición rechazada'
  } finally {
    transitionBusy.value = false
  }
}

// ── WorkBank delivery prepare ───────────────────────────────────────
const wbItemId = ref('')
const prepareResult = ref<Record<string, unknown> | null>(null)
const prepareBusy = ref(false)
const prepareError = ref<string | null>(null)

async function doPrepare() {
  if (!wbItemId.value.trim()) return
  prepareBusy.value = true
  prepareError.value = null
  prepareResult.value = null
  try {
    prepareResult.value = await api.post<Record<string, unknown>>(`/direct-work/workbank/${wbItemId.value.trim()}/deliver/prepare`, {})
  } catch (e) {
    prepareError.value = e instanceof Error ? e.message : 'Prepare falló'
  } finally {
    prepareBusy.value = false
  }
}

const queueItems = computed(() => queue.data.value ?? [])
</script>

<template>
  <AppShell>
    <div class="space-y-4">
      <div>
        <h1 class="text-lg font-bold text-foreground">Execution Preparation</h1>
        <p class="text-xs text-muted-foreground">
          Cola de ejecución canónica + paquetes de entrega WorkBank. Los estados que afirman progreso
          externo (executing/submitted/verification/paid) están evidence-gated en el backend.
        </p>
      </div>

      <div class="grid grid-cols-1 gap-4 xl:grid-cols-3">
        <!-- Queue list -->
        <Panel
          class="xl:col-span-1"
          title="Execution Queue"
          endpoint="GET /api/execution-queue"
          :status="queue.status.value"
          :error="queue.error.value"
          :empty="queueItems.length === 0"
          empty-message="Cola vacía"
          @retry="queue.reload"
        >
          <div class="mb-2">
            <input
              v-model="stateFilter"
              placeholder="Filtrar por estado…"
              class="w-full rounded border border-border bg-background px-2 py-1 text-xs text-foreground outline-none focus:border-primary"
              @change="queue.reload"
            />
          </div>
          <ul class="space-y-1">
            <li v-for="it in queueItems" :key="it.item_id">
              <button
                class="flex w-full items-center justify-between rounded border px-2 py-1.5 text-left text-xs transition-colors"
                :class="selectedId === it.item_id ? 'border-primary bg-primary/10' : 'border-border bg-background/60 hover:bg-surface-hover'"
                @click="select(it)"
              >
                <span class="font-mono">{{ it.item_id }}</span>
                <ProvenanceBadge :value="it.state" />
              </button>
            </li>
          </ul>
        </Panel>

        <!-- Selected item + state machine -->
        <div class="space-y-4 xl:col-span-2">
          <Panel
            title="Ítem seleccionado"
            :endpoint="selectedId ? `GET /api/execution-queue/${selectedId}` : '—'"
            :status="selectedId ? item.status.value : 'empty'"
            :error="item.error.value"
            :empty="!selectedId"
            empty-message="Seleccioná un ítem de la cola"
            @retry="item.reload"
          >
            <template v-if="item.data.value">
              <ObjectView :value="item.data.value" />
              <div class="mt-3 flex items-center gap-2 border-t border-border pt-3">
                <input
                  v-model="targetState"
                  placeholder="target_state"
                  class="w-40 rounded border border-border bg-background px-2 py-1 font-mono text-xs text-foreground outline-none focus:border-primary"
                />
                <button
                  :disabled="transitionBusy || !targetState"
                  class="rounded bg-primary px-3 py-1 text-xs font-semibold text-primary-foreground disabled:opacity-50"
                  @click="doTransition"
                >
                  Transicionar
                </button>
                <span v-if="transitionMsg" class="text-xs" :class="transitionMsg.startsWith('Transición') ? 'text-success' : 'text-destructive'">
                  {{ transitionMsg }}
                </span>
              </div>
            </template>
          </Panel>

          <Panel
            title="Máquina de estados (transiciones válidas)"
            endpoint="GET /api/execution-queue/states/transitions"
            :status="transitions.status.value"
            :error="transitions.error.value"
            :empty="transitions.status.value === 'empty'"
            @retry="transitions.reload"
          >
            <ObjectView :value="transitions.data.value" />
          </Panel>

          <Panel
            title="Tracker reciente"
            endpoint="GET /api/execution/tracker/recent"
            :status="tracker.status.value"
            :error="tracker.error.value"
            :empty="tracker.status.value === 'empty'"
            @retry="tracker.reload"
          >
            <ObjectView :value="tracker.data.value" />
          </Panel>
        </div>
      </div>

      <!-- WorkBank delivery prepare -->
      <Panel
        title="Preparar paquete de entrega (WorkBank)"
        endpoint="POST /direct-work/workbank/{id}/deliver/prepare"
        :status="prepareResult ? 'ready' : prepareError ? 'error' : 'empty'"
        :error="prepareError"
        :empty="!prepareResult && !prepareError"
        empty-message="Ingresá un item_id del WorkBank para generar el paquete de entrega (no sube nada)"
      >
        <div class="flex items-center gap-2">
          <input
            v-model="wbItemId"
            placeholder="workbank item id"
            class="w-72 rounded border border-border bg-background px-3 py-1.5 font-mono text-xs text-foreground outline-none focus:border-primary"
          />
          <button
            :disabled="prepareBusy || !wbItemId.trim()"
            class="rounded bg-primary px-4 py-1.5 text-xs font-semibold text-primary-foreground disabled:opacity-50"
            @click="doPrepare"
          >
            {{ prepareBusy ? 'Preparando…' : 'Preparar paquete' }}
          </button>
        </div>
        <div v-if="prepareResult" class="mt-3">
          <ObjectView :value="prepareResult" />
        </div>
      </Panel>
    </div>
  </AppShell>
</template>
