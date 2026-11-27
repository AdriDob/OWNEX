<script setup lang="ts">
import { computed } from 'vue'
import Badge from '@/components/ui/Badge.vue'
import { provenanceMeta, type ProvenanceVariant } from '@/lib/provenance'

/**
 * OWNEX V5.2 — Badge de procedencia.
 * Muestra de dónde viene un número: REAL / PENDIENTE / ESTIMADO / SIMULADO /
 * PAPER / MANUAL / DERIVADO / DESCONOCIDO / etc.
 *
 * Uso:
 *   <ProvenanceBadge token="estimated" />
 *   <ProvenanceBadge :token="status.provenance_level" />
 *   <ProvenanceBadge label="REALIZADO" variant="success" hint="Cobrado y confirmado" />
 */
interface Props {
  /** Token de procedencia (enum del backend, mode, status). */
  token?: string | null
  /** Override explícito de etiqueta (tiene precedencia sobre token). */
  label?: string
  variant?: ProvenanceVariant
  hint?: string
  size?: 'xs' | 'sm' | 'md'
}
const props = withDefaults(defineProps<Props>(), { size: 'xs' })

const meta = computed(() => {
  if (props.label) {
    return {
      label: props.label,
      variant: props.variant ?? ('default' as ProvenanceVariant),
      hint: props.hint ?? '',
    }
  }
  return provenanceMeta(props.token)
})
</script>

<template>
  <Badge :variant="meta.variant" :size="size" :title="meta.hint || undefined">
    {{ meta.label }}
  </Badge>
</template>
