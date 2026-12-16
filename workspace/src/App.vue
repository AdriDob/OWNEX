<script setup lang="ts">
import { onUnmounted } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore, useHealthStore } from '@/stores/auth'
import { useNotificationsStore } from '@/stores/notifications'

const auth = useAuthStore()
const health = useHealthStore()
const notifications = useNotificationsStore()
const router = useRouter()

let healthTimer: ReturnType<typeof setInterval>
let notifTimer: ReturnType<typeof setInterval>

function onUnauthorized() {
  auth.user = null
  router.push({ name: 'login' })
}

window.addEventListener('ownex:unauthorized', onUnauthorized)
health.poll()
notifications.poll()
healthTimer = setInterval(() => health.poll(), 15_000)
notifTimer = setInterval(() => notifications.poll(), 30_000)

onUnmounted(() => {
  window.removeEventListener('ownex:unauthorized', onUnauthorized)
  clearInterval(healthTimer)
  clearInterval(notifTimer)
})
</script>

<template>
  <RouterView />
</template>
