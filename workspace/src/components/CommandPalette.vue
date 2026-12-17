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
  { id: 'nav-oport', label: 'Ir a Oportunidades', hint: '/oportunidades', run: go('/oportunidades') },
  { id: 'nav-trabajo', label: 'Ir a WorkBank', hint: '/trabajo', run: go('/trabajo') },
  { id: 'nav-entregas', label: 'Ir a Entregas', hint: '/entregas', run: go('/entregas') },
  { id: 'nav-ingresos', label: 'Ir a Ingresos', hint: '/ingresos', run: go('/ingresos') },
  { id: 'nav-inv', label: 'Ir a Inversiones', hint: '/inversiones', run: go('/inversiones') },
  { id: 'nav-inv-port', label: 'Ir a Portfolio', hint: '/inversiones/portfolio', run: go('/inversiones/portfolio') },
  { id: 'nav-inv-conn', label: 'Ir a Conexiones', hint: '/inversiones/conexiones', run: go('/inversiones/conexiones') },
  { id: 'nav-inv-trades', label: 'Ir a Trades', hint: '/inversiones/trades', run: go('/inversiones/trades') },
  { id: 'nav-inv-riesgo', label: 'Ir a Riesgo', hint: '/inversiones/riesgo', run: go('/inversiones/riesgo') },
  { id: 'nav-inv-lab', label: 'Ir a Income Lab', hint: '/inversiones/lab', run: go('/inversiones/lab') },
  { id: 'nav-ledger', label: 'Ir a Ledger', hint: '/manage/ledger', run: go('/manage/ledger') },
  { id: 'nav-presup', label: 'Ir a Presupuesto', hint: '/manage/presupuesto', run: go('/manage/presupuesto') },
  { id: 'nav-aut', label: 'Ir a Automatizaciones', hint: '/manage/automatizaciones', run: go('/manage/automatizaciones') },
  { id: 'nav-agentes', label: 'Ir a Sesiones de agentes', hint: '/agentes/sesiones', run: go('/agentes/sesiones') },
  { id: 'nav-cola', label: 'Ir a Cola de ejecución', hint: '/agentes/cola', run: go('/agentes/cola') },
  { id: 'nav-terminal', label: 'Ir a Terminal', hint: '/agentes/terminal', run: go('/agentes/terminal') },
  { id: 'nav-devin', label: 'Ir a Devin', hint: '/agentes/devin', run: go('/agentes/devin') },
  { id: 'nav-sistema', label: 'Ir a Sistema', hint: '/sistema', run: go('/sistema') },
  { id: 'nav-servicios', label: 'Ir a Servicios', hint: '/sistema/servicios', run: go('/sistema/servicios') },
  { id: 'nav-logs', label: 'Ir a Logs', hint: '/sistema/logs', run: go('/sistema/logs') },
  { id: 'nav-notif', label: 'Ir a Notificaciones', hint: '/sistema/notificaciones', run: go('/sistema/notificaciones') },
  { id: 'nav-remoto', label: 'Ir a Control remoto', hint: '/sistema/remoto', run: go('/sistema/remoto') },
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
        go('/oportunidades')()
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
