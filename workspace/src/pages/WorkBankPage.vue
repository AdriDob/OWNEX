<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { get } from '@/lib/api'
import type { WorkBankItem, WorkBankResponse } from '@/lib/types'
import { t } from '@/i18n/es'

const items = ref<WorkBankItem[]>([])
const loading = ref(true)
const error = ref('')

function normalize(r: WorkBankResponse): WorkBankItem[] {
  if (Array.isArray(r.items)) return r.items
  if (Array.isArray(r.workbank)) return r.workbank
  return []
}

onMounted(async () => {
  try {
    const res = await get<WorkBankResponse>('/api/workspace/earn/workbank')
    items.value = normalize(res)
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e)
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <div class="space-y-3">
    <div class="flex items-center justify-between">
      <h2 class="text-base font-semibold text-text">{{ t('workbank') }}</h2>
      <span class="text-xs text-text-faint">{{ items.length }} {{ t('items') }}</span>
    </div>

    <p v-if="error" class="text-xs text-bad">{{ t('error') }}: {{ error }}</p>
    <p v-else-if="loading" class="text-xs text-text-faint">{{ t('loading') }}</p>
    <p v-else-if="items.length === 0" class="text-xs text-text-faint">{{ t('empty') }} — /api/workspace/earn/workbank pendiente</p>

    <div v-else class="rounded-lg border border-border bg-panel overflow-x-auto">
      <table class="w-full text-left text-[13px]">
        <thead>
          <tr class="border-b border-border text-[10px] uppercase tracking-wider text-text-faint">
            <th class="px-3 py-2 font-medium">Título</th>
            <th class="px-3 py-2 font-medium">Fuente</th>
            <th class="px-3 py-2 font-medium">Estado</th>
            <th class="px-3 py-2 font-medium">Recompensa</th>
            <th class="px-3 py-2 font-medium">Deadline</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="item in items" :key="item.id" class="border-b border-border/50 last:border-0 hover:bg-panel-2">
            <td class="px-3 py-2 text-text max-w-[280px] truncate">{{ item.title }}</td>
            <td class="px-3 py-2 text-text-dim">{{ item.source ?? '—' }}</td>
            <td class="px-3 py-2">
              <span
                class="px-1.5 py-0.5 rounded text-[10px] font-medium"
                :class="item.status === 'available' || item.status === 'pending' ? 'bg-accent/15 text-accent-2' : 'bg-panel-2 text-text-dim'"
              >
                {{ item.status ?? '—' }}
              </span>
            </td>
            <td class="px-3 py-2 text-text-dim">{{ item.reward ?? item.payout ?? '—' }}</td>
            <td class="px-3 py-2 text-text-faint">{{ item.deadline ?? '—' }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>
