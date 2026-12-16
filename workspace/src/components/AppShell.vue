<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute } from 'vue-router'
import { useLayoutStore } from '@/stores/layout'
import AppSidebar from './AppSidebar.vue'
import ChatPanel from './ChatPanel.vue'

const layout = useLayoutStore()
const route = useRoute()

const pageTitle = computed(() => {
  const name = route.name?.toString() ?? ''
  return name ? name.charAt(0).toUpperCase() + name.slice(1) : 'OWNEX'
})

// --- resize handles ---
const resizing = ref<'sidebar' | 'chat' | null>(null)

function startResize(side: 'sidebar' | 'chat', e: PointerEvent) {
  resizing.value = side
  ;(e.target as HTMLElement).setPointerCapture(e.pointerId)
}

function onResize(e: PointerEvent) {
  if (!resizing.value) return
  if (resizing.value === 'sidebar') {
    layout.sidebarWidth = Math.min(480, Math.max(180, e.clientX))
  } else {
    layout.chatWidth = Math.min(640, Math.max(280, window.innerWidth - e.clientX))
  }
}

function stopResize() {
  resizing.value = null
}
</script>

<template>
  <div class="flex h-full overflow-hidden bg-bg text-text">
    <!-- sidebar -->
    <aside
      v-show="!layout.sidebarCollapsed"
      class="shrink-0 border-r border-border bg-panel flex flex-col"
      :style="{ width: `${layout.sidebarWidth}px` }"
    >
      <AppSidebar />
    </aside>

    <!-- sidebar resize handle -->
    <div
      v-show="!layout.sidebarCollapsed"
      class="w-1 cursor-col-resize hover:bg-accent/40 transition-colors shrink-0"
      @pointerdown="startResize('sidebar', $event)"
      @pointermove="onResize"
      @pointerup="stopResize"
      @pointercancel="stopResize"
    />

    <!-- center -->
    <main class="flex-1 min-w-0 flex flex-col bg-bg">
      <header class="h-11 shrink-0 border-b border-border flex items-center gap-3 px-4">
        <button
          class="text-text-faint hover:text-text"
          :title="layout.sidebarCollapsed ? 'Mostrar sidebar' : 'Ocultar sidebar'"
          @click="layout.sidebarCollapsed = !layout.sidebarCollapsed"
        >
          <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5">
            <rect x="1" y="2" width="14" height="12" rx="2" /><line x1="6" y1="2" x2="6" y2="14" />
          </svg>
        </button>
        <h1 class="text-sm font-semibold text-text-dim">{{ pageTitle }}</h1>
        <div class="ml-auto flex items-center gap-1">
          <button
            v-for="m in (['workspace', 'chat', 'focus'] as const)"
            :key="m"
            class="px-2 py-1 rounded text-[11px] capitalize transition-colors"
            :class="layout.mode === m ? 'bg-accent/20 text-accent-2' : 'text-text-faint hover:text-text-dim'"
            @click="layout.setMode(m)"
          >
            {{ m === 'workspace' ? 'Workspace' : m === 'chat' ? 'Chat' : 'Foco' }}
          </button>
        </div>
      </header>
      <div class="flex-1 min-h-0 overflow-y-auto p-4">
        <RouterView />
      </div>
    </main>

    <!-- chat resize handle -->
    <div
      v-show="!layout.chatCollapsed"
      class="w-1 cursor-col-resize hover:bg-accent/40 transition-colors shrink-0"
      @pointerdown="startResize('chat', $event)"
      @pointermove="onResize"
      @pointerup="stopResize"
      @pointercancel="stopResize"
    />

    <!-- chat panel -->
    <aside
      v-show="!layout.chatCollapsed"
      class="shrink-0 border-l border-border bg-panel flex flex-col"
      :style="{ width: `${layout.chatWidth}px` }"
    >
      <ChatPanel />
    </aside>
  </div>
</template>
