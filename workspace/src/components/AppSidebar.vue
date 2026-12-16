<script setup lang="ts">
import { ref } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { useAuthStore, useHealthStore } from '@/stores/auth'
import { useNotificationsStore } from '@/stores/notifications'
import { useLayoutStore } from '@/stores/layout'
import { t } from '@/i18n/es'

const auth = useAuthStore()
const health = useHealthStore()
const notifications = useNotificationsStore()
const layout = useLayoutStore()
const route = useRoute()
const router = useRouter()

const bellOpen = ref(false)

interface NavItem {
  label: string
  to: string
}
interface NavSection {
  title: string
  items: NavItem[]
}

const sections: NavSection[] = [
  { title: 'HOY', items: [{ label: t('today'), to: '/hoy' }] },
  {
    title: 'EARN',
    items: [
      { label: t('sources'), to: '/earn/fuentes' },
      { label: t('opportunities'), to: '/earn/oportunidades' },
      { label: t('workbank'), to: '/earn/workbank' },
      { label: t('deliveries'), to: '/earn/entregas' },
      { label: t('income'), to: '/earn/ingresos' },
    ],
  },
  {
    title: 'INVEST',
    items: [
      { label: t('overview'), to: '/invest/overview' },
      { label: t('connections'), to: '/invest/conexiones' },
      { label: t('portfolio'), to: '/invest/portfolio' },
      { label: t('trades'), to: '/invest/trades' },
      { label: t('risk'), to: '/invest/riesgo' },
    ],
  },
  {
    title: 'MANAGE',
    items: [
      { label: t('ledger'), to: '/manage/ledger' },
      { label: t('budget'), to: '/manage/presupuesto' },
      { label: t('automations'), to: '/manage/automatizaciones' },
    ],
  },
  {
    title: 'AGENTES',
    items: [
      { label: t('devin'), to: '/agentes/devin' },
      { label: t('sessions'), to: '/agentes/sesiones' },
      { label: t('queue'), to: '/agentes/cola' },
      { label: t('terminal'), to: '/agentes/terminal' },
    ],
  },
  {
    title: 'SISTEMA',
    items: [
      { label: t('services'), to: '/sistema/servicios' },
      { label: t('connectors'), to: '/sistema/conectores' },
      { label: t('logs'), to: '/sistema/logs' },
      { label: t('config'), to: '/sistema/config' },
    ],
  },
]

const dotClass = {
  ok: 'bg-ok',
  degraded: 'bg-warn',
  down: 'bg-bad',
  unknown: 'bg-text-faint',
} as const

async function logout() {
  await auth.logout()
  router.push({ name: 'login' })
}
</script>

<template>
  <div class="flex flex-col h-full">
    <!-- logo + workspace selector -->
    <div class="px-3 pt-3 pb-2 border-b border-border">
      <div class="flex items-center gap-2 px-1">
        <div class="w-6 h-6 rounded-md bg-accent/20 border border-accent/40 flex items-center justify-center text-accent-2 font-bold text-[11px]">
          O
        </div>
        <span class="font-semibold tracking-tight text-text">OWNEX</span>
        <span class="ml-auto text-[10px] text-text-faint font-mono">{{ health.version }}</span>
      </div>
      <button
        class="mt-2 w-full flex items-center gap-2 px-2 py-1.5 rounded-md border border-border bg-panel-2 text-text-dim text-xs hover:border-border-strong"
      >
        <svg width="12" height="12" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5">
          <rect x="1" y="4" width="14" height="9" rx="2" /><path d="M6 4V3a2 2 0 0 1 4 0v1" />
        </svg>
        {{ t('workspace') }}: default
        <svg class="ml-auto" width="10" height="10" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2">
          <path d="M4 6l4 4 4-4" />
        </svg>
      </button>
    </div>

    <!-- connection status + bell -->
    <div class="px-3 py-2 flex items-center gap-2 border-b border-border">
      <span class="relative flex h-2 w-2">
        <span
          v-if="health.status === 'ok'"
          class="animate-ping absolute inline-flex h-full w-full rounded-full bg-ok opacity-50"
        />
        <span :class="dotClass[health.status]" class="relative inline-flex rounded-full h-2 w-2" />
      </span>
      <span class="text-[11px] text-text-dim">
        {{ health.status === 'ok' ? t('connect') : health.status === 'down' ? t('offline') : health.status === 'degraded' ? t('statusWarn') : '…' }}
      </span>

      <!-- notification bell -->
      <div class="ml-auto relative">
        <button
          class="relative p-1.5 rounded-md text-text-dim hover:text-text hover:bg-panel-2"
          @click="bellOpen = !bellOpen"
        >
          <svg width="15" height="15" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5">
            <path d="M8 2a4 4 0 0 0-4 4v3l-1.5 2h11L12 9V6a4 4 0 0 0-4-4z" /><path d="M6.5 13a1.5 1.5 0 0 0 3 0" />
          </svg>
          <span
            v-if="notifications.unread > 0"
            class="absolute -top-0.5 -right-0.5 min-w-[14px] h-[14px] px-0.5 rounded-full bg-bad text-white text-[9px] font-bold flex items-center justify-center"
          >
            {{ notifications.unread > 9 ? '9+' : notifications.unread }}
          </span>
        </button>

        <div
          v-if="bellOpen"
          class="absolute right-0 top-8 w-72 max-h-96 overflow-y-auto rounded-lg border border-border bg-panel-2 shadow-xl z-50"
        >
          <div class="px-3 py-2 border-b border-border text-xs font-semibold text-text-dim flex items-center">
            {{ t('notifications') }}
            <span class="ml-auto text-text-faint font-normal">{{ notifications.unread }} {{ t('unreadSuffix') }}</span>
          </div>
          <div v-if="notifications.sorted.length === 0" class="px-3 py-6 text-center text-text-faint text-xs">
            {{ t('empty') }}
          </div>
          <button
            v-for="n in notifications.sorted"
            :key="n.id"
            class="w-full text-left px-3 py-2 border-b border-border/50 hover:bg-panel last:border-0"
            :class="{ 'opacity-60': n.read }"
            @click="notifications.markRead(n.id)"
          >
            <div class="flex items-center gap-2">
              <span
                class="w-1.5 h-1.5 rounded-full shrink-0"
                :class="n.severity === 'error' || n.severity === 'critical' ? 'bg-bad' : n.severity === 'warning' ? 'bg-warn' : 'bg-accent-2'"
              />
              <span class="text-xs text-text truncate">{{ n.title }}</span>
              <span v-if="n.pinned" class="ml-auto text-[9px] text-accent-2 font-semibold">PIN</span>
            </div>
            <div v-if="n.body" class="mt-0.5 text-[11px] text-text-faint line-clamp-2 pl-3.5">{{ n.body }}</div>
          </button>
        </div>
      </div>
    </div>

    <!-- nav -->
    <nav class="flex-1 overflow-y-auto py-2">
      <div v-for="section in sections" :key="section.title" class="mb-1">
        <div class="px-4 pt-2 pb-1 text-[10px] font-semibold tracking-widest text-text-faint">
          {{ section.title }}
        </div>
        <RouterLink
          v-for="item in section.items"
          :key="item.to"
          :to="item.to"
          class="flex items-center px-4 py-1.5 text-[13px] transition-colors"
          :class="
            route.path === item.to || route.path.startsWith(item.to + '/')
              ? 'text-accent-2 bg-accent/10 border-l-2 border-accent'
              : 'text-text-dim hover:text-text hover:bg-panel-2 border-l-2 border-transparent'
          "
        >
          {{ item.label }}
        </RouterLink>
      </div>
    </nav>

    <!-- user -->
    <div class="border-t border-border p-2 flex items-center gap-2">
      <div class="w-7 h-7 rounded-full bg-accent/20 border border-accent/40 flex items-center justify-center text-accent-2 text-xs font-bold">
        {{ (auth.user?.username ?? auth.user?.email ?? '?').slice(0, 1).toUpperCase() }}
      </div>
      <div class="min-w-0 flex-1">
        <div class="text-xs text-text truncate">{{ auth.user?.username ?? auth.user?.email ?? '—' }}</div>
        <div class="text-[10px] text-text-faint">{{ t('workspace') }}</div>
      </div>
      <button
        class="p-1.5 rounded-md text-text-faint hover:text-bad hover:bg-panel-2"
        :title="t('logout')"
        @click="logout"
      >
        <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5">
          <path d="M6 14H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h2" /><path d="M11 11l3-3-3-3" /><path d="M14 8H6" />
        </svg>
      </button>
      <button
        class="p-1.5 rounded-md text-text-faint hover:text-text hover:bg-panel-2"
        :title="layout.sidebarCollapsed ? 'Mostrar' : 'Ocultar'"
        @click="layout.sidebarCollapsed = true"
      >
        <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5">
          <path d="M10 3L5 8l5 5" />
        </svg>
      </button>
    </div>
  </div>
</template>
