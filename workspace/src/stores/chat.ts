// Persistent chat threads shared by every ChatPanel instance (App shell +
// Agents view). One source of truth: module-level reactive state persisted to
// localStorage. Migrates the legacy single-history key into one thread.

import { computed, ref, watch } from 'vue'

export interface ChatAttachment {
  name: string
  mime_type?: string
  content: string
  encoding: 'text' | 'base64'
  size?: number
}

export interface ChatAttachmentMeta {
  name: string
  mime_type?: string
  size?: number
}

export interface ChatMsg {
  role: 'user' | 'assistant'
  content: string
  provider?: string
  error?: boolean
  attachments?: ChatAttachmentMeta[]
}

export interface ChatThread {
  id: string
  title: string
  created_at: string
  updated_at: string
  messages: ChatMsg[]
}

const STORAGE_KEY = 'ownex-workspace-conversations-v1'
const LEGACY_KEY = 'ownex-workspace-chat-history'
const MAX_THREADS = 30
const MAX_MESSAGES = 200

function newId(): string {
  return `t-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`
}

function titleFromMessage(message: string): string {
  const clean = message.replace(/\s+/g, ' ').trim()
  return clean.length > 40 ? `${clean.slice(0, 40)}…` : clean || 'Nueva conversación'
}

function makeThread(messages: ChatMsg[] = [], title = 'Nueva conversación'): ChatThread {
  const now = new Date().toISOString()
  return { id: newId(), title, created_at: now, updated_at: now, messages }
}

function loadThreads(): { threads: ChatThread[]; activeId: string } {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (raw) {
      const parsed = JSON.parse(raw) as { active_id?: string; threads?: ChatThread[] }
      const threads = Array.isArray(parsed.threads)
        ? parsed.threads.filter((t) => t && typeof t.id === 'string' && Array.isArray(t.messages))
        : []
      if (threads.length) {
        const activeId =
          threads.find((t) => t.id === parsed.active_id)?.id ?? threads[threads.length - 1].id
        return { threads, activeId }
      }
    }
  } catch {
    /* corrupt or unavailable storage falls through */
  }
  try {
    const legacy = localStorage.getItem(LEGACY_KEY)
    if (legacy) {
      const msgs = JSON.parse(legacy) as ChatMsg[]
      if (Array.isArray(msgs) && msgs.length) {
        const thread = makeThread(msgs.slice(-MAX_MESSAGES), 'Conversación anterior')
        return { threads: [thread], activeId: thread.id }
      }
    }
  } catch {
    /* legacy key is optional */
  }
  const initial = makeThread()
  return { threads: [initial], activeId: initial.id }
}

const initial = loadThreads()
const threads = ref<ChatThread[]>(initial.threads)
const activeId = ref<string>(initial.activeId)

function persist() {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify({ active_id: activeId.value, threads: threads.value }))
  } catch {
    /* storage unavailable */
  }
}

// Persist the initial thread so a reload keeps the conversation list even
// before the first message is sent.
persist()

const activeThread = computed<ChatThread>(
  () => threads.value.find((t) => t.id === activeId.value) ?? threads.value[threads.value.length - 1],
)

watch([threads, activeId], persist, { deep: true })

function newThread(): string {
  const thread = makeThread()
  threads.value.push(thread)
  if (threads.value.length > MAX_THREADS) threads.value.splice(0, threads.value.length - MAX_THREADS)
  activeId.value = thread.id
  return thread.id
}

function selectThread(id: string): void {
  if (threads.value.some((t) => t.id === id)) activeId.value = id
}

function deleteThread(id: string): void {
  const idx = threads.value.findIndex((t) => t.id === id)
  if (idx < 0) return
  threads.value.splice(idx, 1)
  if (!threads.value.length) {
    newThread()
  } else if (activeId.value === id) {
    activeId.value = threads.value[Math.max(0, idx - 1)].id
  }
}

function appendMessage(message: ChatMsg): number {
  const thread = activeThread.value
  thread.messages.push(message)
  if (thread.messages.length > MAX_MESSAGES) {
    thread.messages.splice(0, thread.messages.length - MAX_MESSAGES)
  }
  thread.updated_at = new Date().toISOString()
  if (message.role === 'user' && (thread.title === 'Nueva conversación' || !thread.title)) {
    thread.title = titleFromMessage(message.content)
  }
  return thread.messages.length - 1
}

function clearThread(id = activeId.value): void {
  const thread = threads.value.find((t) => t.id === id)
  if (!thread) return
  thread.messages = []
  thread.title = 'Nueva conversación'
  thread.updated_at = new Date().toISOString()
}

export function useChatStore() {
  return { threads, activeId, activeThread, newThread, selectThread, deleteThread, appendMessage, clearThread }
}
