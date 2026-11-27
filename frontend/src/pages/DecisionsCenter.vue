<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '@/lib/api'
import { useToast } from '@/composables/useToast'
import {
  Scale, RefreshCw, CheckCircle2, XCircle, ArrowRight,
  Hourglass, BadgeCheck, AlertTriangle, ListChecks, Loader2, ShieldCheck,
} from '@lucide/vue'
import Card from '@/components/ui/Card.vue'
import CardContent from '@/components/ui/CardContent.vue'
import Badge from '@/components/ui/Badge.vue'
import Button from '@/components/ui/Button.vue'
import Skeleton from '@/components/ui/Skeleton.vue'
import EmptyState from '@/components/ui/EmptyState.vue'

const { toast } = useToast()
const router = useRouter()

// ── Types ──

interface DigestDecision {
  type: string
  title: string
  platform?: string
  reward?: number | null
  severity?: string
  action?: string
  url?: string
  priority?: number
  why?: string
}

interface PendingNotificationAction {
  action_id: string
  title: string
  reason: string
  impact: string
  steps: string[]
  ui_path: string
  category: string
  priority: string
  created_at: string
  subject_id?: string
  subject_type?: string
}

interface ExecutionQueueItem {
  item_id: string
  state: string
  payload: Record<string, any>
  history: string[]
}

interface CapabilityApproval {
  approval_id: string
  capability: string
  module: string
  name?: string
  category?: string
  requested_at?: number
  dry_run?: boolean
  evaluation?: Record<string, any>
}

interface DecisionEngineStatus {
  engine?: string
  decisions_made?: number
  beliefs?: number
  advice?: string
}

// ── State ──

const loading = ref(true)
const refreshing = ref(false)
const acting = ref<string | null>(null)

const digest = ref<{ decisions: DigestDecision[]; best_action: DigestDecision | null; counts: Record<string, number>; generated_at?: string } | null>(null)
const notificationActions = ref<PendingNotificationAction[]>([])
const queueItems = ref<ExecutionQueueItem[]>([])
const capabilityApprovals = ref<CapabilityApproval[]>([])
const engineStatus = ref<DecisionEngineStatus | null>(null)
// V5.2: fuentes que fallaron en el último fetch — datos parciales honestos,
// nunca un "todo vacío" que en realidad esconde errores de backend.
const failedSources = ref<string[]>([])

// Envelope helper: some routers wrap payloads in { data: ... }
function unwrap<T>(res: any): T {
  if (res && typeof res === 'object' && 'data' in res && res.data !== undefined) return res.data as T
  return res as T
}

// ── Fetch ──

async function fetchAll(silent = false) {
  if (!silent) loading.value = true
  failedSources.value = []
  const markFailed = (label: string, r: PromiseSettledResult<any>) => {
    if (r.status === 'rejected') failedSources.value.push(label)
  }
  try {
    const [digestRes, notifRes, queueRes, capRes, engineRes] = await Promise.allSettled([
      api.get<any>('/api/daily-digest'),
      api.get<any>('/api/notifications/pending-actions'),
      api.get<any>('/api/execution-queue', { state: 'waiting_human' }),
      api.get<any>('/api/capability-expansion/approvals'),
      api.get<any>('/decision/status'), // best-effort: mounted at root, may 404
    ])
    markFailed('digest diario', digestRes)
    markFailed('acciones de notificaciones', notifRes)
    markFailed('cola de ejecución', queueRes)
    markFailed('aprobaciones de capabilities', capRes)
    // engineRes es best-effort por diseño — no cuenta como fuente fallida.

    if (digestRes.status === 'fulfilled') {
      const d = digestRes.value || {}
      digest.value = {
        decisions: Array.isArray(d.decisions) ? d.decisions : [],
        best_action: d.best_action ?? null,
        counts: d.counts || {},
        generated_at: d.generated_at,
      }
    }

    if (notifRes.status === 'fulfilled') {
      const d = unwrap<any>(notifRes.value)
      notificationActions.value = Array.isArray(d?.actions) ? d.actions : Array.isArray(d) ? d : []
    }

    if (queueRes.status === 'fulfilled') {
      const d = unwrap<any>(queueRes.value)
      queueItems.value = Array.isArray(d) ? d : []
    }

    if (capRes.status === 'fulfilled') {
      const d = unwrap<any>(capRes.value)
      capabilityApprovals.value = Array.isArray(d?.pending) ? d.pending : []
    }

    if (engineRes.status === 'fulfilled') {
      engineStatus.value = engineRes.value || null
    }
  } catch (e: any) {
    if (!silent) toast.error('Error', e?.message || 'No se pudieron cargar las decisiones')
  } finally {
    loading.value = false
    refreshing.value = false
  }
}

async function refresh() {
  refreshing.value = true
  await fetchAll(true)
  toast.success('Actualizado', 'Decisiones refrescadas')
}

// ── Actions ──

async function resolveNotification(actionId: string) {
  acting.value = `notif-${actionId}`
  try {
    await api.post(`/api/notifications/actions/${encodeURIComponent(actionId)}/resolve`, {})
    notificationActions.value = notificationActions.value.filter(a => a.action_id !== actionId)
    toast.success('Resuelto', 'Acción marcada como resuelta')
  } catch (e: any) {
    toast.error('Error', e?.message || 'No se pudo resolver la acción')
  } finally {
    acting.value = null
  }
}

async function approveQueueItem(item: ExecutionQueueItem) {
  acting.value = `queue-${item.item_id}`
  try {
    await api.post(`/api/execution-queue/${encodeURIComponent(item.item_id)}/approve`, {})
    queueItems.value = queueItems.value.filter(q => q.item_id !== item.item_id)
    toast.success('Aprobado', 'Item liberado para ejecución')
  } catch (e: any) {
    toast.error('Error', e?.message || 'No se pudo aprobar la ejecución')
  } finally {
    acting.value = null
  }
}

async function rejectQueueItem(item: ExecutionQueueItem) {
  acting.value = `queue-${item.item_id}`
  try {
    await api.post(`/api/execution-queue/${encodeURIComponent(item.item_id)}/transition`, { target_state: 'rejected' })
    queueItems.value = queueItems.value.filter(q => q.item_id !== item.item_id)
    toast.success('Rechazado', 'Item rechazado')
  } catch (e: any) {
    toast.error('Error', e?.message || 'No se pudo rechazar el item')
  } finally {
    acting.value = null
  }
}

async function decideCapability(approval: CapabilityApproval, granted: boolean) {
  acting.value = `cap-${approval.approval_id}`
  try {
    await api.post(`/api/capability-expansion/approvals/${encodeURIComponent(approval.approval_id)}/decide`, { granted })
    capabilityApprovals.value = capabilityApprovals.value.filter(a => a.approval_id !== approval.approval_id)
    toast.success(granted ? 'Aprobado' : 'Denegado', `Capability ${approval.capability} ${granted ? 'instalada' : 'denegada'}`)
  } catch (e: any) {
    toast.error('Error', e?.message || 'No se pudo registrar la decisión')
  } finally {
    acting.value = null
  }
}

function goTo(url?: string) {
  if (url) router.push(url)
}

// ── Computed ──

const totalPending = computed(() =>
  (digest.value?.decisions.length || 0) +
  notificationActions.value.length +
  queueItems.value.length +
  capabilityApprovals.value.length,
)

const priorityBadge = (p?: string | number) => {
  const s = String(p ?? '').toLowerCase()
  if (s === 'critical' || s === 'high' || Number(p) >= 2000) return { variant: 'destructive' as const, label: String(p ?? 'high') }
  if (s === 'medium' || (Number(p) >= 500 && Number(p) < 2000)) return { variant: 'warning' as const, label: String(p ?? 'medium') }
  return { variant: 'info' as const, label: String(p ?? 'low') }
}

const queueTitle = (item: ExecutionQueueItem) =>
  item.payload?.title || item.payload?.name || item.payload?.description || item.item_id

const queueDetail = (item: ExecutionQueueItem) => {
  const p = item.payload || {}
  const parts: string[] = []
  if (p.reward != null) parts.push(`Recompensa: $${Number(p.reward).toLocaleString()}`)
  if (p.platform) parts.push(`Plataforma: ${p.platform}`)
  if (p.reason) parts.push(String(p.reason))
  return parts.join(' · ') || 'Item en cola de ejecución esperando aprobación humana'
}

function fmtRequestedAt(ts?: number) {
  if (!ts) return ''
  try { return new Date(ts * 1000).toLocaleString() } catch { return '' }
}

onMounted(() => fetchAll())
</script>

<template>
  <div class="p-6 space-y-6 animate-in">
    <!-- Header -->
    <div class="flex items-center justify-between">
      <div class="flex items-center gap-3">
        <div class="flex h-9 w-9 items-center justify-center rounded-lg bg-primary/10 ring-1 ring-primary/20">
          <Scale class="h-5 w-5 text-primary" />
        </div>
        <div>
          <h1 class="text-lg font-bold tracking-tight text-foreground">Centro de Decisiones</h1>
          <p class="text-xs text-muted-foreground">
            Todo lo que requiere tu autorización, en un solo lugar
            <span v-if="digest?.generated_at" class="ml-1">· digest {{ new Date(digest.generated_at).toLocaleTimeString() }}</span>
          </p>
        </div>
      </div>
      <div class="flex items-center gap-2">
        <Badge :variant="totalPending > 0 ? 'warning' : 'success'" size="md">
          {{ totalPending }} pendiente{{ totalPending === 1 ? '' : 's' }}
        </Badge>
        <Button size="sm" variant="outline" @click="refresh" :loading="refreshing">
          <RefreshCw class="h-3.5 w-3.5" /> Actualizar
        </Button>
      </div>
    </div>

    <!-- Loading -->
    <div v-if="loading" class="space-y-4">
      <Skeleton class="h-24 rounded-xl" />
      <Skeleton v-for="i in 3" :key="i" class="h-20 rounded-xl" />
    </div>

    <template v-else>
      <!-- Partial/total data failure — honest degraded state -->
      <Card v-if="failedSources.length" class="border-warning/40 bg-warning/5">
        <CardContent class="py-3">
          <div class="flex items-start gap-3">
            <AlertTriangle class="h-4 w-4 text-warning shrink-0 mt-0.5" />
            <div>
              <p class="text-sm font-medium text-foreground">
                {{ failedSources.length >= 4 ? 'No se pudieron cargar las fuentes de decisiones' : 'Datos parciales — algunas fuentes fallaron' }}
              </p>
              <p class="text-xs text-muted-foreground mt-0.5">
                Sin datos de: {{ failedSources.join(', ') }}. Lo que ves puede estar incompleto — revisá la conexión con el backend.
              </p>
            </div>
          </div>
        </CardContent>
      </Card>

      <!-- Empty state global (solo cuando TODAS las fuentes respondieron) -->
      <EmptyState
        v-if="totalPending === 0 && failedSources.length === 0"
        icon="CheckCircle2"
        title="Sin decisiones pendientes"
        description="No hay nada esperando tu autorización ahora mismo. El sistema sigue operando de forma autónoma."
        :action-label="undefined"
      />

      <!-- Best action highlight -->
      <Card v-if="digest?.best_action" class="border-primary/30 bg-primary/5">
        <CardContent class="pt-4">
          <div class="flex items-start gap-3">
            <BadgeCheck class="h-5 w-5 text-primary shrink-0 mt-0.5" />
            <div class="flex-1 min-w-0">
              <p class="text-[10px] font-mono font-bold uppercase tracking-wider text-primary mb-1">Mejor acción ahora</p>
              <p class="text-sm font-semibold text-foreground">{{ digest.best_action.title }}</p>
              <p class="text-xs text-muted-foreground mt-1">{{ digest.best_action.why || digest.best_action.action || 'Mayor impacto esperado' }}</p>
            </div>
            <Button v-if="digest.best_action.url" size="sm" variant="outline" @click="goTo(digest.best_action.url)">
              Ir <ArrowRight class="h-3.5 w-3.5" />
            </Button>
          </div>
        </CardContent>
      </Card>

      <!-- ═══ DAILY DIGEST DECISIONS ═══ -->
      <div v-if="digest?.decisions?.length" class="space-y-2">
        <h2 class="font-mono text-xs font-semibold text-foreground uppercase tracking-wider flex items-center gap-2">
          <ListChecks class="h-3.5 w-3.5" /> Digest diario
          <Badge variant="outline" size="xs">{{ digest.decisions.length }}</Badge>
        </h2>
        <div class="grid grid-cols-1 gap-2">
          <Card v-for="(d, i) in digest.decisions" :key="`digest-${i}`">
            <CardContent class="py-3">
              <div class="flex items-start gap-3">
                <div class="flex-1 min-w-0">
                  <div class="flex items-center gap-2 flex-wrap">
                    <span class="text-sm font-medium text-foreground">{{ d.title }}</span>
                    <Badge :variant="priorityBadge(d.priority).variant" size="xs">{{ priorityBadge(d.priority).label }}</Badge>
                    <Badge v-if="d.type" variant="default" size="xs">{{ d.type.replace('_', ' ') }}</Badge>
                  </div>
                  <p class="text-xs text-muted-foreground mt-1">
                    <template v-if="d.action">Acción requerida: {{ d.action }}</template>
                    <template v-if="d.reward != null"> · Recompensa estimada: ${{ Number(d.reward).toLocaleString() }}</template>
                    <template v-if="d.severity"> · Severidad: {{ d.severity }}</template>
                  </p>
                </div>
                <Button v-if="d.url" size="sm" variant="outline" @click="goTo(d.url)">
                  Revisar <ArrowRight class="h-3.5 w-3.5" />
                </Button>
              </div>
            </CardContent>
          </Card>
        </div>
      </div>

      <!-- ═══ NOTIFICATION PENDING ACTIONS ═══ -->
      <div v-if="notificationActions.length" class="space-y-2">
        <h2 class="font-mono text-xs font-semibold text-foreground uppercase tracking-wider flex items-center gap-2">
          <AlertTriangle class="h-3.5 w-3.5 text-warning" /> Acciones que requieren intervención
          <Badge variant="outline" size="xs">{{ notificationActions.length }}</Badge>
        </h2>
        <div class="grid grid-cols-1 gap-2">
          <Card v-for="a in notificationActions" :key="a.action_id">
            <CardContent class="py-3">
              <div class="flex items-start gap-3">
                <div class="flex-1 min-w-0">
                  <div class="flex items-center gap-2 flex-wrap">
                    <span class="text-sm font-medium text-foreground">{{ a.title }}</span>
                    <Badge :variant="a.priority === 'high' || a.priority === 'critical' ? 'destructive' : a.priority === 'medium' ? 'warning' : 'info'" size="xs">{{ a.priority }}</Badge>
                    <Badge v-if="a.category" variant="default" size="xs">{{ a.category }}</Badge>
                  </div>
                  <p v-if="a.reason" class="text-xs text-muted-foreground mt-1">Qué se detectó: {{ a.reason }}</p>
                  <p v-if="a.impact" class="text-xs text-muted-foreground mt-0.5">Impacto: {{ a.impact }}</p>
                  <p v-if="a.steps?.length" class="text-[11px] text-muted-foreground mt-1">
                    Pasos: {{ a.steps.slice(0, 3).join(' → ') }}{{ a.steps.length > 3 ? '…' : '' }}
                  </p>
                </div>
                <div class="flex flex-col gap-1 shrink-0">
                  <Button v-if="a.ui_path" size="sm" variant="ghost" @click="goTo(a.ui_path)">
                    Abrir
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    :disabled="acting === `notif-${a.action_id}`"
                    @click="resolveNotification(a.action_id)"
                  >
                    <Loader2 v-if="acting === `notif-${a.action_id}`" class="h-3.5 w-3.5 animate-spin" />
                    <CheckCircle2 v-else class="h-3.5 w-3.5" />
                    Resolver
                  </Button>
                </div>
              </div>
            </CardContent>
          </Card>
        </div>
      </div>

      <!-- ═══ EXECUTION QUEUE (waiting_human) ═══ -->
      <div v-if="queueItems.length" class="space-y-2">
        <h2 class="font-mono text-xs font-semibold text-foreground uppercase tracking-wider flex items-center gap-2">
          <Hourglass class="h-3.5 w-3.5 text-warning" /> Ejecuciones esperando aprobación
          <Badge variant="outline" size="xs">{{ queueItems.length }}</Badge>
          <span class="font-mono text-[9px] font-normal normal-case tracking-normal text-muted-foreground">
            · Aprobar aquí es la única vía que libera una ejecución real
          </span>
        </h2>
        <div class="grid grid-cols-1 gap-2">
          <Card v-for="item in queueItems" :key="item.item_id">
            <CardContent class="py-3">
              <div class="flex items-start gap-3">
                <div class="flex-1 min-w-0">
                  <div class="flex items-center gap-2 flex-wrap">
                    <span class="text-sm font-medium text-foreground">{{ queueTitle(item) }}</span>
                    <Badge variant="warning" size="xs">{{ item.state }}</Badge>
                  </div>
                  <p class="text-xs text-muted-foreground mt-1">{{ queueDetail(item) }}</p>
                  <p class="text-[10px] font-mono text-muted-foreground mt-1">{{ item.item_id }}</p>
                </div>
                <div class="flex gap-1 shrink-0">
                  <Button
                    size="sm"
                    variant="outline"
                    :disabled="acting === `queue-${item.item_id}`"
                    @click="rejectQueueItem(item)"
                  >
                    <XCircle class="h-3.5 w-3.5" /> Rechazar
                  </Button>
                  <Button
                    size="sm"
                    :disabled="acting === `queue-${item.item_id}`"
                    @click="approveQueueItem(item)"
                  >
                    <Loader2 v-if="acting === `queue-${item.item_id}`" class="h-3.5 w-3.5 animate-spin" />
                    <CheckCircle2 v-else class="h-3.5 w-3.5" />
                    Aprobar
                  </Button>
                </div>
              </div>
            </CardContent>
          </Card>
        </div>
      </div>

      <!-- ═══ CAPABILITY EXPANSION APPROVALS ═══ -->
      <div v-if="capabilityApprovals.length" class="space-y-2">
        <h2 class="font-mono text-xs font-semibold text-foreground uppercase tracking-wider flex items-center gap-2">
          <ShieldCheck class="h-3.5 w-3.5 text-primary" /> Cambios críticos de capabilities
          <Badge variant="outline" size="xs">{{ capabilityApprovals.length }}</Badge>
        </h2>
        <p class="text-[10px] font-mono text-muted-foreground -mt-1">
          Aprobar instala la capability en el registro — NO autoriza órdenes ni ejecuciones reales.
          Las ejecuciones solo se liberan desde la cola de arriba.
        </p>
        <div class="grid grid-cols-1 gap-2">
          <Card v-for="ap in capabilityApprovals" :key="ap.approval_id">
            <CardContent class="py-3">
              <div class="flex items-start gap-3">
                <div class="flex-1 min-w-0">
                  <div class="flex items-center gap-2 flex-wrap">
                    <span class="text-sm font-medium text-foreground">{{ ap.name || ap.capability }}</span>
                    <Badge variant="info" size="xs">{{ ap.category || 'capability' }}</Badge>
                    <Badge v-if="ap.dry_run" variant="default" size="xs">dry-run</Badge>
                  </div>
                  <p class="text-xs text-muted-foreground mt-1">
                    Requiere autorización para instalar <code class="font-mono text-[10px] bg-accent/20 px-1 rounded">{{ ap.capability }}:{{ ap.module }}</code>
                    <template v-if="ap.evaluation?.score != null"> · Score: {{ ap.evaluation.score }}</template>
                  </p>
                  <p v-if="fmtRequestedAt(ap.requested_at)" class="text-[10px] text-muted-foreground mt-1">Solicitado: {{ fmtRequestedAt(ap.requested_at) }}</p>
                </div>
                <div class="flex gap-1 shrink-0">
                  <Button
                    size="sm"
                    variant="outline"
                    :disabled="acting === `cap-${ap.approval_id}`"
                    @click="decideCapability(ap, false)"
                  >
                    Denegar
                  </Button>
                  <Button
                    size="sm"
                    :disabled="acting === `cap-${ap.approval_id}`"
                    @click="decideCapability(ap, true)"
                  >
                    <Loader2 v-if="acting === `cap-${ap.approval_id}`" class="h-3.5 w-3.5 animate-spin" />
                    <CheckCircle2 v-else class="h-3.5 w-3.5" />
                    Aprobar
                  </Button>
                </div>
              </div>
            </CardContent>
          </Card>
        </div>
      </div>

      <!-- Engine status footer -->
      <Card v-if="engineStatus">
        <CardContent class="py-3">
          <p class="text-[11px] text-muted-foreground font-mono">
            Decision Engine: {{ engineStatus.decisions_made ?? 0 }} decisiones históricas ·
            {{ engineStatus.beliefs ?? 0 }} creencias
            <template v-if="engineStatus.advice"> · {{ engineStatus.advice }}</template>
          </p>
        </CardContent>
      </Card>
    </template>
  </div>
</template>

