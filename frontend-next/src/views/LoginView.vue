<script setup lang="ts">
import { useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { ApiError, getDeviceId } from '@/lib/api'
import { ref } from 'vue'

const auth = useAuthStore()
const router = useRouter()
const deviceId = ref(getDeviceId())

async function submit() {
  try {
    await auth.login(deviceId.value)
    const redirect = typeof router.currentRoute.value.query.redirect === 'string'
      ? router.currentRoute.value.query.redirect
      : '/'
    router.push(redirect)
  } catch (e) {
    // error already surfaced via auth.error
    if (!(e instanceof ApiError)) throw e
  }
}
</script>

<template>
  <div class="flex min-h-screen items-center justify-center bg-background p-6">
    <div class="w-full max-w-sm rounded-lg border border-border bg-surface p-8">
      <p class="text-xs font-semibold uppercase tracking-[0.3em] text-primary">OWNEX</p>
      <h1 class="mt-2 text-xl font-bold text-foreground">Command Center</h1>
      <p class="mt-1 text-sm text-muted-foreground">
        Acceso por dispositivo — no hay contraseñas. Se genera una sesión Bearer local.
      </p>

      <form class="mt-6 space-y-4" @submit.prevent="submit">
        <div>
          <label class="mb-1 block text-xs font-medium uppercase tracking-wide text-muted-foreground">
            Device ID
          </label>
          <input
            v-model="deviceId"
            type="text"
            class="w-full rounded border border-border bg-background px-3 py-2 font-mono text-xs text-foreground outline-none focus:border-primary"
            :disabled="auth.loading"
          />
          <p class="mt-1 text-[10px] text-muted-foreground">
            Se guarda en localStorage; podés cambiarlo para otra "identidad" de dispositivo.
          </p>
        </div>

        <p v-if="auth.error" class="rounded border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive">
          {{ auth.error }}
        </p>

        <button
          type="submit"
          :disabled="auth.loading || !deviceId.trim()"
          class="w-full rounded bg-primary px-4 py-2.5 text-sm font-semibold text-primary-foreground transition-opacity hover:opacity-90 disabled:opacity-50"
        >
          {{ auth.loading ? 'Autenticando…' : 'Entrar' }}
        </button>
      </form>

      <p class="mt-6 text-center text-[10px] text-muted-foreground">
        POST /api/auth/login → Bearer token · frontend-next
      </p>
    </div>
  </div>
</template>
