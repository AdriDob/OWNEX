<script setup lang="ts">
import { computed } from 'vue'
import { classifyProvenance, provenanceOf } from '@/lib/provenance'

const props = defineProps<{
  /** Raw status/token value, OR a full record (uses provenanceOf). */
  value?: unknown
  record?: Record<string, unknown> | null
  class?: string
}>()

const meta = computed(() => {
  if (props.record) return provenanceOf(props.record)
  return classifyProvenance(props.value)
})

const variantClass = computed(() => {
  switch (meta.value.variant) {
    case 'success':
      return 'border-success/50 bg-success/10 text-success'
    case 'info':
      return 'border-info/50 bg-info/10 text-info'
    case 'warning':
      return 'border-warning/50 bg-warning/10 text-warning'
    case 'danger':
      return 'border-destructive/50 bg-destructive/10 text-destructive'
    default:
      return 'border-border bg-surface text-muted-foreground'
  }
})
</script>

<template>
  <span
    class="inline-flex items-center rounded border px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider"
    :class="[variantClass, props.class]"
    :title="meta.hint"
  >
    {{ meta.label }}
  </span>
</template>
