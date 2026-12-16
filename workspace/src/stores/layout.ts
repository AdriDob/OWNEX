import { defineStore } from 'pinia'
import { ref, watch } from 'vue'

export type LayoutMode = 'workspace' | 'chat' | 'focus'

const STORAGE_KEY = 'ownex-workspace-layout'

interface Persisted {
  sidebarWidth: number
  chatWidth: number
  sidebarCollapsed: boolean
  chatCollapsed: boolean
  mode: LayoutMode
}

function load(): Partial<Persisted> {
  try {
    return JSON.parse(localStorage.getItem(STORAGE_KEY) ?? '{}')
  } catch {
    return {}
  }
}

const saved = load()

export const useLayoutStore = defineStore('layout', () => {
  const sidebarWidth = ref(saved.sidebarWidth ?? 260)
  const chatWidth = ref(saved.chatWidth ?? 380)
  const sidebarCollapsed = ref(saved.sidebarCollapsed ?? false)
  const chatCollapsed = ref(saved.chatCollapsed ?? false)
  const mode = ref<LayoutMode>(saved.mode ?? 'workspace')

  watch([sidebarWidth, chatWidth, sidebarCollapsed, chatCollapsed, mode], () => {
    localStorage.setItem(
      STORAGE_KEY,
      JSON.stringify({
        sidebarWidth: sidebarWidth.value,
        chatWidth: chatWidth.value,
        sidebarCollapsed: sidebarCollapsed.value,
        chatCollapsed: chatCollapsed.value,
        mode: mode.value,
      }),
    )
  })

  function setMode(m: LayoutMode) {
    mode.value = m
    if (m === 'chat') {
      sidebarCollapsed.value = true
      chatCollapsed.value = false
    } else if (m === 'focus') {
      sidebarCollapsed.value = true
      chatCollapsed.value = true
    } else {
      sidebarCollapsed.value = false
      chatCollapsed.value = false
    }
  }

  return { sidebarWidth, chatWidth, sidebarCollapsed, chatCollapsed, mode, setMode }
})
