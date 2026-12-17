<script setup lang="ts">
import { onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'

import { api, getToken } from '@/lib/api'

interface ChatMsg {
  role: 'user' | 'assistant'
  content: string
  provider?: string
  error?: boolean
}

type ChatMode = 'chat' | 'reason' | 'code'

const MODE_LABELS: Record<ChatMode, string> = {
  chat: 'Chat',
  reason: 'Razonar',
  code: 'Código',
}

const QUICK_PROMPTS: { label: string; prompt: string }[] = [
  { label: '¿Qué está pasando?', prompt: '¿Qué está pasando en OWNEX ahora mismo? Resumí lo importante.' },
  { label: 'Pagos', prompt: '¿Hay pagos, bounties o rewards pendientes de cobro? ¿Qué falta para cobrarlos?' },
  { label: 'Jobs', prompt: '¿Qué jobs de los autopilots están corriendo y cuáles están fallando?' },
  { label: 'Próxima acción', prompt: '¿Cuál es la próxima mejor acción para generar ingresos?' },
]

const SECTION_NAMES: Record<string, string> = {
  '/hoy': 'Hoy',
  '/fuentes': 'Earn · Fuentes',
  '/oportunidades': 'Earn · Oportunidades',
  '/trabajo': 'Earn · WorkBank',
  '/entregas': 'Earn · Entregas',
  '/ingresos': 'Earn · Ingresos',
  '/inversiones': 'Invest · Overview',
  '/inversiones/portfolio': 'Invest · Portfolio',
  '/inversiones/conexiones': 'Invest · Conexiones',
  '/inversiones/trades': 'Invest · Trades',
  '/inversiones/riesgo': 'Invest · Riesgo',
  '/inversiones/lab': 'Invest · Income Lab',
  '/manage/ledger': 'Manage · Ledger',
  '/manage/presupuesto': 'Manage · Presupuesto',
  '/manage/automatizaciones': 'Manage · Automatizaciones',
  '/manage/resumen': 'Manage · Resumen',
  '/agentes/sesiones': 'Agentes · Sesiones',
  '/agentes/cola': 'Agentes · Cola',
  '/agentes/terminal': 'Agentes · Terminal',
  '/agentes/devin': 'Agentes · Devin',
  '/sistema': 'Sistema · Panel',
  '/sistema/servicios': 'Sistema · Servicios',
  '/sistema/logs': 'Sistema · Logs',
  '/sistema/notificaciones': 'Sistema · Notificaciones',
  '/sistema/remoto': 'Sistema · Control remoto',
}

const STORAGE_KEY = 'ownex-workspace-chat-history'
const MAX_STORED = 50
const CONTEXT_TTL_MS = 30_000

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

const route = useRoute()
const chatInput = ref('')
const chatHistory = ref<ChatMsg[]>(loadHistory())
const chatSending = ref(false)
const chatError = ref<string | null>(null)
const mode = ref<ChatMode>('chat')
const abortCtrl = ref<AbortController | null>(null)

let contextCache: { at: number; text: string } | null = null

async function buildContext(): Promise<string> {
  if (contextCache && Date.now() - contextCache.at < CONTEXT_TTL_MS) return contextCache.text
  const section = SECTION_NAMES[route.path] ?? route.path
  const parts: string[] = [`Sección actual del workspace: ${section} (${route.path}).`]
  try {
    const [health, wb, nba, notif, jobs] = await Promise.all([
      api.get<Record<string, unknown>>('/api/workspace/health').catch(() => null),
      api.get<Record<string, unknown>>('/api/workspace/earn/workbank').catch(() => null),
      api.get<Record<string, unknown>>('/api/workspace/earn/next-action').catch(() => null),
      api.get<{ notifications?: { read?: boolean }[] }>('/api/workspace/notifications', { limit: 100 }).catch(() => null),
      api.get<{ jobs?: { alive?: boolean; status?: string; lane?: string; id?: string }[] }>('/api/workspace/jobs').catch(() => null),
    ])
    if (health) {
      parts.push(
        `API: ${health.api ?? '?'} · scheduler: ${JSON.stringify(health.scheduler ?? null)} · workbank items: ${health.workbank_count ?? '?'}`,
      )
    }
    if (wb?.counts_by_status) parts.push(`WorkBank por estado: ${JSON.stringify(wb.counts_by_status)}`)
    if (nba) parts.push(`Próxima mejor acción: ${JSON.stringify(nba)}`)
    const unread = (notif?.notifications ?? []).filter((n) => !n.read).length
    if (unread) parts.push(`Notificaciones sin leer: ${unread}`)
    const alive = (jobs?.jobs ?? []).filter((j) => j.alive)
    if (alive.length) parts.push(`Jobs vivos: ${alive.map((j) => `${j.lane}/${j.id}`).join(', ')}`)
  } catch {
    /* context best-effort */
  }
  const text = `Sos el operador de OWNEX (sistema autónomo de ingresos: bug bounty, bounties de agentes, trading, trabajo directo). Respondé en español, breve y accionable. Estado actual del sistema: ${parts.join(' | ')}`
  contextCache = { at: Date.now(), text }
  return text
}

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

function stopChat() {
  abortCtrl.value?.abort()
}

async function sendChat(text?: string) {
  const msg = (text ?? chatInput.value).trim()
  if (!msg || chatSending.value) return
  if (!text) chatInput.value = ''
  chatError.value = null
  chatHistory.value.push({ role: 'user', content: msg })

  const history = chatHistory.value
    .slice(-20, -1)
    .map((m) => ({ role: m.role, content: m.content }))

  const assistantMsg: ChatMsg = { role: 'assistant', content: '' }
  chatHistory.value.push(assistantMsg)
  chatSending.value = true

  const ctrl = new AbortController()
  abortCtrl.value = ctrl

  try {
    const token = getToken()
    const headers: Record<string, string> = { 'Content-Type': 'application/json' }
    if (token) headers['Authorization'] = `Bearer ${token}`

    const context = await buildContext()
    const res = await fetch('/api/workspace/agents/chat/stream', {
      method: 'POST',
      headers,
      credentials: 'include',
      signal: ctrl.signal,
      body: JSON.stringify({ message: msg, history, task_type: mode.value, context }),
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
          if (data.startsWith('[PROVIDER]')) {
            assistantMsg.provider = data.slice(11).trim()
            continue
          }
          assistantMsg.content += data
        }
      }
    }
    if (!assistantMsg.content) assistantMsg.content = '(sin respuesta)'
  } catch (e) {
    if ((e as Error).name === 'AbortError') {
      assistantMsg.content += '\n⏹ detenido'
    } else {
      assistantMsg.content = e instanceof Error ? e.message : 'Error de chat'
      assistantMsg.error = true
      chatError.value = assistantMsg.content
    }
  } finally {
    chatSending.value = false
    abortCtrl.value = null
  }
}

function clear() {
  chatHistory.value = []
  chatError.value = null
  contextCache = null
  try {
    localStorage.removeItem(STORAGE_KEY)
  } catch {
    /* storage unavailable */
  }
}

onMounted(() => {
  void buildContext()
})

onUnmounted(() => abortCtrl.value?.abort())

defineExpose({ clear })
</script>

<template>
  <div class="flex h-full flex-col">
    <div class="mb-2 flex items-center justify-between">
      <div class="flex items-center gap-2">
        <h3 class="text-sm font-semibold">OWNEX</h3>
        <div class="flex rounded border border-border text-xs">
          <button
            v-for="m in (['chat', 'reason', 'code'] as ChatMode[])"
            :key="m"
            class="px-2 py-0.5 transition-colors"
            :class="mode === m ? 'bg-primary/20 text-foreground' : 'text-muted-foreground hover:bg-surface-hover'"
            :title="m === 'chat' ? 'Respuesta rápida' : m === 'reason' ? 'Análisis profundo' : 'Tareas de código (Devin/OpenCode)'"
            @click="mode = m"
          >
            {{ MODE_LABELS[m] }}
          </button>
        </div>
      </div>
      <button class="text-xs text-muted-foreground hover:text-foreground" @click="clear">Limpiar</button>
    </div>

    <div class="mb-2 flex-1 space-y-2 overflow-y-auto rounded bg-background p-3">
      <p v-if="!chatHistory.length" class="text-xs text-muted-foreground">
        Operador de OWNEX: consulta estado, pagos, jobs y oportunidades. El contexto de la sección actual se envía con cada mensaje.
      </p>
      <div v-for="(m, i) in chatHistory" :key="i" class="text-sm">
        <span class="text-xs font-semibold" :class="m.role === 'user' ? 'text-primary' : 'text-success'">
          {{ m.role === 'user' ? 'Vos' : (m.provider ?? 'OWNEX') }}:
        </span>
        <span class="whitespace-pre-wrap" :class="{ 'text-destructive': m.error }"> {{ m.content }}</span>
      </div>
      <p v-if="chatSending" class="text-xs text-muted-foreground">Generando…</p>
    </div>

    <div v-if="!chatHistory.length" class="mb-2 flex flex-wrap gap-1">
      <button
        v-for="q in QUICK_PROMPTS"
        :key="q.label"
        class="rounded bg-surface-hover px-2 py-1 text-xs text-muted-foreground transition-colors hover:text-foreground"
        @click="sendChat(q.prompt)"
      >
        {{ q.label }}
      </button>
    </div>

    <p v-if="chatError" class="mb-1 text-xs text-destructive">{{ chatError }}</p>
    <div class="flex gap-2">
      <input
        v-model="chatInput"
        type="text"
        placeholder="Preguntale a OWNEX…"
        class="flex-1 rounded border border-border bg-background px-3 py-1.5 text-sm"
        :disabled="chatSending"
        @keydown.enter="sendChat()"
      />
      <button
        v-if="chatSending"
        class="rounded bg-destructive/80 px-3 py-1.5 text-sm text-destructive-foreground"
        @click="stopChat"
      >
        Stop
      </button>
      <button
        v-else
        class="rounded bg-primary px-3 py-1.5 text-sm text-primary-foreground disabled:opacity-50"
        :disabled="!chatInput.trim()"
        @click="sendChat()"
      >
        Enviar
      </button>
    </div>
  </div>
</template>
