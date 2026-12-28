<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { RouterLink, RouterView, useRoute } from 'vue-router'

import ChatPanel from '@/components/ChatPanel.vue'
import CommandPalette from '@/components/CommandPalette.vue'
import { api } from '@/lib/api'
import { useAuthStore } from '@/stores/auth'
import { useEventsStore } from '@/stores/events'

const auth = useAuthStore()
const eventsStore = useEventsStore()
const route = useRoute()

interface WorkspaceHealth {
  api?: string
  eventbus?: { status?: string; handler_count?: number }
  scheduler?: { status?: string; running?: boolean }
  workbank_count?: number
}

const health = ref<WorkspaceHealth | null>(null)
const healthError = ref(false)
const healthStatus = computed(() => auth.healthStatus)
const lastHealth = computed(() => auth.lastHealth)
const unreadNotifications = ref(0)
const pendingRemoteCommands = ref(0)
const chatOpen = ref(localStorage.getItem('ownex-workspace-chat-open') === '1')
const navWidth = ref(Number(localStorage.getItem('ownex-workspace-nav-width')) || 160)
const chatWidth = ref(Number(localStorage.getItem('ownex-workspace-chat-width')) || 320)

const isMobile = ref(
  typeof window !== 'undefined' && window.matchMedia('(max-width: 767px)').matches,
)
const navOpen = ref(false)

function onGlobalKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape' && isMobile.value) {
    navOpen.value = false
    chatOpen.value = false
  }
}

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

interface NavItem {
  to: string
  label: string
  badge?: 'notifications' | 'remote'
}

interface NavGroup {
  label: string
  items: NavItem[]
}

const navGroups: NavGroup[] = [
  { label: 'Hoy', items: [{ to: '/hoy', label: 'Hoy' }] },
  {
    label: 'Earn',
    items: [
      { to: '/fuentes', label: 'Fuentes' },
      { to: '/oportunidades', label: 'Oportunidades' },
      { to: '/trabajo', label: 'WorkBank' },
      { to: '/entregas', label: 'Entregas' },
      { to: '/ingresos', label: 'Ingresos' },
    ],
  },
  {
    label: 'Invest',
    items: [
      { to: '/inversiones', label: 'Overview' },
      { to: '/inversiones/portfolio', label: 'Portfolio' },
      { to: '/inversiones/conexiones', label: 'Conexiones' },
      { to: '/inversiones/trades', label: 'Trades' },
      { to: '/inversiones/riesgo', label: 'Riesgo' },
      { to: '/inversiones/lab', label: 'Income Lab' },
    ],
  },
  {
    label: 'Manage',
    items: [
      { to: '/manage/resumen', label: 'Resumen' },
      { to: '/manage/capital', label: 'Capital' },
      { to: '/manage/ledger', label: 'Ledger' },
      { to: '/manage/presupuesto', label: 'Presupuesto' },
      { to: '/manage/financiero', label: 'Financiero' },
      { to: '/manage/automatizaciones', label: 'Automatizaciones' },
    ],
  },
  {
    label: 'Agentes',
    items: [
      { to: '/agentes/sesiones', label: 'Sesiones' },
      { to: '/agentes/cola', label: 'Cola' },
      { to: '/agentes/terminal', label: 'Terminal' },
      { to: '/agentes/devin', label: 'Devin' },
    ],
  },
  {
    label: 'Sistema',
    items: [
      { to: '/sistema', label: 'Panel' },
      { to: '/sistema/servicios', label: 'Servicios' },
      { to: '/sistema/logs', label: 'Auditoría' },
      { to: '/sistema/notificaciones', label: 'Notificaciones', badge: 'notifications' },
      { to: '/sistema/remoto', label: 'Remoto', badge: 'remote' },
    ],
  },
]

const collapsedGroups = ref<Set<string>>(
  new Set(JSON.parse(localStorage.getItem('ownex-workspace-nav-collapsed') ?? '[]') as string[]),
)

function toggleGroup(label: string) {
  if (collapsedGroups.value.has(label)) collapsedGroups.value.delete(label)
  else collapsedGroups.value.add(label)
  try {
    localStorage.setItem(
      'ownex-workspace-nav-collapsed',
      JSON.stringify([...collapsedGroups.value]),
    )
  } catch {
    /* storage unavailable */
  }
}

function isActive(to: string): boolean {
  return route.path === to || route.path.startsWith(to + '/')
}

const healthBadge = computed(() => {
  if (health.value?.api === 'ok') return { text: 'ONLINE', cls: 'bg-success/20 text-success' }
  if (healthStatus.value === 'disconnected' || healthError.value) {
    return { text: 'OFFLINE', cls: 'bg-destructive/20 text-destructive' }
  }
  if (healthStatus.value === 'degraded') return { text: 'DEGRADED', cls: 'bg-warning/20 text-warning' }
  return { text: 'CONNECTING', cls: 'bg-warning/20 text-warning' }
})

async function refreshHealth() {
  try {
    const res = await api.get<WorkspaceHealth>('/api/workspace/health')
    health.value = res
    healthError.value = false
  } catch {
    healthError.value = true
  }
}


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

onMounted(async () => {
  // Wait for the device session before the first API calls (avoids initial 401s).
  if (!auth.token) await auth.autoLogin()
  eventsStore.connect()
  void refreshHealth()
  void refreshNotifications()
  void refreshRemote()
  // Start progressive-retry health monitor (auth store).
  auth.startHealthMonitor()
  const timer = setInterval(() => {
    void refreshHealth()
    void refreshNotifications()
    void refreshRemote()
  }, 30000)
  const mq = window.matchMedia('(max-width: 767px)')
  const onMq = (e: MediaQueryListEvent) => {
    isMobile.value = e.matches
    if (!e.matches) navOpen.value = false
  }
  mq.addEventListener('change', onMq)
  window.addEventListener('keydown', onGlobalKeydown)
  return () => {
    clearInterval(timer)
    auth.stopHealthMonitor()
    eventsStore.disconnect()
    mq.removeEventListener('change', onMq)
    window.removeEventListener('keydown', onGlobalKeydown)
  }
})
</script>

<template>
  <div class="flex h-full flex-col">
    <header class="flex items-center justify-between border-b border-border bg-surface px-4 py-2">
      <div class="flex items-center gap-3">
        <button
          v-if="isMobile"
          class="rounded px-2 py-1 text-sm text-muted-foreground hover:bg-surface-hover hover:text-foreground"
          aria-label="Abrir navegación"
          :aria-expanded="navOpen"
          @click="navOpen = !navOpen"
        >
          ☰
        </button>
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
        <!-- SSE live indicator -->
        <span
          class="inline-flex items-center gap-1 rounded px-2 py-0.5 text-xs"
          :class="eventsStore.isLive ? 'bg-success/15 text-success' : 'bg-surface-hover text-muted-foreground'"
          :title="eventsStore.isLive ? 'Eventos en tiempo real conectados' : 'Reconectando eventos…'"
        >
          <span class="inline-block h-1.5 w-1.5 rounded-full" :class="eventsStore.isLive ? 'bg-success' : 'bg-muted-foreground'" />
          {{ eventsStore.isLive ? 'En vivo' : 'Off' }}
        </span>
        <!-- Connection state chip -->
        <span
          v-if="lastHealth"
          class="rounded bg-surface-hover px-2 py-0.5 text-xs text-muted-foreground"
          :title="`Última comprobación: ${lastHealth.timestamp ?? '—'}`"
        >
          {{ healthStatus }}
        </span>
        <button
          class="rounded px-2 py-0.5 text-xs text-muted-foreground hover:bg-surface-hover"
          :title="theme === 'dark' ? 'Cambiar a tema claro' : 'Cambiar a tema oscuro'"
          :aria-label="theme === 'dark' ? 'Cambiar a tema claro' : 'Cambiar a tema oscuro'"
          @click="toggleTheme"
        >
          {{ theme === 'dark' ? '☀' : '☾' }}
        </button>
        <button
          class="rounded px-2 py-0.5 text-xs transition-colors"
          :class="chatOpen ? 'bg-primary/20 text-foreground' : 'text-muted-foreground hover:bg-surface-hover'"
          aria-label="Abrir chat de OWNEX AI"
          :aria-pressed="chatOpen"
          @click="chatOpen = !chatOpen"
        >
          Chat
        </button>
        <button
          v-if="auth.isAuthenticated"
          class="text-xs text-muted-foreground hover:text-foreground"
          aria-label="Cerrar sesión"
          @click="auth.logout()"
        >
          Salir
        </button>
      </div>
    </header>

    <div class="flex flex-1 overflow-hidden">
      <div
        v-if="isMobile && navOpen"
        class="fixed inset-0 z-30 bg-black/60"
        aria-hidden="true"
        @click="navOpen = false"
      />
      <nav
        class="flex shrink-0 flex-col gap-1 border-r border-border bg-surface p-2"
        :class="
          isMobile
            ? navOpen
              ? 'fixed inset-y-0 left-0 z-40 w-64 shadow-2xl'
              : 'hidden'
            : ''
        "
        :style="isMobile ? undefined : { width: `${navWidth}px` }"
      >
        <template v-for="group in navGroups" :key="group.label">
          <button
            v-if="group.items.length > 1"
            class="flex items-center justify-between rounded px-3 py-1.5 text-xs font-semibold uppercase tracking-wider text-muted-foreground transition-colors hover:text-foreground"
            @click="toggleGroup(group.label)"
          >
            {{ group.label }}
            <span class="text-[10px]">{{ collapsedGroups.has(group.label) ? '▸' : '▾' }}</span>
          </button>
          <template v-else>
            <RouterLink
              :to="group.items[0].to"
              class="rounded px-3 py-2 text-sm transition-colors"
              :class="
                isActive(group.items[0].to)
                  ? 'bg-primary/20 text-foreground'
                  : 'text-muted-foreground hover:bg-surface-hover hover:text-foreground'
              "
              @click="navOpen = false"
            >
              {{ group.items[0].label }}
            </RouterLink>
          </template>
          <template v-if="group.items.length > 1 && !collapsedGroups.has(group.label)">
            <RouterLink
              v-for="item in group.items"
              :key="item.to"
              :to="item.to"
              class="rounded py-1.5 pl-6 pr-3 text-sm transition-colors"
              :class="
                isActive(item.to)
                  ? 'bg-primary/20 text-foreground'
                  : 'text-muted-foreground hover:bg-surface-hover hover:text-foreground'
              "
              @click="navOpen = false"
            >
              {{ item.label }}
              <span
                v-if="item.badge === 'remote' && pendingRemoteCommands > 0"
                class="ml-auto rounded-full bg-warning px-1.5 text-xs text-warning-foreground"
                title="Comandos remotos pendientes de aprobación"
              >
                {{ pendingRemoteCommands > 99 ? '99+' : pendingRemoteCommands }}
              </span>
              <span
                v-if="item.badge === 'notifications' && unreadNotifications > 0"
                class="ml-auto rounded-full bg-primary px-1.5 text-xs text-primary-foreground"
                title="Notificaciones sin leer"
              >
                {{ unreadNotifications > 99 ? '99+' : unreadNotifications }}
              </span>
            </RouterLink>
          </template>
        </template>
      </nav>
      <div
        v-if="!isMobile"
        class="w-1 shrink-0 cursor-col-resize bg-transparent transition-colors hover:bg-primary/40"
        title="Arrastrar para redimensionar"
        @mousedown="startDrag('nav', $event)"
      />

      <main class="flex-1 overflow-y-auto p-3 sm:p-4">
        <RouterView />
      </main>

      <template v-if="chatOpen">
        <div
          v-if="isMobile"
          class="fixed inset-0 z-30 bg-black/60"
          aria-hidden="true"
          @click="chatOpen = false"
        />
        <div
          v-if="!isMobile"
          class="w-1 shrink-0 cursor-col-resize bg-transparent transition-colors hover:bg-primary/40"
          title="Arrastrar para redimensionar"
          @mousedown="startDrag('chat', $event)"
        />
        <aside
          class="flex shrink-0 flex-col border-l border-border bg-surface p-3"
          :class="isMobile ? 'fixed inset-y-0 right-0 z-40 w-[85vw] max-w-sm shadow-2xl' : ''"
          :style="isMobile ? undefined : { width: `${chatWidth}px` }"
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
