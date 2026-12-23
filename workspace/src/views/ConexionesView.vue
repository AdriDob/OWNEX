<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { api } from '@/lib/api'

interface ConnectionAccount {
  provider?: string
  domain?: string
  status?: string
  [key: string]: unknown
}

interface Connections {
  accounts?: ConnectionAccount[]
  by_domain?: Record<string, string[]>
}

interface Patrimony {
  totals?: Record<string, unknown>
  accounts?: { provider?: string; domain?: string; balance?: number | string | null; currency?: string }[]
  distribution?: Record<string, unknown>
  history?: unknown[]
  errors?: string[]
  [key: string]: unknown
}

const DOMAIN_LABELS: Record<string, string> = {
  broker_ar: 'Brokers Argentina',
  broker_global: 'Brokers globales',
  wallet: 'Wallets',
  exchange: 'Exchanges',
  prediction_market: 'Mercados de predicción',
  fintech: 'Fintech / AR',
  opportunity: 'Oportunidades',
}

interface PlatformConnection {
  platform: string
  label: string
  category: string
  category_label: string
  how_to: string
  status: 'connected' | 'partial' | 'missing'
  required_fields: string[]
  missing_fields: string[]
  configured_fields: string[]
}

interface EarnConnections {
  platforms?: PlatformConnection[]
  connected?: number
  total?: number
}

const connections = ref<Connections | null>(null)
const patrimony = ref<Patrimony | null>(null)
const earnConnections = ref<EarnConnections | null>(null)
const loading = ref(false)
const error = ref<string | null>(null)

const STATUS_META: Record<string, { text: string; cls: string }> = {
  connected: { text: 'Conectada', cls: 'bg-success/20 text-success' },
  partial: { text: 'Parcial', cls: 'bg-warning/20 text-warning' },
  missing: { text: 'Sin credenciales', cls: 'bg-surface-hover text-muted-foreground' },
}

// Per-platform credential form state: platform -> field -> value
const credForms = ref<Record<string, Record<string, string>>>({})
const credSaving = ref<Record<string, boolean>>({})
const credError = ref<Record<string, string | null>>({})
const credSaved = ref<Record<string, boolean>>({})
const expanded = ref<Record<string, boolean>>({})
const verifyResult = ref<Record<string, string | null>>({})
const verifying = ref<Record<string, boolean>>({})

function fieldsFor(p: PlatformConnection): string[] {
  return p.missing_fields.length ? p.missing_fields : p.required_fields
}

function toggleForm(platform: string) {
  expanded.value = { ...expanded.value, [platform]: !expanded.value[platform] }
  if (!credForms.value[platform]) {
    const p = earnConnections.value?.platforms?.find((x) => x.platform === platform)
    credForms.value = {
      ...credForms.value,
      [platform]: Object.fromEntries((p ? fieldsFor(p) : []).map((f) => [f, ''])),
    }
  }
}

async function saveCredentials(p: PlatformConnection) {
  const values = credForms.value[p.platform] ?? {}
  const credentials = Object.fromEntries(
    Object.entries(values).filter(([, v]) => v.trim().length > 0),
  )
  if (!Object.keys(credentials).length) {
    credError.value = { ...credError.value, [p.platform]: 'Completá al menos un campo' }
    return
  }
  credSaving.value = { ...credSaving.value, [p.platform]: true }
  credError.value = { ...credError.value, [p.platform]: null }
  credSaved.value = { ...credSaved.value, [p.platform]: false }
  try {
    await api.post(`/api/workspace/earn/connections/${p.platform}`, { credentials })
    credSaved.value = { ...credSaved.value, [p.platform]: true }
    credForms.value = { ...credForms.value, [p.platform]: {} }
    await load()
  } catch (e) {
    credError.value = {
      ...credError.value,
      [p.platform]: e instanceof Error ? e.message : 'Error guardando credenciales',
    }
  } finally {
    credSaving.value = { ...credSaving.value, [p.platform]: false }
  }
}

async function verifyCredentials(p: PlatformConnection) {
  verifying.value = { ...verifying.value, [p.platform]: true }
  verifyResult.value = { ...verifyResult.value, [p.platform]: null }
  try {
    const res = await api.post<{ status?: string; detail?: string }>(
      `/api/workspace/earn/connections/${p.platform}/verify`,
    )
    verifyResult.value = {
      ...verifyResult.value,
      [p.platform]: `${res.status ?? '?'} — ${res.detail ?? ''}`,
    }
  } catch (e) {
    verifyResult.value = {
      ...verifyResult.value,
      [p.platform]: e instanceof Error ? e.message : 'Error verificando',
    }
  } finally {
    verifying.value = { ...verifying.value, [p.platform]: false }
  }
}

async function disconnectCredentials(p: PlatformConnection) {
  if (!window.confirm(`¿Eliminar las credenciales guardadas de ${p.label}?`)) return
  try {
    await api.post(`/api/workspace/earn/connections/${p.platform}/disconnect`)
    verifyResult.value = { ...verifyResult.value, [p.platform]: 'credenciales eliminadas' }
    await load()
  } catch (e) {
    credError.value = {
      ...credError.value,
      [p.platform]: e instanceof Error ? e.message : 'Error desconectando',
    }
  }
}

const groupedPlatforms = computed(() => {
  const groups: Record<string, PlatformConnection[]> = {}
  for (const p of earnConnections.value?.platforms ?? []) {
    ;(groups[p.category_label] ??= []).push(p)
  }
  return groups
})

async function load() {
  loading.value = true
  error.value = null
  try {
    const [c, p, ec] = await Promise.all([
      api.get<Connections>('/api/workspace/invest/connections').catch(() => null),
      api.get<Patrimony>('/api/workspace/invest/patrimony', { record: false }).catch(() => null),
      api.get<EarnConnections>('/api/workspace/earn/connections').catch(() => null),
    ])
    connections.value = c
    patrimony.value = p
    earnConnections.value = ec
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'Error cargando conexiones'
  } finally {
    loading.value = false
  }
}

onMounted(() => void load())
</script>

<template>
  <div class="space-y-4">
    <div class="flex items-center justify-between">
      <div>
        <h2 class="text-lg font-semibold">Conexiones</h2>
        <p class="text-xs text-muted-foreground">
          Cuentas conectadas y patrimonio unificado. Solo lectura — nunca se solicitan claves privadas.
        </p>
      </div>
      <button class="rounded bg-surface-hover px-3 py-1 text-sm" :disabled="loading" @click="load">
        Actualizar
      </button>
    </div>

    <p v-if="error" class="rounded bg-destructive/10 p-3 text-sm text-destructive">{{ error }}</p>
    <p v-if="loading" class="text-sm text-muted-foreground">Cargando…</p>

    <div v-if="patrimony?.totals" class="rounded border border-border bg-surface p-4">
      <h3 class="mb-2 text-sm font-semibold">Patrimonio total</h3>
      <pre class="max-h-48 overflow-auto text-xs text-muted-foreground">{{
        JSON.stringify(patrimony.totals, null, 2)
      }}</pre>
    </div>

    <div v-if="connections?.by_domain && Object.keys(connections.by_domain).length" class="space-y-3">
      <h3 class="text-sm font-semibold">Cuentas por dominio</h3>
      <div class="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
        <div
          v-for="(providers, domain) in connections.by_domain"
          :key="domain"
          class="rounded border border-border bg-surface p-3"
        >
          <div class="text-sm font-medium">{{ DOMAIN_LABELS[domain] ?? domain }}</div>
          <div class="mt-1 flex flex-wrap gap-1">
            <span
              v-for="p in providers"
              :key="p"
              class="rounded bg-surface-hover px-1.5 py-0.5 text-xs text-muted-foreground"
            >
              {{ p }}
            </span>
          </div>
        </div>
      </div>
    </div>

    <div v-if="connections?.accounts?.length" class="space-y-2">
      <h3 class="text-sm font-semibold">Detalle de cuentas</h3>
      <table class="w-full text-sm">
        <thead>
          <tr class="border-b border-border text-left text-xs text-muted-foreground">
            <th class="py-2 pr-3">Proveedor</th>
            <th class="py-2 pr-3">Dominio</th>
            <th class="py-2 pr-3">Estado</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(a, i) in connections.accounts" :key="i" class="border-b border-border/50">
            <td class="py-2 pr-3">{{ a.provider ?? '—' }}</td>
            <td class="py-2 pr-3 text-muted-foreground">{{ DOMAIN_LABELS[a.domain ?? ''] ?? a.domain ?? '—' }}</td>
            <td class="py-2 pr-3">
              <span
                class="rounded px-1.5 py-0.5 text-xs"
                :class="a.status === 'connected' || a.status === 'active' ? 'bg-success/20 text-success' : 'bg-warning/20 text-warning'"
              >
                {{ a.status ?? 'desconocido' }}
              </span>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- Platform credentials (earn / security) -->
    <div v-if="earnConnections?.platforms?.length" class="space-y-4">
      <div>
        <h3 class="text-sm font-semibold">
          Plataformas de ingreso y seguridad
          <span class="ml-1 text-xs font-normal text-muted-foreground">
            {{ earnConnections.connected }}/{{ earnConnections.total }} conectadas
          </span>
        </h3>
        <p class="text-xs text-muted-foreground">
          Las credenciales se guardan en el vault local (~/.config/ownex/opportunity.env, chmod 600).
          Nunca se muestran los valores, solo el estado.
        </p>
      </div>

      <div v-for="(plats, catLabel) in groupedPlatforms" :key="catLabel" class="space-y-2">
        <h4 class="text-xs font-semibold uppercase tracking-wide text-muted-foreground">{{ catLabel }}</h4>
        <div class="grid gap-2 sm:grid-cols-2">
          <div
            v-for="p in plats"
            :key="p.platform"
            class="rounded border border-border bg-surface p-3"
          >
            <div class="flex items-center justify-between gap-2">
              <div class="min-w-0">
                <div class="truncate text-sm font-medium">{{ p.label }}</div>
                <div class="text-[11px] text-muted-foreground">{{ p.how_to }}</div>
              </div>
              <span
                class="shrink-0 rounded px-1.5 py-0.5 text-[11px]"
                :class="STATUS_META[p.status]?.cls ?? 'bg-surface-hover text-muted-foreground'"
              >
                {{ STATUS_META[p.status]?.text ?? p.status }}
              </span>
            </div>

            <div v-if="p.missing_fields.length" class="mt-1 text-[11px] text-warning">
              Faltan: {{ p.missing_fields.join(', ') }}
            </div>

            <div class="mt-2 flex flex-wrap items-center gap-2">
              <button
                class="rounded bg-surface-hover px-2 py-1 text-xs text-muted-foreground hover:text-foreground"
                @click="toggleForm(p.platform)"
              >
                {{ expanded[p.platform] ? 'Cerrar' : p.status === 'connected' ? 'Actualizar clave' : 'Conectar' }}
              </button>
              <button
                v-if="p.status !== 'missing'"
                class="rounded bg-surface-hover px-2 py-1 text-xs text-muted-foreground hover:text-foreground disabled:opacity-50"
                :disabled="verifying[p.platform]"
                @click="verifyCredentials(p)"
              >
                {{ verifying[p.platform] ? 'Verificando…' : 'Verificar' }}
              </button>
              <button
                v-if="p.status !== 'missing'"
                class="rounded bg-surface-hover px-2 py-1 text-xs text-destructive/80 hover:text-destructive"
                @click="disconnectCredentials(p)"
              >
                Desconectar
              </button>
              <span v-if="verifyResult[p.platform]" class="text-[11px] text-muted-foreground">
                {{ verifyResult[p.platform] }}
              </span>
            </div>

            <div v-if="expanded[p.platform]" class="mt-2 space-y-2 border-t border-border/50 pt-2">
              <div v-for="field in fieldsFor(p)" :key="field">
                <label class="mb-0.5 block text-[11px] text-muted-foreground">{{ field }}</label>
                <input
                  v-model="credForms[p.platform][field]"
                  type="password"
                  autocomplete="off"
                  class="w-full rounded border border-border bg-background px-2 py-1 text-xs"
                  :placeholder="`Nuevo ${field}`"
                />
              </div>
              <p v-if="credError[p.platform]" class="text-[11px] text-destructive">{{ credError[p.platform] }}</p>
              <p v-if="credSaved[p.platform]" class="text-[11px] text-success">Guardado — el próximo sync la usa.</p>
              <button
                class="rounded bg-primary px-2 py-1 text-xs font-medium text-primary-foreground disabled:opacity-50"
                :disabled="credSaving[p.platform]"
                @click="saveCredentials(p)"
              >
                {{ credSaving[p.platform] ? 'Guardando…' : 'Guardar en vault' }}
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>

    <p v-if="!loading && !connections?.accounts?.length && !patrimony?.totals && !earnConnections?.platforms?.length" class="text-sm text-muted-foreground">
      No hay conexiones configuradas todavía. Los conectores financieros se agregan desde el Connection Manager.
    </p>
  </div>
</template>
