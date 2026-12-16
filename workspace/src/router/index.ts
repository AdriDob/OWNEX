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
import SistemaView from '@/views/SistemaView.vue'
import SystemView from '@/views/SystemView.vue'

export const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    { path: '/', redirect: '/hoy' },
    { path: '/hoy', name: 'hoy', component: MissionControlView },
    {
      path: '/fuentes',
      name: 'fuentes',
      component: EarnView,
      props: { fixedTab: 'sources' },
    },
    {
      path: '/explorar',
      name: 'explorar',
      component: EarnView,
      props: { fixedTab: 'explore' },
    },
    {
      path: '/trabajo',
      name: 'trabajo',
      component: EarnView,
      props: { fixedTab: 'workbank' },
    },
    {
      path: '/dinero',
      name: 'dinero',
      component: EarnView,
      props: { fixedTab: 'income' },
    },
    { path: '/dinero/gestion', name: 'dinero-gestion', component: ManageView },
    { path: '/inversiones', name: 'inversiones', component: InvestView },
    { path: '/sistema', name: 'sistema', component: SistemaView },
    { path: '/sistema/agentes', name: 'sistema-agentes', component: AgentsView },
    { path: '/sistema/remoto', name: 'sistema-remoto', component: RemoteView },
    { path: '/sistema/auditoria', name: 'sistema-auditoria', component: AuditView },
    {
      path: '/sistema/notificaciones',
      name: 'sistema-notificaciones',
      component: NotificationsView,
    },
    { path: '/sistema/configuracion', name: 'sistema-config', component: SystemView },
    // Legacy redirects
    { path: '/mission-control', redirect: '/hoy' },
    { path: '/earn', redirect: '/explorar' },
    { path: '/invest', redirect: '/inversiones' },
    { path: '/manage', redirect: '/dinero/gestion' },
    { path: '/agents', redirect: '/sistema/agentes' },
    { path: '/remote', redirect: '/sistema/remoto' },
    { path: '/audit', redirect: '/sistema/auditoria' },
    { path: '/notifications', redirect: '/sistema/notificaciones' },
    { path: '/system', redirect: '/sistema/configuracion' },
    { path: '/:pathMatch(.*)*', redirect: '/hoy' },
  ],
})

router.beforeEach(async () => {
  const auth = useAuthStore()
  if (!auth.ready) await auth.autoLogin()
})
