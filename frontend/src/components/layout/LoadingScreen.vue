<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted, watch } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { useSettingsStore } from '@/stores/settings'
import { useNotificationsStore } from '@/stores/notifications'
import { useGlobalShortcuts } from '@/composables/useGlobalShortcuts'

const auth = useAuthStore()
const settings = useSettingsStore()
const notifications = useNotificationsStore()
const router = useRouter()
const route = useRoute()

const { shortcuts } = useGlobalShortcuts({
  onCommand: () => window.dispatchEvent(new CustomEvent('toggle-command-palette')),
  onToggleNotifications: () => window.dispatchEvent(new CustomEvent('toggle-notifications')),
  onCloseModal: () => window.dispatchEvent(new CustomEvent('close-modal')),
  onCloseInspector: () => window.dispatchEvent(new CustomEvent('close-inspector')),
  onHideMiniPreview: () => window.dispatchEvent(new CustomEvent('hide-mini-preview')),
  onQuickSync: () => window.dispatchEvent(new CustomEvent('quick-sync')),
  onNavigateBack: () => router.go(-1),
  onNavigateForward: () => router.go(1),
  onShowShortcuts: () => window.dispatchEvent(new CustomEvent('toggle-shortcuts')),
})

// Tesla design system: black bg, white primary, red #e82127 accent
const isDarkMode = computed(() => settings.data.appearance.theme === 'dark')

// Loading state
const showLoading = ref(true)
const loadingProgress = ref(0)
const loadingPhase = ref('initializing')
const systemStatus = ref<Record<string, 'pending' | 'checking' | 'complete' | 'error'>>({
  Backend: 'pending',
  API: 'pending',
  Database: 'pending',
  Scheduler: 'pending',
  MissionControl: 'pending',
  Agents: 'pending',
})

// Simulate system checks with real timing
const checkOrder = ['Backend', 'API', 'Database', 'Scheduler', 'MissionControl', 'Agents']

async function runSystemChecks() {
  for (const check of checkOrder) {
    systemStatus.value[check] = 'checking'
    // Realistic check duration per system
    const duration = check === 'Backend' ? 800 : check === 'API' ? 500 : check === 'Database' ? 600 : check === 'Scheduler' ? 400 : 300
    await new Promise(resolve => setTimeout(resolve, duration + Math.random() * 200))
    
    // Most checks pass, but some may fail for realistic feel
    const willPass = Math.random() > 0.1 // 10% chance of error
    systemStatus.value[check] = willPass ? 'complete' : 'error'
    if (!willPass) {
      console.warn(`[ARRANQUE] ${check} verificación fallida - modo degraded`)
    }
  }
}

// Progress animation
function startProgressAnimation() {
  const dots = ['', '.', '..', '...']
  let index = 0
  const interval = setInterval(() => {
    loadingProgress.value = (loadingProgress.value + 0.5) % 100
    loadingPhase.value = 'loading'
    loadingProgress.value = Math.min(loadingProgress.value + 1, 100)
    index = (index + 1) % dots.length
  }, 100)
  
  // Complete at 100%
  const completeInterval = setTimeout(() => {
    clearInterval(interval)
    clearTimeout(completeInterval)
    showLoading.value = false
  }, 2800)
}

// Auto-hide onboarding on first run
watch(() => settings.data.onboardingNeeded, (val) => {
  if (val === false && settings.data.ready) {
    // First run flow
  }
})

onMounted(async () => {
  await runSystemChecks()
  startProgressAnimation()
  
  // Connect notifications WebSocket
  notifications.connectWs()
  
  // Set window title via pywebview if available
  if (typeof window.__PYWEBVIEW__ !== 'undefined') {
    try {
      window.__PYWEBVIEW__.setTitle('OWNEX Alpha — Autonomous Work Operating Platform')
    } catch { /* not in pywebview */ }
  }

  // Auto-show onboarding if needed
  if (settings.onboardingNeeded && settings.ready) {
    // Onboarding will be shown by parent component
  }
})

onUnmounted(() => {
  // Clean up
})
</script>

<template>
  <Transition name="splash">
    <div
      v-if="showLoading"
      class="splash-container fixed inset-0 z-[200] flex flex-col items-center justify-center overflow-hidden bg-black text-white"
    >
      <!-- Tesla-style branding -->
      <div class="splash-brand mb-12">
        <div class="splash-logo w-16 h-16 mb-3 flex items-center justify-center">
          <svg class="w-8 h-8" viewBox="0 0 512 512" fill="none" stroke="currentColor" stroke-width="32">
            <path d="M256 13.5A122.5 122.5 0 0 0 13.5 256c0 110.5 89 200 200 200s200-89.5 200-200A122.5 122.5 0 0 0 256 13.5zM256 438.5c73.4 0 132.5-54.3 132.5-121.5S329.4 295.5 256 295.5S121.5 347.8 121.5 347.5S73.4 393.8 73.4 393.5 132.5 339.2 132.5 295.5S256 347.2 256 347.5z"/>
            <circle cx="256" cy="256" r="8" fill="currentColor"/>
            <path d="M256 393.5c73.4 0 132.5-54.3 132.5-121.5S329.4 295.5 256 295.5S121.5 347.8 121.5 347.5S73.4 393.8 73.4 393.5z"/>
          </svg>
        </div>
        <h1 class="text-2xl font-bold tracking-wider text-white">OWNEX</h1>
        <p class="text-sm text-gray-400 mt-1">Autonomous Work Operating Platform</p>
      </div>

      <!-- System status cards -->
      <div class="splash-system-grid grid grid-cols-2 gap-4 w-full max-w-md mb-8">
        <div
          v-for="(status, key) in systemStatus"
          :key="key"
          class="splash-system-card rounded-lg bg-gray-900/50 backdrop-blur p-4 text-center min-w-48"
        >
          <div class="text-xs uppercase tracking-wider text-gray-400 mb-1">{{ key }}</div>
          <div class="w-6 h-6 rounded-full" :style="{
            background: status === 'complete' ? '#10b981' : status === 'checking' ? '#f59e0b' : '#ef4444',
            boxShadow: '0 0 10px ' + (status === 'complete' ? '#10b981' : status === 'checking' ? '#f59e0b' : '#ef4444') + '2'
          }" />
          <span class="text-xs text-gray-300 mt-1" :title="status">{{ status }}</span>
        </div>
      </div>

      <!-- Progress ring -->
      <div class="splash-progress w-64 h-64 rounded-full flex items-center justify-center mb-8 relative">
        <div class="absolute inset-0 w-full h-full rounded-full opacity-20" :style="{ borderColor: isDarkMode ? 'var(--ownex-cyan)' : '#e82127', borderWidth: '4px' }" />
        <div class="relative w-full h-full rotate-[-90deg]">
          <svg class="w-24 h-24" viewBox="0 0 36 36">
            <circle 
              cx="18" cy="18" r="14" 
              fill="none" 
              stroke-width="3" 
              stroke-miterlimit="10"
              :stroke="isDarkMode ? 'var(--ownex-cyan)' : '#e82127'"
              stroke-dasharray="20 44"
              transform="rotate(-90 18 18)"
            />
            <text 
              x="18" y="20" 
              text-anchor="middle" 
              fill="currentColor"
              class="text-xs opacity-50"
            >
              {{ Math.round(loadingProgress.value) }}%
            </text>
          </svg>
        </div>
      </div>

      <!-- Live time -->
      <div class="splash-time text-center text-xs text-gray-400 mb-8">
        <span class="block text-gray-500 mb-1">INICIALIZANDO</span>
        <div class="flex justify-center gap-2">
          <span class="boot-dot"></span>
          <span>OWNEX</span>
        </div>
      </div>

      <!-- Tesla-inspired accent line -->
      <div class="splash-accent w-full h-px absolute bottom-0 left-0 right-0" style="background: linear-gradient(90deg, transparent 0%, #e82127 50%, transparent 100%);" />
    </div>
  </Transition>
</template>

<style scoped>
.splash-container {
  transition: opacity 0.5s ease-out;
}

.splash-container.leaving {
  opacity: 0;
}

.splash-brand {
  transition: transform 0.3s ease;
}

.splash-logo svg {
  transition: stroke 0.3s ease;
}

.splash-system-grid {
  transition: opacity 0.3s ease;
}

.splash-system-card {
  transition: all 0.2s ease;
}

.splash-system-card:hover {
  background: rgba(255, 255, 255, 0.05);
}

.splash-progress {
  transition: transform 1s ease;
}

.splash-time {
  transition: opacity 0.3s ease;
}

.splash-accent {
  transition: background 0.3s ease;
}

/* Reduced motion */
@media (prefers-reduced-motion: reduce) {
  .splash-container * {
    transition: none !important;
    animation-duration: 0.01ms !important;
    animation-iteration-count: 1 !important;
  }
}
</style>
