import { createRouter, createWebHistory } from 'vue-router'

import { useAuthStore } from '@/stores/auth'
import AgentsView from '@/views/AgentsView.vue'
import AuditView from '@/views/AuditView.vue'
import EarnView from '@/views/EarnView.vue'
import InvestView from '@/views/InvestView.vue'
import ManageView from '@/views/ManageView.vue'
import MissionControlView from '@/views/MissionControlView.vue'
import NotificationsView from '@/views/NotificationsView.vue'
import RemoteView from '@/views/RemoteView.vue'
import SystemView from '@/views/SystemView.vue'

export const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    { path: '/', redirect: '/mission-control' },
    { path: '/mission-control', name: 'mission-control', component: MissionControlView },
    { path: '/earn', name: 'earn', component: EarnView },
    { path: '/invest', name: 'invest', component: InvestView },
    { path: '/manage', name: 'manage', component: ManageView },
    { path: '/agents', name: 'agents', component: AgentsView },
    { path: '/remote', name: 'remote', component: RemoteView },
    { path: '/audit', name: 'audit', component: AuditView },
    { path: '/notifications', name: 'notifications', component: NotificationsView },
    { path: '/system', name: 'system', component: SystemView },
    { path: '/:pathMatch(.*)*', redirect: '/mission-control' },
  ],
})

router.beforeEach(async () => {
  const auth = useAuthStore()
  if (!auth.ready) await auth.autoLogin()
})
