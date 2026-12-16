<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { get } from '@/lib/api'
import { useHealthStore } from '@/stores/auth'
import { useNotificationsStore } from '@/stores/notifications'
import type { HealthResponse, InvestSummary, WorkBankResponse } from '@/lib/types'
import { t } from '@/i18n/es'

const health = useHealthStore()
const notifications = useNotificationsStore()

const workbank = ref<WorkBankResponse | null>(null)
const invest = ref<InvestSummary | null>(null)
const sysHealth = ref<HealthResponse | null>(null)
const errors = ref<string[]>([])

function countItems(r: WorkBankResponse | null): number {
  return r?.items?.length ?? r?.workbank?.length ?? r?.total ?? 0
}

onMounted(async () => {
  const [wb, inv, sh] = await Promise.allSettled([
    get<WorkBankResponse>('/api/workspace/earn/workbank'),
    get<InvestSummary>('/api/workspace/invest/summary'),
    get<HealthResponse>('/api/system/health'),
  ])
  if (wb.status === 'fulfilled') workbank.value = wb.value
  else errors.value.push('workbank')
  if (inv.status === 'fulfilled') invest.value = inv.value
  else errors.value.push('invest')
  if (sh.status === 'fulfilled') sysHealth.value = sh.value
})
</script>

<template>
  <div class="space-y-4 max-w-5xl">
    <h2 class="text-lg font-semibold text-text">{{ t('today') }}</h2>

    <!-- health cards -->
    <div class="grid grid-cols-2 md:grid-cols-4 gap-3">
      <div class="rounded-lg border border-border bg-panel p-3">
        <div class="text-[10px] uppercase tracking-wider text-text-faint">API</div>
        <div class="mt-1 flex items-center gap-2">
          <span class="w-2 h-2 rounded-full" :class="health.status === 'ok' ? 'bg-ok' : health.status === 'down' ? 'bg-bad' : 'bg-warn'" />
          <span class="text-sm font-medium" :class="health.status === 'ok' ? 'text-ok' : 'text-warn'">{{ health.status }}</span>
        </div>
      </div>
      <div class="rounded-lg border border-border bg-panel p-3">
        <div class="text-[10px] uppercase tracking-wider text-text-faint">WorkBank</div>
        <div class="mt-1 text-sm font-medium text-text">{{ countItems(workbank) || '—' }}</div>
      </div>
      <div class="rounded-lg border border-border bg-panel p-3">
        <div class="text-[10px] uppercase tracking-wider text-text-faint">Notificaciones</div>
        <div class="mt-1 text-sm font-medium text-text">{{ notifications.unread }} {{ t('unreadSuffix') }}</div>
      </div>
      <div class="rounded-lg border border-border bg-panel p-3">
        <div class="text-[10px] uppercase tracking-wider text-text-faint">Patrimonio</div>
        <div class="mt-1 text-sm font-medium text-text">
          {{ invest?.total_value_usd != null ? `$${Number(invest.total_value_usd).toLocaleString()}` : '—' }}
        </div>
      </div>
    </div>

    <div v-if="errors.length" class="text-[11px] text-text-faint">
      {{ t('error') }}: {{ errors.join(', ') }} — facade /api/workspace/* pendiente
    </div>

    <div class="grid md:grid-cols-2 gap-3">
      <!-- notifications feed -->
      <div class="rounded-lg border border-border bg-panel">
        <div class="px-3 py-2 border-b border-border text-xs font-semibold text-text-dim">{{ t('notifications') }}</div>
        <div v-if="notifications.sorted.length === 0" class="px-3 py-6 text-center text-text-faint text-xs">{{ t('empty') }}</div>
        <div
          v-for="n in notifications.sorted.slice(0, 8)"
          :key="n.id"
          class="px-3 py-2 border-b border-border/50 last:border-0"
          :class="{ 'opacity-60': n.read }"
        >
          <div class="text-xs text-text truncate">{{ n.title }}</div>
          <div class="text-[11px] text-text-faint">{{ n.category ?? '' }} · {{ n.created_at ?? '' }}</div>
        </div>
      </div>

      <!-- system health -->
      <div class="rounded-lg border border-border bg-panel">
        <div class="px-3 py-2 border-b border-border text-xs font-semibold text-text-dim">Sistema</div>
        <pre v-if="sysHealth" class="px-3 py-2 text-[11px] text-text-dim overflow-x-auto max-h-64">{{ JSON.stringify(sysHealth, null, 2) }}</pre>
        <div v-else class="px-3 py-6 text-center text-text-faint text-xs">{{ t('empty') }}</div>
      </div>
    </div>
  </div>
</template>
