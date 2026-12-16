<script setup lang="ts">
import type { Guide } from '@/lib/guide-types'

defineProps<{
  guide: Guide
  loading?: boolean
  error?: string
}>()

const emit = defineEmits<{
  complete: [stepId: string]
}>()

const stepClass: Record<string, string> = {
  completed: 'bg-success/20 text-success',
  pending: 'bg-surface-hover text-muted-foreground',
  blocked: 'bg-destructive/20 text-destructive',
  in_progress: 'bg-primary/20 text-primary',
}
</script>

<template>
  <div class="rounded border border-border bg-surface p-3 text-xs">
    <div v-if="loading" class="text-muted-foreground">Cargando guía…</div>
    <div v-else-if="error" class="text-destructive">{{ error }}</div>
    <template v-else>
      <div class="mb-2 flex items-center justify-between">
        <span class="font-medium">Guía de ejecución</span>
        <span v-if="guide.progress" class="text-muted-foreground">
          {{ guide.progress.completed }}/{{ guide.progress.total }} pasos · {{ guide.progress.pct }}%
        </span>
      </div>
      <div v-if="guide.progress" class="mb-3 h-1.5 rounded bg-surface-hover">
        <div
          class="h-1.5 rounded bg-primary transition-all"
          :style="{ width: `${guide.progress.pct ?? 0}%` }"
        />
      </div>
      <ol class="space-y-2">
        <li v-for="step in guide.steps ?? []" :key="step.id" class="flex items-start gap-2">
          <span
            class="mt-0.5 shrink-0 rounded px-1.5 py-0.5 text-xs"
            :class="stepClass[step.status ?? 'pending'] ?? stepClass.pending"
          >
            {{ step.status ?? 'pending' }}
          </span>
          <div class="min-w-0 flex-1">
            <div class="font-medium">{{ step.title }}</div>
            <div v-if="step.instruction || step.detail" class="text-muted-foreground">
              {{ step.instruction ?? step.detail }}
            </div>
            <div v-if="step.actor_label" class="text-muted-foreground/70">Actor: {{ step.actor_label }}</div>
            <a
              v-if="step.url"
              :href="step.url"
              target="_blank"
              rel="noopener noreferrer"
              class="text-primary hover:underline"
              >{{ step.url }} ↗</a
            >
          </div>
          <button
            v-if="step.status === 'pending'"
            class="shrink-0 rounded bg-surface-hover px-2 py-0.5 text-xs hover:bg-surface"
            title="Marcar como completado (confirmación del owner)"
            @click="emit('complete', step.id)"
          >
            Completar
          </button>
        </li>
      </ol>
      <div v-if="guide.where_to_go?.platform_url || guide.where_to_go?.opportunity_url" class="mt-3 border-t border-border/60 pt-2">
        <div class="mb-1 font-medium text-muted-foreground">Dónde ir</div>
        <a
          v-if="guide.where_to_go.platform_url"
          :href="guide.where_to_go.platform_url"
          target="_blank"
          rel="noopener noreferrer"
          class="mr-3 text-primary hover:underline"
        >
          Plataforma ↗
        </a>
        <a
          v-if="guide.where_to_go.opportunity_url"
          :href="guide.where_to_go.opportunity_url"
          target="_blank"
          rel="noopener noreferrer"
          class="text-primary hover:underline"
        >
          Oportunidad ↗
        </a>
        <p v-if="guide.where_to_go.notes" class="mt-1 text-muted-foreground/70">{{ guide.where_to_go.notes }}</p>
      </div>
    </template>
  </div>
</template>
