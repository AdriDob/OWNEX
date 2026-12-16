import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '@/stores/auth'

const routes = [
  { path: '/login', name: 'login', component: () => import('@/pages/LoginPage.vue'), meta: { public: true } },
  {
    path: '/',
    component: () => import('@/components/AppShell.vue'),
    children: [
      { path: '', redirect: '/hoy' },
      { path: 'hoy', name: 'hoy', component: () => import('@/pages/HoyPage.vue') },
      { path: 'earn', redirect: '/earn/workbank' },
      { path: 'earn/workbank', name: 'workbank', component: () => import('@/pages/WorkBankPage.vue') },
      { path: 'earn/fuentes', name: 'fuentes', component: () => import('@/pages/FuentesPage.vue') },
      { path: 'earn/oportunidades', name: 'oportunidades', component: () => import('@/pages/OportunidadesPage.vue') },
      { path: 'earn/entregas', name: 'entregas', component: () => import('@/pages/PlaceholderPage.vue'), props: { title: 'Entregas' } },
      { path: 'earn/ingresos', name: 'ingresos', component: () => import('@/pages/PlaceholderPage.vue'), props: { title: 'Ingresos' } },
      { path: 'invest', redirect: '/invest/overview' },
      { path: 'invest/overview', name: 'invest-overview', component: () => import('@/pages/InvestOverviewPage.vue') },
      { path: 'invest/conexiones', name: 'conexiones', component: () => import('@/pages/PlaceholderPage.vue'), props: { title: 'Conexiones' } },
      { path: 'invest/portfolio', name: 'portfolio', component: () => import('@/pages/PlaceholderPage.vue'), props: { title: 'Portfolio' } },
      { path: 'invest/trades', name: 'trades', component: () => import('@/pages/PlaceholderPage.vue'), props: { title: 'Trades' } },
      { path: 'invest/riesgo', name: 'riesgo', component: () => import('@/pages/PlaceholderPage.vue'), props: { title: 'Riesgo' } },
      { path: 'manage', redirect: '/manage/ledger' },
      { path: 'manage/ledger', name: 'ledger', component: () => import('@/pages/PlaceholderPage.vue'), props: { title: 'Ledger' } },
      { path: 'manage/presupuesto', name: 'presupuesto', component: () => import('@/pages/PlaceholderPage.vue'), props: { title: 'Presupuesto' } },
      { path: 'manage/automatizaciones', name: 'automatizaciones', component: () => import('@/pages/PlaceholderPage.vue'), props: { title: 'Automatizaciones' } },
      { path: 'agentes/devin', name: 'devin', component: () => import('@/pages/PlaceholderPage.vue'), props: { title: 'Devin' } },
      { path: 'agentes/sesiones', name: 'sesiones', component: () => import('@/pages/PlaceholderPage.vue'), props: { title: 'Sesiones' } },
      { path: 'agentes/cola', name: 'cola', component: () => import('@/pages/PlaceholderPage.vue'), props: { title: 'Cola' } },
      { path: 'agentes/terminal', name: 'terminal', component: () => import('@/pages/PlaceholderPage.vue'), props: { title: 'Terminal' } },
      { path: 'sistema/servicios', name: 'servicios', component: () => import('@/pages/SistemaPage.vue') },
      { path: 'sistema/conectores', name: 'conectores', component: () => import('@/pages/PlaceholderPage.vue'), props: { title: 'Conectores' } },
      { path: 'sistema/logs', name: 'logs', component: () => import('@/pages/PlaceholderPage.vue'), props: { title: 'Logs' } },
      { path: 'sistema/config', name: 'config', component: () => import('@/pages/PlaceholderPage.vue'), props: { title: 'Config' } },
    ],
  },
  { path: '/:pathMatch(.*)*', redirect: '/hoy' },
]

export const router = createRouter({
  history: createWebHistory(),
  routes,
})

router.beforeEach(async (to) => {
  if (to.meta.public) return true
  const auth = useAuthStore()
  if (!auth.ready) await auth.checkSession()
  // Local single-user app: never force the login page — pages degrade
  // gracefully if the backend session can't be established.
  return true
})
