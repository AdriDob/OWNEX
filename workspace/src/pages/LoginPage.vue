<script setup lang="ts">
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { t } from '@/i18n/es'

const auth = useAuthStore()
const router = useRouter()
const route = useRoute()

const identifier = ref('')
const password = ref('')
const error = ref('')
const loading = ref(false)

async function submit() {
  if (!identifier.value || !password.value || loading.value) return
  loading.value = true
  error.value = ''
  try {
    await auth.login(identifier.value.trim(), password.value)
    router.push((route.query.redirect as string) || '/hoy')
  } catch {
    error.value = t('loginError')
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="h-full flex items-center justify-center bg-bg">
    <form class="w-80 rounded-xl border border-border bg-panel p-6 space-y-4" @submit.prevent="submit">
      <div class="flex items-center gap-2">
        <div class="w-8 h-8 rounded-lg bg-accent/20 border border-accent/40 flex items-center justify-center text-accent-2 font-bold">
          O
        </div>
        <div>
          <div class="font-semibold text-text">{{ t('loginTitle') }}</div>
          <div class="text-[11px] text-text-faint">{{ t('loginSubtitle') }}</div>
        </div>
      </div>

      <div>
        <label class="block text-[11px] text-text-dim mb-1">{{ t('email') }}</label>
        <input
          v-model="identifier"
          type="text"
          autocomplete="username"
          class="w-full bg-panel-2 border border-border rounded-md px-3 py-2 text-sm text-text placeholder:text-text-faint"
          placeholder="usuario o email"
        />
      </div>
      <div>
        <label class="block text-[11px] text-text-dim mb-1">{{ t('password') }}</label>
        <input
          v-model="password"
          type="password"
          autocomplete="current-password"
          class="w-full bg-panel-2 border border-border rounded-md px-3 py-2 text-sm text-text"
        />
      </div>

      <p v-if="error" class="text-xs text-bad">{{ error }}</p>

      <button
        type="submit"
        class="w-full py-2 rounded-md bg-accent hover:bg-accent/90 text-white text-sm font-medium disabled:opacity-50"
        :disabled="loading || !identifier || !password"
      >
        {{ loading ? '…' : t('loginButton') }}
      </button>
    </form>
  </div>
</template>
