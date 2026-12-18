import { createRouter, createWebHistory } from 'vue-router'

import { getToken } from '@/lib/api'
import { useAuthStore } from '@/stores/auth'
import AgentsView from '@/views/AgentsView.vue'
import AuditView from '@/views/AuditView.vue'
import AutomatizacionesView from '@/views/AutomatizacionesView.vue'
import ColaView from '@/views/ColaView.vue'
import ConexionesView from '@/views/ConexionesView.vue'
import EarnView from '@/views/EarnView.vue'
import EntregasView from '@/views/EntregasView.vue'
import IngresosView from '@/views/IngresosView.vue'
import InvestView from '@/views/InvestView.vue'
import LabView from '@/views/LabView.vue'
import RiesgoView from '@/views/RiesgoView.vue'
import ManageView from '@/views/ManageView.vue'
import MissionControlView from '@/views/MissionControlView.vue'
import NotificationsView from '@/views/NotificationsView.vue'
import RemoteView from '@/views/RemoteView.vue'
import SesionesView from '@/views/SesionesView.vue'
import SistemaView from '@/views/SistemaView.vue'
import SystemView from '@/views/SystemView.vue'
import TerminalView from '@/views/TerminalView.vue'
import TradesView from '@/views/TradesView.vue'

export const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    { path: '/', redirect: '/hoy' },

    // HOY
    { path: '/hoy', name: 'hoy', component: MissionControlView },

    // EARN
    { path: '/fuentes', name: 'fuentes', component: EarnView, props: { fixedTab: 'sources' } },
    { path: '/oportunidades', name: 'oportunidades', component: EarnView, props: { fixedTab: 'explore' } },
    { path: '/trabajo', name: 'trabajo', component: EarnView, props: { fixedTab: 'workbank' } },
    { path: '/entregas', name: 'entregas', component: EntregasView },
    { path: '/ingresos', name: 'ingresos', component: IngresosView },

    // INVEST
    { path: '/inversiones', name: 'inversiones', component: InvestView, props: { fixedTab: 'cuentas' } },
    {
      path: '/inversiones/portfolio',
      name: 'inversiones-portfolio',
      component: InvestView,
      props: { fixedTab: 'portfolio' },
    },
    { path: '/inversiones/conexiones', name: 'inversiones-conexiones', component: ConexionesView },
    { path: '/inversiones/trades', name: 'inversiones-trades', component: TradesView },
    { path: '/inversiones/riesgo', name: 'inversiones-riesgo', component: RiesgoView },
    { path: '/inversiones/lab', name: 'inversiones-lab', component: LabView },

    // MANAGE
    { path: '/manage', redirect: '/manage/ledger' },
    { path: '/manage/resumen', name: 'manage-resumen', component: ManageView, props: { fixedTab: 'resumen' } },
    { path: '/manage/capital', name: 'manage-capital', component: ManageView, props: { fixedTab: 'capital' } },
    { path: '/manage/ledger', name: 'manage-ledger', component: ManageView, props: { fixedTab: 'transacciones' } },
    { path: '/manage/financiero', name: 'manage-financiero', component: ManageView, props: { fixedTab: 'financiero' } },
    {
      path: '/manage/presupuesto',
      name: 'manage-presupuesto',
      component: ManageView,
      props: { fixedTab: 'presupuestos' },
    },
    { path: '/manage/automatizaciones', name: 'manage-automatizaciones', component: AutomatizacionesView },

    // AGENTES
    { path: '/agentes', redirect: '/agentes/sesiones' },
    { path: '/agentes/sesiones', name: 'agentes-sesiones', component: SesionesView },
    { path: '/agentes/cola', name: 'agentes-cola', component: ColaView },
    { path: '/agentes/terminal', name: 'agentes-terminal', component: TerminalView },
    { path: '/agentes/devin', name: 'agentes-devin', component: AgentsView },

    // SISTEMA
    { path: '/sistema', name: 'sistema', component: SistemaView },
    { path: '/sistema/servicios', name: 'sistema-servicios', component: SystemView },
    { path: '/sistema/logs', name: 'sistema-logs', component: AuditView },
    { path: '/sistema/notificaciones', name: 'sistema-notificaciones', component: NotificationsView },
    { path: '/sistema/remoto', name: 'sistema-remoto', component: RemoteView },

    // Legacy redirects
    { path: '/mission-control', redirect: '/hoy' },
    { path: '/earn', redirect: '/oportunidades' },
    { path: '/explorar', redirect: '/oportunidades' },
    { path: '/dinero', redirect: '/ingresos' },
    { path: '/dinero/gestion', redirect: '/manage/ledger' },
    { path: '/invest', redirect: '/inversiones' },
    { path: '/agents', redirect: '/agentes' },
    { path: '/sistema/agentes', redirect: '/agentes' },
    { path: '/sistema/auditoria', redirect: '/sistema/logs' },
    { path: '/sistema/configuracion', redirect: '/sistema/servicios' },
    { path: '/remote', redirect: '/sistema/remoto' },
    { path: '/audit', redirect: '/sistema/logs' },
    { path: '/notifications', redirect: '/sistema/notificaciones' },
    { path: '/system', redirect: '/sistema/servicios' },
    { path: '/:pathMatch(.*)*', redirect: '/hoy' },
  ],
})

router.beforeEach(async () => {
  const auth = useAuthStore()
  // Also re-login when the stored token was dropped (e.g. after a 401).
  if (!auth.ready || !getToken()) await auth.autoLogin()
})
