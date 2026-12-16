<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { RouterLink, RouterView, useRoute } from 'vue-router'

import ChatPanel from '@/components/ChatPanel.vue'
import CommandPalette from '@/components/CommandPalette.vue'
import { api } from '@/lib/api'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const route = useRoute()

interface WorkspaceHealth {
  api?: string
  eventbus?: { status?: string; handler_count?: number }
  scheduler?: { status?: string; running?: boolean }
  workbank_count?: number
}

const health = ref<WorkspaceHealth | null>(null)
const healthError = ref(false)
const unreadNotifications = ref(0)
const pendingRemoteCommands = ref(0)
const chatOpen = ref(localStorage.getItem('ownex-workspace-chat-open') === '1')
const navWidth = ref(Number(localStorage.getItem('ownex-workspace-nav-width')) || 160)
const chatWidth = ref(Number(localStorage.getItem('ownex-workspace-chat-width')) || 320)

function clamp(v: number, min: number, max: number) {
  return Math.min(max, Math.max(min, v))
}

function startDrag(edge: 'nav' | 'chat', e: MouseEvent) {
  e.preventDefault()
  const startX = e.clientX
  const startWidth = edge === 'nav' ? navWidth.value : chatWidth.value
  const onMove = (ev: MouseEvent) => {
    const delta = ev.clientX - startX
    const next =
      edge === 'nav'
        ? clamp(startWidth + delta, 120, 320)
        : clamp(startWidth - delta, 260, 560)
    if (edge === 'nav') navWidth.value = next
    else chatWidth.value = next
  }
  const onUp = () => {
    window.removeEventListener('mousemove', onMove)
    window.removeEventListener('mouseup', onUp)
    try {
      localStorage.setItem(
        edge === 'nav' ? 'ownex-workspace-nav-width' : 'ownex-workspace-chat-width',
        String(edge === 'nav' ? navWidth.value : chatWidth.value),
      )
    } catch {
      /* storage unavailable */
    }
  }
  window.addEventListener('mousemove', onMove)
  window.addEventListener('mouseup', onUp)
}
const theme = ref<'dark' | 'light'>(
  (localStorage.getItem('ownex-workspace-theme') as 'dark' | 'light' | null) ?? 'dark',
)

function applyTheme() {
  document.documentElement.dataset.theme = theme.value
}

function toggleTheme() {
  theme.value = theme.value === 'dark' ? 'light' : 'dark'
  try {
    localStorage.setItem('ownex-workspace-theme', theme.value)
  } catch {
    /* storage unavailable */
  }
  applyTheme()
}

applyTheme()

watch(chatOpen, (v) => {
  try {
    localStorage.setItem('ownex-workspace-chat-open', v ? '1' : '0')
  } catch {
    /* storage unavailable */
  }
})

const navItems = [
  { to: '/hoy', label: 'Hoy' },
  { to: '/fuentes', label: 'Fuentes' },
  { to: '/explorar', label: 'Explorar' },
  { to: '/trabajo', label: 'Trabajo' },
  { to: '/dinero', label: 'Dinero' },
  { to: '/inversiones', label: 'Inversiones' },
  { to: '/sistema', label: 'Sistema' },
]

const healthBadge = computed(() => {
  if (healthError.value || !health.value) return { text: 'OFFLINE', cls: 'bg-destructive/20 text-destructive' }
  if (health.value.api === 'ok') return { text: 'ONLINE', cls: 'bg-success/20 text-success' }
  return { text: 'DEGRADED', cls: 'bg-warning/20 text-warning' }
})

async function refreshNotifications() {
  try {
    const res = await api.get<{ notifications?: { read?: boolean }[] }>(
      '/api/workspace/notifications',
      { limit: 100 },
    )
    unreadNotifications.value = (res.notifications ?? []).filter((n) => !n.read).length
  } catch {
    /* inbox optional — don't badge on error */
  }
}

async function refreshRemote() {
  try {
    const res = await api.get<{ pending_commands?: number } | null>(
      '/api/workspace/remote/overview',
    )
    pendingRemoteCommands.value = res?.pending_commands ?? 0
  } catch {
    /* remote overview optional — don't badge on error */
  }
}

async function refreshHealth() {
  try {
    health.value = await api.get<WorkspaceHealth>('/api/workspace/health')
    healthError.value = false
  } catch {
    healthError.value = true
  }
}

onMounted(() => {
  void refreshHealth()
  void refreshNotifications()
  void refreshRemote()
  const timer = setInterval(() => {
    void refreshHealth()
    void refreshNotifications()
    void refreshRemote()
  }, 30000)
  return () => clearInterval(timer)
})
</script>

<template>
  <div class="flex h-full flex-col">
    <header class="flex items-center justify-between border-b border-border bg-surface px-4 py-2">
      <div class="flex items-center gap-3">
        <span class="text-sm font-bold tracking-widest text-primary">OWNEX</span>
        <span class="text-xs text-muted-foreground">Workspace</span>
      </div>
      <div class="flex items-center gap-3">
        <span class="hidden text-xs text-muted-foreground sm:inline">
          WorkBank: {{ health?.workbank_count ?? '—' }} · Scheduler: {{ health?.scheduler?.status ?? '—' }}
        </span>
        <span class="rounded px-2 py-0.5 text-xs font-semibold" :class="healthBadge.cls">
          {{ healthBadge.text }}
        </span>
        <button
          class="rounded px-2 py-0.5 text-xs text-muted-foreground hover:bg-surface-hover"
          :title="theme === 'dark' ? 'Cambiar a tema claro' : 'Cambiar a tema oscuro'"
          @click="toggleTheme"
        >
          {{ theme === 'dark' ? '☀' : '☾' }}
        </button>
        <button
          class="rounded px-2 py-0.5 text-xs transition-colors"
          :class="chatOpen ? 'bg-primary/20 text-foreground' : 'text-muted-foreground hover:bg-surface-hover'"
          @click="chatOpen = !chatOpen"
        >
          Chat
        </button>
        <button
          v-if="auth.isAuthenticated"
          class="text-xs text-muted-foreground hover:text-foreground"
          @click="auth.logout()"
        >
          Salir
        </button>
      </div>
    </header>

    <div class="flex flex-1 overflow-hidden">
      <nav
        class="flex shrink-0 flex-col gap-1 border-r border-border bg-surface p-2"
        :style="{ width: `${navWidth}px` }"
      >
        <RouterLink
          v-for="item in navItems"
          :key="item.to"
          :to="item.to"
          class="rounded px-3 py-2 text-sm transition-colors"
          :class="
            route.path === item.to || route.path.startsWith(item.to + '/')
              ? 'bg-primary/20 text-foreground'
              : 'text-muted-foreground hover:bg-surface-hover hover:text-foreground'
          "
        >
          {{ item.label }}
          <span
            v-if="item.to === '/sistema' && (pendingRemoteCommands > 0 || unreadNotifications > 0)"
            class="ml-auto flex items-center gap-1"
          >
            <span
              v-if="pendingRemoteCommands > 0"
              class="rounded-full bg-warning px-1.5 text-xs text-warning-foreground"
              title="Comandos remotos pendientes de aprobación"
            >
              {{ pendingRemoteCommands > 99 ? '99+' : pendingRemoteCommands }}
            </span>
            <span
              v-if="unreadNotifications > 0"
              class="rounded-full bg-primary px-1.5 text-xs text-primary-foreground"
              title="Notificaciones sin leer"
            >
              {{ unreadNotifications > 99 ? '99+' : unreadNotifications }}
            </span>
          </span>
        </RouterLink>
      </nav>
      <div
        class="w-1 shrink-0 cursor-col-resize bg-transparent transition-colors hover:bg-primary/40"
        title="Arrastrar para redimensionar"
        @mousedown="startDrag('nav', $event)"
      />

      <main class="flex-1 overflow-y-auto p-4">
        <RouterView />
      </main>

      <template v-if="chatOpen">
        <div
          class="w-1 shrink-0 cursor-col-resize bg-transparent transition-colors hover:bg-primary/40"
          title="Arrastrar para redimensionar"
          @mousedown="startDrag('chat', $event)"
        />
        <aside
          class="flex shrink-0 flex-col border-l border-border bg-surface p-3"
          :style="{ width: `${chatWidth}px` }"
        >
          <ChatPanel />
        </aside>
      </template>
    </div>

    <CommandPalette />
    <div class="border-t border-border px-4 py-1 text-center text-xs text-muted-foreground">
      Ctrl+K — paleta de comandos
    </div>
  </div>
</template>
