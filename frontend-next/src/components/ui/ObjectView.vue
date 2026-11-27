<script setup lang="ts">
import { computed, useSlots } from 'vue'
import DataState from './DataState.vue'
import ProvenanceBadge from './ProvenanceBadge.vue'

/**
 * Generic JSON renderer — renders REAL backend payloads honestly:
 * objects → key/value grid, arrays → item list, status-ish fields get
 * provenance badges automatically. No invented fields, no decoration.
 */

const props = defineProps<{
  value: unknown
  depth?: number
  fieldName?: string
}>()

const slots = useSlots()
const depth = computed(() => props.depth ?? 0)

const STATUS_FIELDS = new Set([
  'status',
  'state',
  'provenance',
  'provenance_level',
  'mode',
  'verification',
  'verification_status',
  'readiness',
  'confidence',
  'health',
  'reward_status',
])

function isStatusField(name: string): boolean {
  return STATUS_FIELDS.has(name.toLowerCase())
}

function isPrimitive(v: unknown): boolean {
  return v === null || ['string', 'number', 'boolean'].includes(typeof v)
}

function fmt(v: unknown): string {
  if (v === null || v === undefined) return '—'
  if (typeof v === 'boolean') return v ? 'sí' : 'no'
  if (typeof v === 'number') return Number.isInteger(v) ? String(v) : v.toFixed(4)
  return String(v)
}

function entries(v: Record<string, unknown>): [string, unknown][] {
  return Object.entries(v)
}

const itemLabel = (v: unknown, i: number): string => {
  if (v && typeof v === 'object' && !Array.isArray(v)) {
    const o = v as Record<string, unknown>
    return String(o.title ?? o.name ?? o.id ?? o.platform ?? `Item ${i + 1}`)
  }
  return fmt(v)
}
</script>

<template>
  <div>
    <!-- primitive -->
    <template v-if="isPrimitive(value)">
      <ProvenanceBadge v-if="fieldName && isStatusField(fieldName)" :value="value" class="mr-2" />
      <span class="text-sm text-foreground">{{ fmt(value) }}</span>
    </template>

    <!-- array -->
    <ul v-else-if="Array.isArray(value)" class="space-y-2">
      <li
        v-for="(item, i) in value"
        :key="i"
        class="rounded border border-border bg-surface/60 p-3"
      >
        <ObjectView v-if="!isPrimitive(item) && depth < 4" :value="item" :depth="depth + 1" />
        <template v-else>
          <ProvenanceBadge
            v-if="fieldName && isStatusField(fieldName)"
            :value="item"
            class="mr-2"
          />
          <span class="text-sm">{{ itemLabel(item, i) }}</span>
        </template>
      </li>
      <li v-if="value.length === 0" class="text-sm text-muted-foreground">(vacío)</li>
    </ul>

    <!-- object -->
    <dl v-else-if="depth < 5" class="grid grid-cols-1 gap-x-6 gap-y-1.5 sm:grid-cols-2">
      <template v-for="[k, v] in entries(value as Record<string, unknown>)" :key="k">
        <dt class="text-xs font-medium uppercase tracking-wide text-muted-foreground">{{ k }}</dt>
        <dd class="min-w-0 text-sm">
          <ObjectView :value="v" :depth="depth + 1" :field-name="k" />
        </dd>
      </template>
    </dl>

    <pre v-else class="overflow-x-auto rounded bg-surface p-2 text-xs">{{ JSON.stringify(value, null, 2) }}</pre>
  </div>
</template>
