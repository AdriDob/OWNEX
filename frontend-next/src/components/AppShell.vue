<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink, RouterView, useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { useEndpoint } from '@/lib/useEndpoint'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()

// Liveness probe — /api/health is public per auth middleware.
const health = useEndpoint<Record<string, unknown>>('/api/health', { immediate: true })
const backendUp = computed(() => health.status.value === 'ready')

const nav = [
  { name: 'command-center', label: 'Command Center', path: '/' },
  { name: 'income', label: 'Income Engine', path: '/income' },
  { name: 'execution', label: 'Execution Prep', path: '/execution' },
  { name: 'approvals', label: 'Aprobaciones', path: '/approvals' },
  { name: 'integrations', label: 'Integraciones', path: '/integrations' },
]

async function doLogout() {
  await auth.logout()
  router.push({ name: 'login' })
}
</script>

<template>
  <div class="flex min-h-screen">
    <aside class="flex w-52 shrink-0 flex-col border-r border-border bg-surface/50">
      <div class="border-b border-border px-4 py-4">
        <p class="text-sm font-bold tracking-widest text-foreground">OWNEX</p>
        <p class="text-[10px] uppercase tracking-wider text-muted-foreground">frontend-next · v6.1</p>
      </div>
      <nav class="flex-1 space-y-1 p-2">
        <RouterLink
          v-for="item in nav"
          :key="item.name"
          :to="item.path"
          class="block rounded px-3 py-2 text-sm transition-colors"
          :class="
            route.name === item.name
              ? 'bg-primary/20 font-medium text-foreground'
              : 'text-muted-foreground hover:bg-surface-hover hover:text-foreground'
          "
        >
          {{ item.label }}
        </RouterLink>
      </nav>
      <div class="border-t border-border p-3">
        <p class="truncate text-[10px] text-muted-foreground" :title="auth.session?.device_id">
          device: {{ (auth.session?.device_id || '—').slice(0, 8) }}…
        </p>
        <button
          class="mt-2 w-full rounded border border-border px-2 py-1 text-xs text-muted-foreground hover:bg-surface-hover hover:text-foreground"
          @click="doLogout"
        >
          Cerrar sesión
        </button>
      </div>
    </aside>

    <div class="flex min-w-0 flex-1 flex-col">
      <header class="flex items-center justify-between border-b border-border px-6 py-3">
        <div class="flex items-center gap-2 text-xs">
          <span
            class="inline-block h-2 w-2 rounded-full"
            :class="backendUp ? 'bg-success' : 'bg-destructive'"
            :title="backendUp ? 'Backend conectado' : 'Backend desconectado'"
          />
          <span class="text-muted-foreground">{{ backendUp ? 'Backend :8000 conectado' : 'Backend :8000 sin respuesta' }}</span>
        </div>
        <p class="text-xs text-muted-foreground">{{ auth.session?.user_id || 'local' }}</p>
      </header>
      <main class="flex-1 overflow-y-auto p-6">
        <RouterView />
      </main>
    </div>
  </div>
</template>
