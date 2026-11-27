/**
 * OWNEX frontend-next — Provenance labeling.
 *
 * Clean reimplementation of the frontend/src/lib/provenance.ts concept:
 * every number rendered in the UI must declare WHERE it came from.
 * Tokens mirror real backend fields — nothing here invents data:
 *
 *  - /api/investment/status → provenance_level: EXCHANGE|API|IMPORTED|MANUAL|DERIVED|UNKNOWN
 *  - /api/discovery/live/opportunities → status: discovered|verified|ready|...|paid
 *    (reward is ADVERTISED — never income; see cores/opportunity/live_pipeline.py)
 *  - /api/financial/state/summary → verified|pending|estimated|manual|disputed|...
 *  - /api/trading/copy/status → mode: real|dry_run|paper_trading
 *  - WorkBank items → ready_to_deliver / status fields
 *
 * Canonical badge set required by the V6.1 contract:
 *   REAL · PAPER · SIMULADO · PENDIENTE · NO_VERIFICADO
 * plus informational variants (API, IMPORTED, MANUAL, DERIVADO).
 */

export type ProvenanceVariant = 'success' | 'info' | 'warning' | 'danger' | 'muted'

export interface ProvenanceMeta {
  /** Normalized token actually rendered. */
  token: string
  /** Short uppercase label shown in the badge. */
  label: string
  variant: ProvenanceVariant
  /** Tooltip / explanatory hint (Spanish, UI language). */
  hint: string
}

interface ProvenanceRule {
  label: string
  variant: ProvenanceVariant
  hint: string
  tokens: string[]
}

const RULES: ProvenanceRule[] = [
  // NOTE: NO_VERIFICADO must precede REAL — partial matching would otherwise
  // classify "unverified…" as REAL because it contains "verified".
  {
    label: 'NO_VERIFICADO',
    variant: 'danger',
    hint: 'Sin verificación — tratar con escepticismo',
    tokens: ['unverified', 'unknown', 'unconfirmed', 'advertised', 'estimated'],
  },
  {
    label: 'REAL',
    variant: 'success',
    hint: 'Dinero real verificado — cobrado/pagado o confirmado por la fuente',
    tokens: [
      'real',
      'verified',
      'confirmed',
      'paid',
      'exchange',
      'live',
      'approved',
      'connected',
      'active',
      'enabled',
      'online',
      'healthy',
    ],
  },
  {
    label: 'API',
    variant: 'success',
    hint: 'Datos reportados por la API del proveedor (no verificación manual)',
    tokens: ['api'],
  },
  {
    label: 'PAPER',
    variant: 'info',
    hint: 'Cuenta/operación paper — dinero ficticio, sin fondos reales',
    tokens: ['paper', 'paper_trading'],
  },
  {
    label: 'SIMULADO',
    variant: 'info',
    hint: 'Simulación/backtest — no representa resultados reales',
    tokens: ['simulado', 'simulated', 'simulation', 'backtest', 'dry_run', 'dry-run', 'mock'],
  },
  {
    label: 'PENDIENTE',
    variant: 'warning',
    hint: 'Aún no confirmado — puede no concretarse',
    tokens: [
      'pending',
      'waiting',
      'candidate',
      'draft',
      'discovered',
      'queued',
      'ready',
      'ready_to_deliver',
      'submitted',
      'verification',
      'delivered',
      'requires_manual_approval',
      'needs_access',
    ],
  },
  {
    label: 'IMPORTED',
    variant: 'info',
    hint: 'Importado desde un historial externo',
    tokens: ['imported'],
  },
  {
    label: 'MANUAL',
    variant: 'warning',
    hint: 'Ingresado a mano — no verificado por una fuente externa',
    tokens: ['manual'],
  },
  {
    label: 'DERIVADO',
    variant: 'warning',
    hint: 'Calculado a partir de otros datos — no es una medición directa',
    tokens: ['derived', 'computed', 'projected', 'forecast'],
  },
  {
    label: 'RECHAZADO',
    variant: 'danger',
    hint: 'Rechazado por la fuente o por el sistema',
    tokens: ['rejected', 'failed', 'expired', 'cancelled', 'canceled', 'disputed'],
  },
]

const FALLBACK: ProvenanceRule = {
  label: 'DESCONOCIDO',
  variant: 'muted',
  hint: 'Estado no reconocido por el etiquetador de procedencia',
  tokens: [],
}

/** Extract the most provenance-relevant field from a record, in priority order. */
const FIELD_PRIORITY = [
  'provenance_level',
  'provenance',
  'mode',
  // Money-truth lifecycle wins over workflow status: an opportunity can be
  // status=ready while payment_state=advertised — advertised is NEVER income.
  'payment_state',
  'payment_status',
  'status',
  'state',
  'verification',
  'verification_status',
  'reward_status',
  'readiness',
  'confidence',
] as const

function normalize(value: unknown): string {
  if (value === null || value === undefined) return ''
  if (typeof value === 'object') {
    const obj = value as Record<string, unknown>
    return normalize(obj.level ?? obj.state ?? obj.status ?? obj.mode ?? '')
  }
  return String(value).trim().toLowerCase().replace(/[\s-]+/g, '_')
}

/** Classify a raw status/token string into a provenance badge. */
export function classifyProvenance(raw: unknown): ProvenanceMeta {
  const token = normalize(raw)
  if (!token) return { token: 'none', ...FALLBACK, label: '—' }
  for (const rule of RULES) {
    if (rule.tokens.includes(token)) {
      return { token, label: rule.label, variant: rule.variant, hint: rule.hint }
    }
  }
  // Partial match: token containing a known keyword (e.g. "ready_to_deliver").
  for (const rule of RULES) {
    if (rule.tokens.some((t) => token.includes(t))) {
      return { token, label: rule.label, variant: rule.variant, hint: rule.hint }
    }
  }
  return { token, ...FALLBACK }
}

/** Pick the best provenance field from a record object. */
export function provenanceOf(record: Record<string, unknown> | null | undefined): ProvenanceMeta {
  if (!record) return { token: 'none', ...FALLBACK, label: '—' }
  for (const field of FIELD_PRIORITY) {
    const v = record[field]
    if (v !== undefined && v !== null && v !== '') return classifyProvenance(v)
  }
  return { token: 'none', ...FALLBACK, label: '—' }
}
