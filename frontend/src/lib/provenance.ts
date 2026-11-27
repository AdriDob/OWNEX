/**
 * OWNEX V5.2 — Provenance labeling (frontend).
 *
 * Single source of truth for how the UI labels WHERE a number came from.
 * Tokens mirror real backend fields — nothing here invents data:
 *
 *  - /api/investment/status → provenance_level: EXCHANGE|API|IMPORTED|MANUAL|DERIVED|UNKNOWN
 *  - /api/trading/copy/status → mode: real|dry_run|paper_trading
 *  - /api/financial/state/summary → verified|pending|estimated|manual|disputed|...
 *  - /api/discovery/live/opportunities → status: discovered|ready|...|paid
 *    (reward is ADVERTISED — never income; see cores/opportunity/live_pipeline.py)
 *  - Backtests are simulations by definition.
 */

export type ProvenanceVariant =
  | 'default'
  | 'destructive'
  | 'warning'
  | 'success'
  | 'info'
  | 'outline'
  | 'gold'
  | 'active'
  | 'scanning'
  | 'critical'
  | 'offline'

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
  {
    label: 'REAL',
    variant: 'success',
    hint: 'Dinero real verificado — cobrado/pagado o confirmado por la fuente',
    tokens: ['real', 'verified', 'confirmed', 'paid', 'exchange'],
  },
  {
    label: 'API',
    variant: 'success',
    hint: 'Datos reportados por la API del proveedor (no verificación manual)',
    tokens: ['api'],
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
    tokens: ['derived', 'computed'],
  },
  {
    label: 'PENDIENTE',
    variant: 'warning',
    hint: 'Aún no confirmado — puede no concretarse',
    tokens: ['pending', 'waiting'],
  },
  {
    label: 'ESTIMADO',
    variant: 'warning',
    hint: 'Estimación de modelo — no es un resultado real',
    tokens: ['estimated', 'estimate', 'projected', 'forecast', 'ev', 'expected'],
  },
  {
    label: 'PROYECCIÓN',
    variant: 'info',
    hint: 'Proyección futura (P10/P50/P90 u horizontes) — escenario, no hecho',
    tokens: ['projection', 'forecasting', 'monte_carlo'],
  },
  {
    label: 'SIMULADO',
    variant: 'info',
    hint: 'Generado por simulación/backtest — no movió dinero real',
    tokens: ['simulated', 'simulation', 'backtest', 'dry_run'],
  },
  {
    label: 'PAPER',
    variant: 'info',
    hint: 'Paper trading — wallet/posiciones simuladas',
    tokens: ['paper', 'paper_trading'],
  },
  {
    label: 'ANUNCIADO',
    variant: 'default',
    hint: 'Reward anunciado por la fuente — no es ingreso confirmado',
    tokens: ['advertised', 'announced'],
  },
  {
    label: 'DESCONOCIDO',
    variant: 'default',
    hint: 'El backend no declaró la procedencia de este dato',
    tokens: ['unknown', ''],
  },
]

const BY_TOKEN = new Map<string, ProvenanceRule>()
for (const rule of RULES) {
  for (const t of rule.tokens) BY_TOKEN.set(t, rule)
}

/** Normalize a raw backend token (enum value, mode, status) to lowercase. */
export function normalizeProvenanceToken(raw?: string | null): string {
  return String(raw ?? '').trim().toLowerCase().replace(/[\s-]+/g, '_')
}

/**
 * Resolve a provenance token to display metadata.
 * Unknown tokens fall back to DESCONOCIDO — never guess a stronger label.
 */
export function provenanceMeta(raw?: string | null): ProvenanceMeta {
  const token = normalizeProvenanceToken(raw)
  const rule = BY_TOKEN.get(token)
  if (rule) {
    return { token, label: rule.label, variant: rule.variant, hint: rule.hint }
  }
  // Preserve recognizable backend enums verbatim (e.g. ProvenanceLevel values
  // that were already mapped above); anything else renders as-is, muted.
  const upper = String(raw ?? '').trim().toUpperCase()
  if (upper) {
    return {
      token,
      label: upper,
      variant: 'default',
      hint: 'Procedencia declarada por el backend sin etiqueta conocida',
    }
  }
  return { token: 'unknown', label: 'DESCONOCIDO', variant: 'default', hint: BY_TOKEN.get('unknown')!.hint }
}

/** Investment /api/investment/status provenance_level → badge token. */
export function investmentProvenanceToken(level?: string | null): string {
  return normalizeProvenanceToken(level) || 'unknown'
}

/** /api/trading/copy/status mode → badge token (real|dry_run|paper_trading). */
export function tradingModeToken(mode?: string | null): string {
  const m = normalizeProvenanceToken(mode)
  if (m === 'real') return 'real'
  if (m === 'paper_trading') return 'paper'
  if (m === 'dry_run') return 'simulated'
  return m || 'unknown'
}
