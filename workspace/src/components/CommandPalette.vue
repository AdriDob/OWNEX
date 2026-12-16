<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'

import { api } from '@/lib/api'
import { useAuthStore } from '@/stores/auth'

const router = useRouter()
const auth = useAuthStore()

const open = ref(false)
const query = ref('')
const selected = ref(0)
const inputRef = ref<HTMLInputElement | null>(null)
const opportunities = ref<{ id?: string; title?: string; source?: string }[]>([])

interface Command {
  id: string
  label: string
  hint?: string
  run: () => void | Promise<void>
}

const go = (path: string) => () => {
  void router.push(path)
}

const NAV_COMMANDS: Command[] = [
  { id: 'nav-hoy', label: 'Ir a Hoy', hint: '/hoy', run: go('/hoy') },
  { id: 'nav-fuentes', label: 'Ir a Fuentes', hint: '/fuentes', run: go('/fuentes') },
  { id: 'nav-explorar', label: 'Ir a Explorar', hint: '/explorar', run: go('/explorar') },
  { id: 'nav-trabajo', label: 'Ir a Trabajo', hint: '/trabajo', run: go('/trabajo') },
  { id: 'nav-dinero', label: 'Ir a Dinero', hint: '/dinero', run: go('/dinero') },
  { id: 'nav-dinero-gestion', label: 'Ir a Gestión financiera', hint: '/dinero/gestion', run: go('/dinero/gestion') },
  { id: 'nav-inversiones', label: 'Ir a Inversiones', hint: '/inversiones', run: go('/inversiones') },
  { id: 'nav-sistema', label: 'Ir a Sistema', hint: '/sistema', run: go('/sistema') },
  { id: 'nav-agentes', label: 'Ir a Agentes / Devin', hint: '/sistema/agentes', run: go('/sistema/agentes') },
  { id: 'nav-remoto', label: 'Ir a Control remoto', hint: '/sistema/remoto', run: go('/sistema/remoto') },
  { id: 'nav-audit', label: 'Ir a Auditoría', hint: '/sistema/auditoria', run: go('/sistema/auditoria') },
  { id: 'nav-notif', label: 'Ir a Notificaciones', hint: '/sistema/notificaciones', run: go('/sistema/notificaciones') },
  { id: 'nav-config', label: 'Ir a Configuración', hint: '/sistema/configuracion', run: go('/sistema/configuracion') },
]

const ACTION_COMMANDS: Command[] = [
  {
    id: 'act-refresh-health',
    label: 'Refrescar health del workspace',
    hint: 'GET /api/workspace/health',
    run: async () => {
      await api.get('/api/workspace/health').catch(() => undefined)
    },
  },
  {
    id: 'act-mark-read',
    label: 'Marcar todas las notificaciones como leídas',
    hint: 'POST /api/workspace/notifications/read-all',
    run: async () => {
      await api.post('/api/workspace/notifications/read-all').catch(() => undefined)
    },
  },
  { id: 'act-logout', label: 'Cerrar sesión', hint: 'auth', run: () => auth.logout() },
]

const filtered = computed(() => {
  const q = query.value.trim().toLowerCase()
  const all = [...NAV_COMMANDS, ...ACTION_COMMANDS]
  if (!q) return all
  return all.filter((c) => c.label.toLowerCase().includes(q) || (c.hint ?? '').toLowerCase().includes(q))
})

const oppCommands = computed<Command[]>(() =>
  opportunities.value
    .filter((o) => !query.value.trim() || (o.title ?? '').toLowerCase().includes(query.value.trim().toLowerCase()))
    .slice(0, 8)
    .map((o, i) => ({
      id: `opp-${o.id ?? i}`,
      label: o.title ?? o.id ?? 'Oportunidad',
      hint: `oportunidad · ${o.source ?? ''}`,
      run: () => {
        go('/explorar')()
      },
    })),
)

const allCommands = computed(() => [...filtered.value, ...oppCommands.value])

function onKeydown(e: KeyboardEvent) {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
    e.preventDefault()
    open.value = !open.value
    if (open.value) {
      query.value = ''
      selected.value = 0
      void loadOpportunities()
      setTimeout(() => inputRef.value?.focus(), 0)
    }
    return
  }
  if (!open.value) return
  if (e.key === 'Escape') {
    open.value = false
  } else if (e.key === 'ArrowDown') {
    e.preventDefault()
    selected.value = Math.min(selected.value + 1, allCommands.value.length - 1)
  } else if (e.key === 'ArrowUp') {
    e.preventDefault()
    selected.value = Math.max(selected.value - 1, 0)
  } else if (e.key === 'Enter') {
    e.preventDefault()
    const cmd = allCommands.value[selected.value]
    if (cmd) {
      open.value = false
      void cmd.run()
    }
  }
}

async function loadOpportunities() {
  try {
    const res = await api.get<{ opportunities?: { id?: string; title?: string; source?: string }[] }>(
      '/api/workspace/earn/opportunities',
      { limit: 20 },
    )
    opportunities.value = res.opportunities ?? []
  } catch {
    opportunities.value = []
  }
}

onMounted(() => window.addEventListener('keydown', onKeydown))
onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown))
</script>

<template>
  <Teleport to="body">
    <div
      v-if="open"
      class="fixed inset-0 z-50 flex items-start justify-center bg-black/60 pt-24"
      @click.self="open = false"
    >
      <div class="w-full max-w-lg rounded-lg border border-border bg-surface shadow-2xl">
        <input
          ref="inputRef"
          v-model="query"
          type="text"
          placeholder="Buscar comandos, vistas u oportunidades…"
          class="w-full rounded-t-lg border-b border-border bg-transparent px-4 py-3 text-sm outline-none"
        />
        <ul class="max-h-80 overflow-y-auto p-2">
          <li v-if="!allCommands.length" class="px-3 py-2 text-sm text-muted-foreground">
            Sin resultados.
          </li>
          <li
            v-for="(cmd, i) in allCommands"
            :key="cmd.id"
            class="flex cursor-pointer items-center justify-between rounded px-3 py-2 text-sm"
            :class="i === selected ? 'bg-primary/20' : 'hover:bg-surface-hover'"
            @mouseenter="selected = i"
            @click="open = false; void cmd.run()"
          >
            <span>{{ cmd.label }}</span>
            <span v-if="cmd.hint" class="text-xs text-muted-foreground">{{ cmd.hint }}</span>
          </li>
        </ul>
        <div class="border-t border-border px-4 py-2 text-xs text-muted-foreground">
          ↑↓ navegar · Enter ejecutar · Esc cerrar
        </div>
      </div>
    </div>
  </Teleport>
</template>
