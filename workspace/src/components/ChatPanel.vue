<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRoute } from 'vue-router'

import { api, getToken } from '@/lib/api'
import { type ChatAttachment, type ChatMsg, threadMatches, useChatStore } from '@/stores/chat'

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

const CONTEXT_TTL_MS = 30_000
const MAX_ATTACHMENTS = 12
// 3.75 MB raw crece como máximo a 5M caracteres en base64 (límite del backend).
const MAX_ATTACHMENT_BYTES = 3_750_000
const MAX_ATTACHMENT_CHARS = 5_000_000
const TEXT_ATTACHMENT_EXTENSIONS = new Set([
  '.c', '.cpp', '.cs', '.css', '.csv', '.go', '.h', '.html', '.ini', '.java', '.js', '.json', '.jsx', '.kt',
  '.log', '.md', '.php', '.py', '.rb', '.rs', '.sh', '.sql', '.swift', '.toml', '.ts', '.tsx', '.txt', '.vue',
  '.xml', '.yaml', '.yml',
])

const route = useRoute()
const chat = useChatStore()
const {
  threads,
  visibleThreads,
  archivedThreads,
  activeId,
  activeThread,
  newThread,
  selectThread,
  archiveThread,
  restoreThread,
  deleteThread,
  appendMessage,
  clearThread,
  retryLastUserMessage,
} = chat
const chatHistory = computed<ChatMsg[]>(() => activeThread.value?.messages ?? [])
const threadQuery = ref('')
const showArchived = ref(false)
const matchingVisibleThreads = computed(() => visibleThreads.value.filter((t) => threadMatches(t, threadQuery.value)))
const matchingArchivedThreads = computed(() => archivedThreads.value.filter((t) => threadMatches(t, threadQuery.value)))
const canRetry = computed(() => !!chatHistory.value[chatHistory.value.length - 1]?.error)

const chatInput = ref('')
const pendingAttachments = ref<ChatAttachment[]>([])
const fileInput = ref<HTMLInputElement | null>(null)
const chatSending = ref(false)
const chatError = ref<string | null>(null)
const mode = ref<ChatMode>('chat')
const abortCtrl = ref<AbortController | null>(null)

let contextCache: { at: number; text: string } | null = null

function isTextAttachment(file: File): boolean {
  const mime = file.type.toLowerCase()
  if (mime.startsWith('image/')) return false
  if (mime.startsWith('text/')) return true
  if (['application/json', 'application/xml', 'application/x-sh', 'application/javascript'].includes(mime)) return true
  const name = file.name.toLowerCase()
  return [...TEXT_ATTACHMENT_EXTENSIONS].some((ext) => name.endsWith(ext))
}

function readAsDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onerror = () => reject(reader.error ?? new Error('No se pudo leer el archivo'))
    reader.onload = () => {
      const result = typeof reader.result === 'string' ? reader.result : ''
      const comma = result.indexOf(',')
      resolve(comma >= 0 ? result.slice(comma + 1) : result)
    }
    reader.readAsDataURL(file)
  })
}

function openFilePicker() {
  fileInput.value?.click()
}

async function onAttachFiles(event: Event) {
  const input = event.target as HTMLInputElement
  const files = Array.from(input.files ?? [])
  input.value = ''
  if (!files.length) return
  chatError.value = null
  const room = MAX_ATTACHMENTS - pendingAttachments.value.length
  if (room <= 0) {
    chatError.value = `Máximo ${MAX_ATTACHMENTS} adjuntos por mensaje`
    return
  }
  if (files.length > room) chatError.value = `Se agregaron solo ${room} adjuntos (máximo ${MAX_ATTACHMENTS})`
  for (const file of files.slice(0, room)) {
    if (file.size > MAX_ATTACHMENT_BYTES) {
      chatError.value = `${file.name} supera el límite de ${MAX_ATTACHMENT_BYTES / 1_000_000} MB`
      continue
    }
    try {
      const text = isTextAttachment(file)
      const content = text ? await file.text() : await readAsDataUrl(file)
      if (content.length > MAX_ATTACHMENT_CHARS) {
        chatError.value = `${file.name} supera el límite de ${MAX_ATTACHMENT_CHARS} caracteres`
        continue
      }
      pendingAttachments.value.push({
        name: file.name,
        mime_type: file.type || undefined,
        content,
        encoding: text ? 'text' : 'base64',
        size: file.size,
      })
    } catch (e) {
      chatError.value = e instanceof Error ? e.message : `No se pudo adjuntar ${file.name}`
    }
  }
}

function removeAttachment(index: number) {
  pendingAttachments.value.splice(index, 1)
}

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

function stopChat() {
  abortCtrl.value?.abort()
}

async function sendChat(text?: string) {
  const msg = (text ?? chatInput.value).trim()
  if (!msg || chatSending.value) return
  if (!text) chatInput.value = ''
  chatError.value = null
  const attachments = pendingAttachments.value.slice()
  pendingAttachments.value = []
  appendMessage({
    role: 'user',
    content: msg,
    attachments: attachments.map(({ name, mime_type, size }) => ({ name, mime_type, size })),
  })

  const thread = activeThread.value
  const history = chatHistory.value
    .slice(-20, -1)
    .map((m) => ({ role: m.role, content: m.content }))

  appendMessage({ role: 'assistant', content: '' })
  const replyIndex = thread.messages.length - 1
  const reply = () => thread.messages[replyIndex] ?? { role: 'assistant' as const, content: '' }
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
      body: JSON.stringify({ message: msg, history, task_type: mode.value, context, attachments }),
    })
    if (!res.ok || !res.body) {
      const errorText = await res.text().catch(() => '')
      reply().content = errorText || `HTTP ${res.status}`
      reply().error = true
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
            reply().content += `\n⚠ ${data.slice(8)}`
            reply().error = true
            continue
          }
          if (data.startsWith('[PROVIDER]')) {
            reply().provider = data.slice(11).trim()
            continue
          }
          reply().content += data
        }
      }
    }
    if (!reply().content) reply().content = '(sin respuesta)'
  } catch (e) {
    if ((e as Error).name === 'AbortError') {
      reply().content += '\n⏹ detenido'
    } else {
      reply().content = e instanceof Error ? e.message : 'Error de chat'
      reply().error = true
      chatError.value = reply().content
    }
  } finally {
    chatSending.value = false
    abortCtrl.value = null
  }
}

function clear() {
  clearThread()
  pendingAttachments.value = []
  chatError.value = null
  contextCache = null
}

function openThread(id: string) {
  abortCtrl.value?.abort()
  chatError.value = null
  selectThread(id)
}

function startThread() {
  abortCtrl.value?.abort()
  chatError.value = null
  newThread()
}

function removeThread(id: string) {
  abortCtrl.value?.abort()
  chatError.value = null
  deleteThread(id)
}

function archiveCurrentThread() {
  abortCtrl.value?.abort()
  chatError.value = null
  archiveThread(activeId.value)
}

function toggleArchiveView() {
  showArchived.value = !showArchived.value
}

function restoreThreadById(id: string) {
  abortCtrl.value?.abort()
  chatError.value = null
  restoreThread(id)
}

function retryLast() {
  if (chatSending.value) return
  const user = retryLastUserMessage()
  if (!user) return
  chatError.value = null
  contextCache = null
  void sendChat(user.content)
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
      <div class="flex items-center gap-2">
        <button
          v-if="canRetry"
          class="text-xs text-muted-foreground hover:text-foreground"
          title="Reintentar el último mensaje"
          @click="retryLast"
        >
          Reintentar
        </button>
        <button class="text-xs text-muted-foreground hover:text-foreground" @click="clear">Limpiar</button>
      </div>
    </div>

    <div class="mb-2 flex items-center gap-1 border-b border-border pb-2 text-xs">
      <input
        v-model="threadQuery"
        type="search"
        placeholder="Buscar hilos…"
        class="min-w-0 flex-1 rounded border border-border bg-background px-2 py-0.5 text-xs"
      />
      <button
        class="shrink-0 rounded px-2 py-0.5 text-muted-foreground transition-colors hover:bg-surface-hover hover:text-foreground"
        title="Nueva conversación"
        @click="startThread"
      >
        +
      </button>
      <button
        v-if="visibleThreads.length > 1"
        class="shrink-0 rounded px-2 py-0.5 text-muted-foreground transition-colors hover:bg-surface-hover hover:text-foreground"
        title="Archivar conversación actual"
        @click="archiveCurrentThread"
      >
        Archivar
      </button>
      <button
        class="shrink-0 rounded px-2 py-0.5 text-muted-foreground transition-colors hover:bg-surface-hover hover:text-foreground"
        :title="showArchived ? 'Ocultar archivados' : 'Ver hilos archivados'"
        @click="toggleArchiveView"
      >
        Archivados ({{ archivedThreads.length }})
      </button>
      <button
        v-if="threads.length > 1"
        class="shrink-0 rounded px-2 py-0.5 text-muted-foreground transition-colors hover:bg-surface-hover hover:text-destructive"
        title="Borrar conversación actual"
        @click="removeThread(activeId)"
      >
        ×
      </button>
    </div>

    <div class="mb-2 flex items-center gap-1 overflow-x-auto text-xs">
      <button
        v-for="t in matchingVisibleThreads"
        :key="t.id"
        class="max-w-32 shrink-0 truncate rounded px-2 py-0.5 transition-colors"
        :class="t.id === activeId ? 'bg-primary/20 text-foreground' : 'text-muted-foreground hover:bg-surface-hover'"
        :title="t.title"
        @click="openThread(t.id)"
      >
        {{ t.title }}
      </button>
      <span v-if="!matchingVisibleThreads.length" class="text-muted-foreground">Sin hilos coincidentes</span>
    </div>

    <div v-if="showArchived" class="mb-2 flex items-center gap-1 overflow-x-auto border-b border-border pb-2 text-xs">
      <span class="shrink-0 text-muted-foreground">Archivados:</span>
      <template v-for="t in matchingArchivedThreads" :key="t.id">
        <button
          class="max-w-32 shrink-0 truncate rounded px-2 py-0.5 text-muted-foreground transition-colors hover:bg-surface-hover hover:text-foreground"
          :title="`Restaurar: ${t.title}`"
          @click="restoreThreadById(t.id)"
        >
          {{ t.title }}
        </button>
        <button
          class="shrink-0 rounded px-1 text-muted-foreground hover:text-destructive"
          :title="`Borrar: ${t.title}`"
          @click="removeThread(t.id)"
        >
          ×
        </button>
      </template>
      <span v-if="!matchingArchivedThreads.length" class="text-muted-foreground">Ninguno</span>
    </div>

    <div class="mb-2 flex-1 space-y-2 overflow-y-auto rounded bg-background p-3">
      <p v-if="!chatHistory.length" class="text-xs text-muted-foreground">
        Operador de OWNEX: chat textual para consultar estado, pagos, jobs y oportunidades. Adjuntá archivos, código,
        documentos, imágenes o logs. El contexto de la sección actual se envía con cada mensaje.
      </p>
      <div v-for="(m, i) in chatHistory" :key="i" class="text-sm">
        <span class="text-xs font-semibold" :class="m.role === 'user' ? 'text-primary' : 'text-success'">
          {{ m.role === 'user' ? 'Vos' : (m.provider ?? 'OWNEX') }}:
        </span>
        <span class="whitespace-pre-wrap" :class="{ 'text-destructive': m.error }"> {{ m.content }}</span>
        <div v-if="m.attachments?.length" class="mt-1 flex flex-wrap gap-1">
          <span
            v-for="(a, ai) in m.attachments"
            :key="`${a.name}-${ai}`"
            class="rounded bg-surface-hover px-1.5 py-0.5 text-[11px] text-muted-foreground"
          >
            {{ a.name }}
          </span>
        </div>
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
    <div v-if="pendingAttachments.length" class="mb-2 flex flex-wrap gap-1">
      <span
        v-for="(a, i) in pendingAttachments"
        :key="`${a.name}-${i}`"
        class="flex items-center gap-1 rounded bg-surface-hover px-2 py-0.5 text-xs text-muted-foreground"
      >
        {{ a.name }}
        <button class="text-muted-foreground hover:text-foreground" title="Quitar adjunto" @click="removeAttachment(i)">×</button>
      </span>
    </div>
    <div class="flex gap-2">
      <input ref="fileInput" type="file" multiple class="hidden" @change="onAttachFiles" />
      <button
        type="button"
        class="rounded border border-border px-2.5 py-1.5 text-xs text-muted-foreground transition-colors hover:bg-surface-hover hover:text-foreground"
        title="Adjuntar archivos, código, documentos, imágenes o logs"
        :disabled="chatSending"
        @click="openFilePicker"
      >
        Adjuntar
      </button>
      <input
        v-model="chatInput"
        type="text"
        placeholder="Escribí y adjuntá archivos, código, documentos, imágenes o logs…"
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
