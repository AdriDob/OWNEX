<script setup lang="ts">
import { ref } from 'vue'
import { useLayoutStore } from '@/stores/layout'
import { t } from '@/i18n/es'

const layout = useLayoutStore()
const draft = ref('')
const messages = ref<{ role: 'user' | 'assistant'; text: string }[]>([
  { role: 'assistant', text: 'Hola. Soy el copiloto de OWNEX. La API de sesiones de Devin todavía está pendiente — por ahora puedo ayudarte a navegar el workspace.' },
])

function send() {
  const text = draft.value.trim()
  if (!text) return
  messages.value.push({ role: 'user', text })
  draft.value = ''
  messages.value.push({ role: 'assistant', text: t('devinPending') })
}
</script>

<template>
  <div class="flex flex-col h-full">
    <div class="h-11 shrink-0 border-b border-border flex items-center gap-2 px-3">
      <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" class="text-accent-2">
        <path d="M8 1l1.8 4.7L14.5 7l-4.7 1.8L8 13.5 6.2 8.8 1.5 7l4.7-1.3z" />
      </svg>
      <span class="text-xs font-semibold text-text">{{ t('chat') }} · Devin</span>
      <button
        class="ml-auto p-1 rounded text-text-faint hover:text-text"
        :title="t('chat')"
        @click="layout.chatCollapsed = true"
      >
        <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5">
          <path d="M6 3l5 5-5 5" />
        </svg>
      </button>
    </div>

    <div class="flex-1 overflow-y-auto p-3 space-y-3">
      <div
        v-for="(m, i) in messages"
        :key="i"
        class="max-w-[90%] rounded-lg px-3 py-2 text-[13px] leading-relaxed"
        :class="
          m.role === 'user'
            ? 'ml-auto bg-accent/25 text-text border border-accent/30'
            : 'bg-panel-2 border border-border text-text-dim'
        "
      >
        {{ m.text }}
      </div>
    </div>

    <div class="shrink-0 border-t border-border p-2">
      <div class="flex items-center gap-2">
        <input
          v-model="draft"
          type="text"
          :placeholder="t('devinPending')"
          class="flex-1 bg-panel-2 border border-border rounded-md px-3 py-1.5 text-[13px] text-text placeholder:text-text-faint"
          @keydown.enter="send"
        />
        <button
          class="px-3 py-1.5 rounded-md bg-accent/80 hover:bg-accent text-white text-xs font-medium disabled:opacity-40"
          :disabled="!draft.trim()"
          @click="send"
        >
          {{ t('send') }}
        </button>
      </div>
      <p class="mt-1.5 text-[10px] text-text-faint text-center">{{ t('devinPending') }}</p>
    </div>
  </div>
</template>
