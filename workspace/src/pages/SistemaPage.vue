<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { get } from '@/lib/api'
import type { HealthResponse, SystemHealth } from '@/lib/types'
import { t } from '@/i18n/es'

const health = ref<SystemHealth | null>(null)
const version = ref<HealthResponse | null>(null)
const loading = ref(true)
const error = ref('')

onMounted(async () => {
  const [h, v] = await Promise.allSettled([
    get<SystemHealth>('/api/system/health'),
    get<HealthResponse>('/api/health'),
  ])
  if (h.status === 'fulfilled') health.value = h.value
  if (v.status === 'fulfilled') version.value = v.value
  if (h.status === 'rejected' && v.status === 'rejected') {
    error.value = h.reason instanceof Error ? h.reason.message : String(h.reason)
  }
  loading.value = false
})
</script>

<template>
  <div class="space-y-4 max-w-4xl">
    <h2 class="text-base font-semibold text-text">{{ t('services') }} / {{ t('system') }}</h2>
    <p v-if="error" class="text-xs text-bad">{{ t('error') }}: {{ error }}</p>
    <p v-else-if="loading" class="text-xs text-text-faint">{{ t('loading') }}</p>

    <template v-else>
      <div class="rounded-lg border border-border bg-panel p-3">
        <div class="text-xs font-semibold text-text-dim mb-2">/api/health</div>
        <pre class="text-[11px] text-text-dim overflow-x-auto">{{ JSON.stringify(version, null, 2) }}</pre>
      </div>
      <div class="rounded-lg border border-border bg-panel p-3">
        <div class="text-xs font-semibold text-text-dim mb-2">/api/system/health</div>
        <pre class="text-[11px] text-text-dim overflow-x-auto max-h-96">{{ JSON.stringify(health, null, 2) }}</pre>
      </div>
    </template>
  </div>
</template>
