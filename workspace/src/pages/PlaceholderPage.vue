<script setup lang="ts">
import { defineProps } from 'vue'
import { t } from '@/i18n/es'

defineProps<{ title: string }>()
</script>

<template>
  <div class="h-full flex flex-col items-center justify-center text-center">
    <div class="w-12 h-12 rounded-xl border border-border bg-panel-2 flex items-center justify-center text-text-faint text-xl font-bold mb-3">
      {{ title.slice(0, 1) }}
    </div>
    <h2 class="text-base font-semibold text-text">{{ title }}</h2>
    <p class="mt-1 text-xs text-text-faint">{{ t('comingSoon') }}</p>
  </div>
</template>
