import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '@/stores/auth'

export const routes = [
  { path: '/login', name: 'login', component: () => import('@/views/LoginView.vue'), meta: { public: true } },
  { path: '/', name: 'command-center', component: () => import('@/views/CommandCenterView.vue') },
  { path: '/income', name: 'income', component: () => import('@/views/IncomeEngineView.vue') },
  { path: '/opportunities/:kind/:id', name: 'opportunity-detail', component: () => import('@/views/OpportunityDetailView.vue'), props: true },
  { path: '/execution', name: 'execution', component: () => import('@/views/ExecutionPrepView.vue') },
  { path: '/approvals', name: 'approvals', component: () => import('@/views/ApprovalsView.vue') },
  { path: '/integrations', name: 'integrations', component: () => import('@/views/IntegrationsView.vue') },
  { path: '/:pathMatch(.*)*', redirect: '/' },
]

export const router = createRouter({
  history: createWebHistory(),
  routes,
})

router.beforeEach((to) => {
  const auth = useAuthStore()
  if (!to.meta.public && !auth.isAuthenticated) {
    return { name: 'login', query: { redirect: to.fullPath } }
  }
  if (to.name === 'login' && auth.isAuthenticated) {
    return { name: 'command-center' }
  }
})
