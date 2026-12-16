<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { get } from '@/lib/api'
import type { InvestSummary } from '@/lib/types'
import { t } from '@/i18n/es'

const summary = ref<InvestSummary | null>(null)
const loading = ref(true)
const error = ref('')

onMounted(async () => {
  try {
    summary.value = await get<InvestSummary>('/api/workspace/invest/summary')
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e)
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <div class="space-y-4 max-w-4xl">
    <h2 class="text-base font-semibold text-text">{{ t('overview') }}</h2>
    <p v-if="error" class="text-xs text-bad">{{ t('error') }}: {{ error }}</p>
    <p v-else-if="loading" class="text-xs text-text-faint">{{ t('loading') }}</p>

    <template v-else-if="summary">
      <div class="grid grid-cols-2 md:grid-cols-4 gap-3">
        <div class="rounded-lg border border-border bg-panel p-3">
          <div class="text-[10px] uppercase tracking-wider text-text-faint">Patrimonio</div>
          <div class="mt-1 text-lg font-semibold text-text">
            {{ summary.total_value_usd != null ? `$${Number(summary.total_value_usd).toLocaleString()}` : summary.total_value != null ? `$${Number(summary.total_value).toLocaleString()}` : '—' }}
          </div>
        </div>
        <div class="rounded-lg border border-border bg-panel p-3">
          <div class="text-[10px] uppercase tracking-wider text-text-faint">PnL</div>
          <div class="mt-1 text-lg font-semibold" :class="(summary.pnl ?? 0) >= 0 ? 'text-ok' : 'text-bad'">
            {{ summary.pnl != null ? `$${Number(summary.pnl).toLocaleString()}` : '—' }}
          </div>
        </div>
        <div class="rounded-lg border border-border bg-panel p-3">
          <div class="text-[10px] uppercase tracking-wider text-text-faint">Conexiones</div>
          <div class="mt-1 text-lg font-semibold text-text">
            {{ summary.connections?.connected ?? '—' }}/{{ summary.connections?.total ?? '—' }}
          </div>
        </div>
        <div class="rounded-lg border border-border bg-panel p-3">
          <div class="text-[10px] uppercase tracking-wider text-text-faint">Posiciones</div>
          <div class="mt-1 text-lg font-semibold text-text">{{ summary.positions?.length ?? '—' }}</div>
        </div>
      </div>
      <div class="rounded-lg border border-border bg-panel p-3">
        <div class="text-xs font-semibold text-text-dim mb-2">Raw summary</div>
        <pre class="text-[11px] text-text-dim overflow-x-auto max-h-80">{{ JSON.stringify(summary, null, 2) }}</pre>
      </div>
    </template>
    <p v-else class="text-xs text-text-faint">{{ t('empty') }}</p>
  </div>
</template>
