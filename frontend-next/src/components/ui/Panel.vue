<script setup lang="ts">
import { ref } from 'vue'
import type { EndpointStatus } from '@/lib/useEndpoint'
import DataState from './DataState.vue'

defineProps<{
  title: string
  /** Endpoint shown for traceability (e.g. "GET /api/overview"). */
  endpoint?: string
  status: EndpointStatus
  error?: string | null
  empty?: boolean
  emptyMessage?: string
}>()

const emit = defineEmits<{ retry: [] }>()
const refreshing = ref(false)

async function onRetry() {
  refreshing.value = true
  emit('retry')
  // reload() flips status to 'loading'; clear the flag shortly after
  setTimeout(() => (refreshing.value = false), 400)
}
</script>

<template>
  <section class="rounded-lg border border-border bg-surface">
    <header class="flex items-center justify-between border-b border-border px-4 py-2.5">
      <div class="min-w-0">
        <h3 class="truncate text-sm font-semibold text-foreground">{{ title }}</h3>
        <p v-if="endpoint" class="truncate font-mono text-[10px] text-muted-foreground">{{ endpoint }}</p>
      </div>
      <button
        class="rounded px-2 py-1 text-xs text-muted-foreground hover:bg-surface-hover hover:text-foreground"
        :disabled="refreshing || status === 'loading'"
        @click="onRetry"
      >
        ↻
      </button>
    </header>
    <div class="p-4">
      <DataState
        :loading="status === 'loading'"
        :error="error"
        :empty="empty"
        :disconnected="status === 'disconnected'"
        :empty-message="emptyMessage"
        @retry="onRetry"
      >
        <slot />
      </DataState>
    </div>
  </section>
</template>
