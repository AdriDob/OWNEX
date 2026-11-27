<script setup lang="ts">
import { computed, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import AppShell from '@/components/AppShell.vue'
import Panel from '@/components/ui/Panel.vue'
import ObjectView from '@/components/ui/ObjectView.vue'
import ProvenanceBadge from '@/components/ui/ProvenanceBadge.vue'
import { useEndpoint } from '@/lib/useEndpoint'

const route = useRoute()
const router = useRouter()
const kind = computed(() => String(route.params.kind))
const id = computed(() => String(route.params.id))

// ── WorkBank item ───────────────────────────────────────────────────
const wbItem = useEndpoint<Record<string, unknown>>(() => `/direct-work/workbank/${id.value}`, {
  immediate: kind.value === 'workbank',
})
const wbGuide = useEndpoint<Record<string, unknown>>(() => `/api/guided-earning/workbank/${id.value}/workspace`, {
  immediate: kind.value === 'workbank',
})
const wbProgress = useEndpoint<Record<string, unknown>>(() => `/api/guided-earning/workbank/${id.value}/progress`, {
  immediate: kind.value === 'workbank',
})

// ── Live opportunity (list-find: no single-item route exists) ───────
const liveList = useEndpoint<{ opportunities?: Record<string, unknown>[] }>('/api/discovery/live/opportunities', {
  params: () => ({ limit: 1000 }),
  immediate: kind.value === 'live',
})
const liveItem = computed(() => {
  const items = liveList.data.value?.opportunities ?? []
  return items.find((o) => String(o.id) === id.value) ?? null
})

// ── Store target ────────────────────────────────────────────────────
const target = useEndpoint<Record<string, unknown>>(() => `/api/targets/${id.value}`, {
  immediate: kind.value === 'store',
})
const targetSummary = useEndpoint<Record<string, unknown>>(() => `/api/targets/${id.value}/summary`, {
  immediate: kind.value === 'store',
})

const record = computed<Record<string, unknown> | null>(() => {
  if (kind.value === 'workbank') return (wbItem.data.value as Record<string, unknown>) ?? null
  if (kind.value === 'live') return liveItem.value
  if (kind.value === 'store') return (target.data.value as Record<string, unknown>) ?? null
  return null
})

// Re-fetch when route params change (same component instance reused).
watch([kind, id], () => {
  wbItem.reload(); wbGuide.reload(); wbProgress.reload()
  liveList.reload(); target.reload(); targetSummary.reload()
})

const title = computed(() => {
  const r = record.value
  return String(r?.title ?? r?.name ?? r?.domain ?? `${kind.value}:${id.value}`)
})
</script>

<template>
  <AppShell>
    <div class="space-y-4">
      <div class="flex items-center gap-3">
        <button class="text-xs text-muted-foreground hover:text-foreground" @click="router.back()">← Volver</button>
        <h1 class="truncate text-lg font-bold text-foreground">{{ title }}</h1>
        <ProvenanceBadge :record="record" />
      </div>

      <!-- WorkBank detail -->
      <template v-if="kind === 'workbank'">
        <Panel title="Registro del ítem" endpoint="GET /direct-work/workbank/{id}" :status="wbItem.status.value" :error="wbItem.error.value" :empty="wbItem.status.value === 'empty'" @retry="wbItem.reload">
          <ObjectView :value="wbItem.data.value" />
        </Panel>

        <div class="grid grid-cols-1 gap-4 xl:grid-cols-2">
          <Panel title="Workspace guiado" endpoint="GET /api/guided-earning/workbank/{id}/workspace" :status="wbGuide.status.value" :error="wbGuide.error.value" :empty="wbGuide.status.value === 'empty'" @retry="wbGuide.reload">
            <ObjectView :value="wbGuide.data.value" />
          </Panel>
          <Panel title="Progreso" endpoint="GET /api/guided-earning/workbank/{id}/progress" :status="wbProgress.status.value" :error="wbProgress.error.value" :empty="wbProgress.status.value === 'empty'" @retry="wbProgress.reload">
            <ObjectView :value="wbProgress.data.value" />
          </Panel>
        </div>
      </template>

      <!-- Live opportunity detail -->
      <template v-else-if="kind === 'live'">
        <Panel title="Oportunidad live" endpoint="GET /api/discovery/live/opportunities (filtrada por id)" :status="liveList.status.value" :error="liveList.error.value" :empty="!liveItem" empty-message="Oportunidad no encontrada en el pipeline live" @retry="liveList.reload">
          <ObjectView :value="liveItem" />
        </Panel>
      </template>

      <!-- Store target detail -->
      <template v-else-if="kind === 'store'">
        <Panel title="Target" endpoint="GET /api/targets/{id}" :status="target.status.value" :error="target.error.value" :empty="target.status.value === 'empty'" @retry="target.reload">
          <ObjectView :value="target.data.value" />
        </Panel>
        <Panel title="Summary" endpoint="GET /api/targets/{id}/summary" :status="targetSummary.status.value" :error="targetSummary.error.value" :empty="targetSummary.status.value === 'empty'" @retry="targetSummary.reload">
          <ObjectView :value="targetSummary.data.value" />
        </Panel>
      </template>

      <p v-else class="text-sm text-muted-foreground">Tipo de detalle desconocido: {{ kind }}</p>
    </div>
  </AppShell>
</template>
