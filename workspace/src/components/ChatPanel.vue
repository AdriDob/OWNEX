<script setup lang="ts">
import { ref, watch } from 'vue'

import { getToken } from '@/lib/api'

interface ChatMsg {
  role: 'user' | 'assistant'
  content: string
  provider?: string
  error?: boolean
}

const STORAGE_KEY = 'ownex-workspace-chat-history'
const MAX_STORED = 50

function loadHistory(): ChatMsg[] {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return []
    const parsed = JSON.parse(raw) as ChatMsg[]
    return Array.isArray(parsed) ? parsed.slice(-MAX_STORED) : []
  } catch {
    return []
  }
}

const chatInput = ref('')
const chatHistory = ref<ChatMsg[]>(loadHistory())
const chatSending = ref(false)
const chatError = ref<string | null>(null)

watch(
  chatHistory,
  (msgs) => {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(msgs.slice(-MAX_STORED)))
    } catch {
      /* storage unavailable */
    }
  },
  { deep: true },
)

async function sendChat() {
  const msg = chatInput.value.trim()
  if (!msg || chatSending.value) return
  chatInput.value = ''
  chatError.value = null
  chatHistory.value.push({ role: 'user', content: msg })

  const history = chatHistory.value
    .slice(-20, -1)
    .map((m) => ({ role: m.role, content: m.content }))

  const assistantMsg: ChatMsg = { role: 'assistant', content: '' }
  chatHistory.value.push(assistantMsg)
  chatSending.value = true

  try {
    const token = getToken()
    const headers: Record<string, string> = { 'Content-Type': 'application/json' }
    if (token) headers['Authorization'] = `Bearer ${token}`

    const res = await fetch('/api/workspace/agents/chat/stream', {
      method: 'POST',
      headers,
      credentials: 'include',
      body: JSON.stringify({ message: msg, history, task_type: 'chat' }),
    })
    if (!res.ok || !res.body) {
      const text = await res.text().catch(() => '')
      assistantMsg.content = text || `HTTP ${res.status}`
      assistantMsg.error = true
      return
    }

    const reader = res.body.getReader()
    const decoder = new TextDecoder()
    let buffer = ''
    for (;;) {
      const { done, value } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      const frames = buffer.split('\n\n')
      buffer = frames.pop() ?? ''
      for (const frame of frames) {
        for (const line of frame.split('\n')) {
          if (!line.startsWith('data: ')) continue
          const data = line.slice(6)
          if (data === '[DONE]') continue
          if (data.startsWith('[ERROR]')) {
            assistantMsg.content += `\n⚠ ${data.slice(8)}`
            assistantMsg.error = true
            continue
          }
          assistantMsg.content += data
        }
      }
    }
    if (!assistantMsg.content) assistantMsg.content = '(sin respuesta)'
  } catch (e) {
    assistantMsg.content = e instanceof Error ? e.message : 'Error de chat'
    assistantMsg.error = true
    chatError.value = assistantMsg.content
  } finally {
    chatSending.value = false
  }
}

function clear() {
  chatHistory.value = []
  chatError.value = null
  try {
    localStorage.removeItem(STORAGE_KEY)
  } catch {
    /* storage unavailable */
  }
}

defineExpose({ clear })
</script>

<template>
  <div class="flex h-full flex-col">
    <div class="mb-2 flex items-center justify-between">
      <h3 class="text-sm font-semibold">Chat (COPILOT)</h3>
      <button class="text-xs text-muted-foreground hover:text-foreground" @click="clear">Limpiar</button>
    </div>
    <div class="mb-2 flex-1 space-y-2 overflow-y-auto rounded bg-background p-3">
      <p v-if="!chatHistory.length" class="text-xs text-muted-foreground">
        Chat real vía provider router (streaming SSE). La terminal sigue siendo el canal principal de Devin.
      </p>
      <div v-for="(m, i) in chatHistory" :key="i" class="text-sm">
        <span class="text-xs font-semibold" :class="m.role === 'user' ? 'text-primary' : 'text-success'">
          {{ m.role === 'user' ? 'Vos' : (m.provider ?? 'OWNEX') }}:
        </span>
        <span class="whitespace-pre-wrap" :class="{ 'text-destructive': m.error }"> {{ m.content }}</span>
      </div>
      <p v-if="chatSending" class="text-xs text-muted-foreground">Generando…</p>
    </div>
    <p v-if="chatError" class="mb-1 text-xs text-destructive">{{ chatError }}</p>
    <div class="flex gap-2">
      <input
        v-model="chatInput"
        type="text"
        placeholder="Mensaje…"
        class="flex-1 rounded border border-border bg-background px-3 py-1.5 text-sm"
        :disabled="chatSending"
        @keydown.enter="sendChat"
      />
      <button
        class="rounded bg-primary px-3 py-1.5 text-sm text-primary-foreground disabled:opacity-50"
        :disabled="chatSending || !chatInput.trim()"
        @click="sendChat"
      >
        Enviar
      </button>
    </div>
  </div>
</template>
