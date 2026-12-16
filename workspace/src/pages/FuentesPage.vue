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
    const res = await get<OpportunitiesResponse>('/api/workspace/earn/sources')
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
    <h2 class="text-base font-semibold text-text">{{ t('sources') }}</h2>
    <p v-if="error" class="text-xs text-bad">{{ t('error') }}: {{ error }}</p>
    <p v-else-if="loading" class="text-xs text-text-faint">{{ t('loading') }}</p>
    <div v-else class="grid gap-2 md:grid-cols-3">
      <div
        v-for="s in items"
        :key="s.id"
        class="rounded-lg border border-border bg-panel p-3"
      >
        <div class="text-sm text-text">{{ s.title }}</div>
        <div class="mt-1 text-[11px] text-text-faint">{{ s.platform ?? s.status ?? '—' }}</div>
      </div>
      <div v-if="items.length === 0" class="text-xs text-text-faint md:col-span-3">{{ t('empty') }} — /api/workspace/earn/sources pendiente</div>
    </div>
  </div>
</template>
