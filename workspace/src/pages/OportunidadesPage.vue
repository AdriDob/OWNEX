<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { get } from '@/lib/api'
import type { Opportunity, OpportunitiesResponse } from '@/lib/types'
import { t } from '@/i18n/es'

const items = ref<Opportunity[]>([])
const loading = ref(true)
const error = ref('')

onMounted(async () => {
  try {
    const res = await get<OpportunitiesResponse>('/api/workspace/earn/opportunities')
    items.value = res.items ?? res.opportunities ?? []
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e)
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <div class="space-y-3">
    <h2 class="text-base font-semibold text-text">{{ t('opportunities') }}</h2>
    <p v-if="error" class="text-xs text-bad">{{ t('error') }}: {{ error }}</p>
    <p v-else-if="loading" class="text-xs text-text-faint">{{ t('loading') }}</p>
    <p v-else-if="items.length === 0" class="text-xs text-text-faint">{{ t('empty') }} — /api/workspace/earn/opportunities pendiente</p>
    <div v-else class="grid gap-2 md:grid-cols-2">
      <div
        v-for="o in items"
        :key="o.id"
        class="rounded-lg border border-border bg-panel p-3"
      >
        <div class="flex items-center justify-between gap-2">
          <span class="text-sm text-text truncate">{{ o.title }}</span>
          <span class="text-[10px] px-1.5 py-0.5 rounded bg-accent/15 text-accent-2 shrink-0">{{ o.status ?? '—' }}</span>
        </div>
        <div class="mt-1 flex items-center gap-3 text-[11px] text-text-faint">
          <span>{{ o.platform ?? '—' }}</span>
          <span v-if="o.bounty != null">{{ o.bounty }}</span>
          <span v-if="o.score != null">score {{ o.score }}</span>
        </div>
      </div>
    </div>
  </div>
</template>
