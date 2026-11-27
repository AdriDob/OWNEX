<script setup lang="ts">
import { computed, useSlots } from 'vue'

const props = defineProps<{
  loading?: boolean
  error?: string | null
  empty?: boolean
  disconnected?: boolean
  emptyMessage?: string
}>()

const emit = defineEmits<{ retry: [] }>()
const slots = useSlots()

const state = computed<'loading' | 'error' | 'empty' | 'disconnected' | 'content'>(() => {
  if (props.loading) return 'loading'
  if (props.disconnected) return 'disconnected'
  if (props.error) return 'error'
  if (props.empty) return 'empty'
  return 'content'
})
</script>

<template>
  <div>
    <div v-if="state === 'loading'" class="flex items-center gap-2 py-6 text-sm text-muted-foreground">
      <span class="inline-block h-3 w-3 animate-spin rounded-full border-2 border-primary border-t-transparent" />
      Cargando…
    </div>

    <div v-else-if="state === 'disconnected'" class="rounded border border-destructive/40 bg-destructive/10 p-4">
      <p class="text-sm font-medium text-destructive">{{ error || 'Backend desconectado' }}</p>
      <p class="mt-1 text-xs text-muted-foreground">El frontend no pudo alcanzar la API. Verificá que el backend esté corriendo.</p>
      <button
        class="mt-3 rounded bg-destructive/20 px-3 py-1 text-xs font-medium text-destructive hover:bg-destructive/30"
        @click="emit('retry')"
      >
        Reintentar
      </button>
    </div>

    <div v-else-if="state === 'error'" class="rounded border border-destructive/40 bg-destructive/10 p-4">
      <p class="text-sm font-medium text-destructive">Error</p>
      <p class="mt-1 text-xs text-muted-foreground">{{ error }}</p>
      <button
        class="mt-3 rounded bg-destructive/20 px-3 py-1 text-xs font-medium text-destructive hover:bg-destructive/30"
        @click="emit('retry')"
      >
        Reintentar
      </button>
    </div>

    <div v-else-if="state === 'empty'" class="py-6 text-center text-sm text-muted-foreground">
      {{ emptyMessage || 'Sin datos' }}
    </div>

    <slot v-else-if="slots.default" />
  </div>
</template>
