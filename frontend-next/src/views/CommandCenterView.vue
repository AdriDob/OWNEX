<script setup lang="ts">
import AppShell from '@/components/AppShell.vue'
import Panel from '@/components/ui/Panel.vue'
import ObjectView from '@/components/ui/ObjectView.vue'
import ProvenanceBadge from '@/components/ui/ProvenanceBadge.vue'
import { useEndpoint } from '@/lib/useEndpoint'
import { computed } from 'vue'

const status = useEndpoint<Record<string, unknown>>('/api/system/status')
const health = useEndpoint<Record<string, unknown>>('/api/system/health')
const overview = useEndpoint<Record<string, unknown>>('/api/overview')
const revenue = useEndpoint<Record<string, unknown>>('/api/revenue/summary')
const humanActions = useEndpoint<{
  total?: number
  blocked_on_user?: number
  ready_for_authorization?: number
  blocked_on_platform?: number
  completed?: number
  by_state?: Record<string, number>
}>('/api/human-actions')
const alerts = useEndpoint<unknown[]>('/api/alerts/active')

const panels = computed(() => [
  { key: 'status', title: 'Estado del sistema', endpoint: 'GET /api/system/status', ep: status },
  { key: 'health', title: 'Salud del sistema', endpoint: 'GET /api/system/health', ep: health },
  { key: 'overview', title: 'Overview', endpoint: 'GET /api/overview', ep: overview },
  { key: 'revenue', title: 'Resumen de revenue', endpoint: 'GET /api/revenue/summary', ep: revenue },
])
</script>

<template>
  <AppShell>
    <div class="space-y-4">
      <div class="flex items-center justify-between">
        <div>
          <h1 class="text-lg font-bold text-foreground">Command Center</h1>
          <p class="text-xs text-muted-foreground">Estado operativo real — cada panel mapea a un endpoint verificado.</p>
        </div>
        <ProvenanceBadge :record="(status.data.value as Record<string, unknown> | null) ?? null" />
      </div>

      <div class="grid grid-cols-1 gap-4 xl:grid-cols-2">
        <Panel
          v-for="p in panels"
          :key="p.key"
          :title="p.title"
          :endpoint="p.endpoint"
          :status="p.ep.status.value"
          :error="p.ep.error.value"
          :empty="p.ep.status.value === 'empty'"
          @retry="p.ep.reload"
        >
          <ObjectView :value="p.ep.data.value" />
        </Panel>

        <Panel
          title="Acciones humanas pendientes"
          endpoint="GET /api/human-actions"
          :status="humanActions.status.value"
          :error="humanActions.error.value"
          :empty="humanActions.status.value === 'empty'"
          empty-message="Sin acciones humanas registradas"
          @retry="humanActions.reload"
        >
          <div v-if="humanActions.data.value" class="space-y-3">
            <div class="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <div class="rounded border border-border bg-background p-3 text-center">
                <p class="text-xl font-bold text-foreground">{{ humanActions.data.value.total ?? 0 }}</p>
                <p class="text-[10px] uppercase text-muted-foreground">Total</p>
              </div>
              <div class="rounded border border-warning/40 bg-warning/10 p-3 text-center">
                <p class="text-xl font-bold text-warning">{{ humanActions.data.value.blocked_on_user ?? 0 }}</p>
                <p class="text-[10px] uppercase text-muted-foreground">Bloqueadas por vos</p>
              </div>
              <div class="rounded border border-info/40 bg-info/10 p-3 text-center">
                <p class="text-xl font-bold text-info">{{ humanActions.data.value.ready_for_authorization ?? 0 }}</p>
                <p class="text-[10px] uppercase text-muted-foreground">Listas p/ autorizar</p>
              </div>
              <div class="rounded border border-border bg-background p-3 text-center">
                <p class="text-xl font-bold text-muted-foreground">{{ humanActions.data.value.completed ?? 0 }}</p>
                <p class="text-[10px] uppercase text-muted-foreground">Completadas</p>
              </div>
            </div>
            <ObjectView :value="humanActions.data.value.by_state" />
          </div>
        </Panel>

        <Panel
          title="Alertas activas"
          endpoint="GET /api/alerts/active"
          :status="alerts.status.value"
          :error="alerts.error.value"
          :empty="alerts.status.value === 'empty'"
          empty-message="Sin alertas activas"
          @retry="alerts.reload"
        >
          <ObjectView :value="alerts.data.value" />
        </Panel>
      </div>
    </div>
  </AppShell>
</template>
