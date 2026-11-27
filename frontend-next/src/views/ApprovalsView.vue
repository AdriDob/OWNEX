<script setup lang="ts">
import { computed, ref } from 'vue'
import AppShell from '@/components/AppShell.vue'
import Panel from '@/components/ui/Panel.vue'
import ObjectView from '@/components/ui/ObjectView.vue'
import ProvenanceBadge from '@/components/ui/ProvenanceBadge.vue'
import DataState from '@/components/ui/DataState.vue'
import { useEndpoint } from '@/lib/useEndpoint'
import { api } from '@/lib/api'

// ── Human Actions doc-queue (read-only — the doc is the source of truth) ──
interface HumanAction {
  id: string
  fase?: string
  title: string
  estado: string
  estado_raw?: string
  state?: string
  platform?: string
  motivo?: string
}
interface HumanActionsResponse {
  total?: number
  blocked_on_user?: number
  ready_for_authorization?: number
  blocked_on_platform?: number
  completed?: number
  by_state?: Record<string, number>
  actions?: HumanAction[]
}
const human = useEndpoint<HumanActionsResponse>('/api/human-actions')
const haFilter = ref('')
const haActions = computed(() => {
  const acts = human.data.value?.actions ?? []
  const f = haFilter.value.trim().toLowerCase()
  if (!f) return acts
  return acts.filter((a) => JSON.stringify(a).toLowerCase().includes(f))
})

// ── Mobile approvals queue (root-mounted /mobile — REAL approve/reject) ──
interface MobileApproval {
  id: number
  entity_type: string
  entity_id: string
  title: string
  description?: string | null
  metadata?: Record<string, unknown> | null
  status: string
  priority: string
  created_at: string
}
const approvals = useEndpoint<MobileApproval[]>('/mobile/pending-approvals')
const approvalsCount = useEndpoint<{ pending?: number; high_priority?: number }>('/mobile/approvals/count')

const actionBusy = ref<number | null>(null)
const actionMsg = ref<Record<number, string>>({})

async function decide(id: number, action: 'approve' | 'reject') {
  actionBusy.value = id
  actionMsg.value = { ...actionMsg.value, [id]: '' }
  try {
    if (action === 'approve') {
      await api.post(`/mobile/approve/${id}`, undefined, undefined)
    } else {
      const reason = window.prompt('Motivo del rechazo (opcional):') ?? ''
      await api.post(`/mobile/reject/${id}?rejection_reason=${encodeURIComponent(reason)}&rejected_by=ownex-frontend-next`)
    }
    actionMsg.value = { ...actionMsg.value, [id]: `${action === 'approve' ? 'Aprobado' : 'Rechazado'} ✓` }
    approvals.reload()
    approvalsCount.reload()
  } catch (e) {
    actionMsg.value = { ...actionMsg.value, [id]: e instanceof Error ? e.message : 'Error' }
  } finally {
    actionBusy.value = null
  }
}

const priorityVariant = (p: string): string => {
  if (p === 'critical' || p === 'high') return 'border-destructive/50 bg-destructive/10 text-destructive'
  if (p === 'medium') return 'border-warning/50 bg-warning/10 text-warning'
  return 'border-border bg-surface text-muted-foreground'
}
</script>

<template>
  <AppShell>
    <div class="space-y-4">
      <div>
        <h1 class="text-lg font-bold text-foreground">Human Approval Queue</h1>
        <p class="text-xs text-muted-foreground">
          Dos fuentes reales: acciones humanas documentadas (read-only) y aprobaciones móviles
          accionables (approve/reject pegan a endpoints reales).
        </p>
      </div>

      <!-- Mobile approvals — actionable -->
      <Panel
        title="Aprobaciones pendientes (mobile)"
        endpoint="GET /mobile/pending-approvals"
        :status="approvals.status.value"
        :error="approvals.error.value"
        :empty="(approvals.data.value?.length ?? 0) === 0"
        empty-message="Sin aprobaciones pendientes"
        @retry="approvals.reload"
      >
        <div v-if="approvalsCount.data.value" class="mb-3 flex gap-3 text-xs">
          <span class="rounded border border-border bg-background px-2 py-1 text-muted-foreground">
            pendientes: <b class="text-foreground">{{ approvalsCount.data.value.pending ?? 0 }}</b>
          </span>
          <span class="rounded border border-destructive/40 bg-destructive/10 px-2 py-1 text-destructive">
            alta prioridad: <b>{{ approvalsCount.data.value.high_priority ?? 0 }}</b>
          </span>
        </div>

        <ul class="space-y-2">
          <li
            v-for="a in approvals.data.value ?? []"
            :key="a.id"
            class="rounded border border-border bg-background/60 p-3"
          >
            <div class="flex flex-wrap items-start justify-between gap-2">
              <div class="min-w-0 flex-1">
                <div class="flex items-center gap-2">
                  <span class="font-mono text-[10px] text-muted-foreground">#{{ a.id }}</span>
                  <span class="rounded border px-1.5 py-0.5 text-[10px] font-semibold uppercase" :class="priorityVariant(a.priority)">
                    {{ a.priority }}
                  </span>
                  <ProvenanceBadge :value="a.status" />
                </div>
                <p class="mt-1 text-sm font-medium text-foreground">{{ a.title }}</p>
                <p v-if="a.description" class="mt-0.5 text-xs text-muted-foreground">{{ a.description }}</p>
                <p class="mt-1 font-mono text-[10px] text-muted-foreground">
                  {{ a.entity_type }} / {{ a.entity_id }} · {{ a.created_at }}
                </p>
                <ObjectView v-if="a.metadata" :value="a.metadata" />
              </div>
              <div class="flex shrink-0 flex-col items-end gap-1">
                <div class="flex gap-1">
                  <button
                    :disabled="actionBusy === a.id"
                    class="rounded bg-success/20 px-3 py-1 text-xs font-semibold text-success hover:bg-success/30 disabled:opacity-50"
                    @click="decide(a.id, 'approve')"
                  >
                    Aprobar
                  </button>
                  <button
                    :disabled="actionBusy === a.id"
                    class="rounded bg-destructive/20 px-3 py-1 text-xs font-semibold text-destructive hover:bg-destructive/30 disabled:opacity-50"
                    @click="decide(a.id, 'reject')"
                  >
                    Rechazar
                  </button>
                </div>
                <span v-if="actionMsg[a.id]" class="text-[10px]" :class="actionMsg[a.id].includes('✓') ? 'text-success' : 'text-destructive'">
                  {{ actionMsg[a.id] }}
                </span>
              </div>
            </div>
          </li>
        </ul>
      </Panel>

      <!-- Human actions doc queue -->
      <Panel
        title="Acciones humanas (docs/FINAL_HUMAN_ACTIONS.md)"
        endpoint="GET /api/human-actions"
        :status="human.status.value"
        :error="human.error.value"
        :empty="haActions.length === 0"
        empty-message="Sin acciones registradas"
        @retry="human.reload"
      >
        <div class="mb-3 flex flex-wrap items-center gap-2">
          <input
            v-model="haFilter"
            placeholder="Filtrar acciones…"
            class="w-64 rounded border border-border bg-background px-3 py-1.5 text-sm text-foreground outline-none focus:border-primary"
          />
          <span class="text-xs text-muted-foreground">
            {{ haActions.length }} / {{ human.data.value?.total ?? 0 }} acciones
          </span>
        </div>
        <DataState :empty="haActions.length === 0" empty-message="Sin resultados">
          <ul class="space-y-1.5">
            <li
              v-for="a in haActions"
              :key="a.id"
              class="flex flex-wrap items-center gap-2 rounded border border-border bg-background/60 px-3 py-2"
            >
              <span class="font-mono text-[10px] text-muted-foreground">{{ a.id }}</span>
              <ProvenanceBadge :value="a.state ?? a.estado" />
              <span class="min-w-0 flex-1 truncate text-sm text-foreground" :title="a.title">{{ a.title }}</span>
              <span v-if="a.platform" class="text-[10px] text-muted-foreground">{{ a.platform }}</span>
              <span v-if="a.motivo" class="text-[10px] text-muted-foreground">{{ a.motivo }}</span>
            </li>
          </ul>
        </DataState>
      </Panel>
    </div>
  </AppShell>
</template>
