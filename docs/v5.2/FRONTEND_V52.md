# OWNEX V5.2 — FRONTEND (Agent 7): Command Center integration

Scope: `frontend/src/**` only. No backend edits. All endpoints verified against
`api/routers/*.py` + `api/main.py` mounts + `cores/*` on this branch.

## 1. Endpoint → UI mapping (verified)

| UI element | Endpoint (resolved) | Shape consumed | Status |
|---|---|---|---|
| DecisionsCenter digest card/list | `GET /api/daily-digest` | `{decisions[], best_action, counts, generated_at}` | VERIFIED (`api/routers/daily_digest.py`) |
| DecisionsCenter notification actions | `GET /api/notifications/pending-actions` → `data.actions[]` | envelope unwrap | VERIFIED (`notifications.py:219-246`) |
| DecisionsCenter Resolver | `POST /api/notifications/actions/{id}/resolve` | `{status, action_id}` | VERIFIED |
| DecisionsCenter execution queue | `GET /api/execution-queue?state=waiting_human` | bare `QueueItemResponse[]` | VERIFIED |
| DecisionsCenter Aprobar/Rechazar | `POST /api/execution-queue/{id}/approve` · `…/transition {target_state:'rejected'}` | executor result / QueueItem | VERIFIED — **única vía que libera ejecución real** (copy aclarado en UI) |
| DecisionsCenter capabilities | `GET /api/capability-expansion/approvals` + `POST …/decide {granted}` | `{pending[]}` / `{ok, approved}` | VERIFIED — copy ahora aclara: **aprobar capability ≠ autorizar órdenes live** |
| DecisionsCenter engine footer | `GET /decision/status` (root-mounted) | `{decisions_made, beliefs, advice}` | VERIFIED, best-effort |
| Capital overview KPIs/charts/tables | `GET /api/revenue/capital-dashboard` | `payout_summary, monthly_revenue[], finding_pipeline, hot_targets[], program_ranking[], platform_speed_days, usd_per_hour, …` | VERIFIED (`core/revenue/metrics.py`) |
| Capital EV targets + Scan | `GET /targets/ev-ranking?limit=100` · `POST /targets/{id}/scan` | `{ranked[]}` / scan result | VERIFIED (gap preexistente: sin `platform`/`usd_per_hour`) |
| Capital engines ×5 | `GET /api/capital/{runway,risk,allocation,forecasting,diversification}` | dataclass `.__dict__` | VERIFIED (V5.1 §2) |
| **Capital Veracidad del dinero (NEW)** | `GET /api/financial/state/summary` | `{verified,pending,withdrawn,estimated,manual,disputed,real,effective,total,sync_health,entry_count}` | VERIFIED (`financial_truth.py:78-95`) |
| Capital platforms/portfolio | `GET /platforms/status` · `GET /connection-manager/portfolio/detail` | `{platforms[]}` / `{positions[],cash_by_currency{}}` | VERIFIED |
| Trading status metrics | `GET /investment/status` → `/api/investment/status` | `{status{…}, provenance_level, provenance_trades}` | VERIFIED (`investment.py:225-237`) |
| **Trading mode badge (NEW)** | `GET /api/trading/copy/status` | `{mode: real\|dry_run\|paper_trading, emergency_stop, equity_usd, …}` | VERIFIED (`trading.py:146`, `copy_trading.py:334`) |
| Trading backtest | `POST /investment/backtest` | result dict; UI lo etiqueta **SIMULADO** | VERIFIED |
| InvestmentHub KPIs/actions | `/investment/{status,metrics,allocation,exposure,events,strategies,…}` | envelopes `{success,…}` | VERIFIED; provenance badge agregado |
| IncomeHome plan/realized/capital | `/applications/income-plan`, `/payment-tracker`, `/revenue/summary`, `/financial/capital/snapshot` | verified V5.1 | VERIFIED |
| **IncomeHome live opportunities (NEW)** | `GET /api/discovery/live/opportunities?limit=6` + `GET /api/discovery/live/stats` | `{opportunities[]}` items `{id,platform,title,reward,status,fetched_at,evidence_url,…}` | VERIFIED (`discovery.py:398-415`, `live_pipeline.py:399-425`) |

## 2. Provenance labels implemented

New shared mechanism:

- `frontend/src/lib/provenance.ts` — token → `{label, variant, hint}` mapeando
  los enums reales del backend (`ProvenanceLevel`: EXCHANGE/API/IMPORTED/MANUAL/
  DERIVED/UNKNOWN; `TradingMode`: real/dry_run/paper_trading; buckets de
  financial_truth; estados de live opportunities). Tokens desconocidos se
  muestran verbatim con variant `default` — nunca se "promociona" un nivel.
- `frontend/src/components/ui/ProvenanceBadge.vue` — badge sobre `Badge.vue`;
  acepta `token` (backend) o `label`+`variant` explícitos.

Labels visibles: **REAL · API · IMPORTED · MANUAL · DERIVADO · PENDIENTE ·
ESTIMADO · PROYECCIÓN · SIMULADO · PAPER · ANUNCIADO · DESCONOCIDO** (+ tokens
crudos del backend como fallback).

Dónde se aplicó:

| Vista | Label | Fuente del dato |
|---|---|---|
| Capital › overview | Leyenda de procedencia + tarjeta "Veracidad del dinero" (6 buckets con badge cada uno) | `/api/financial/state/summary` |
| Capital › Hot Targets / EV tab / Forecasting | ESTIMADO / PROYECCIÓN | modelo EV, Monte Carlo |
| IncomeHome › "Ingreso potencial" | ESTIMADO | income_command_center |
| IncomeHome › "Oportunidades live" (NEW) | ESTIMADO + reward rotulado "anunciado" + status real (`discovered/ready/paid/…`) | `/api/discovery/live/*` |
| IncomeHome › Cobrado / Pendiente | REAL / PENDIENTE | `/payment-tracker` + `/revenue/summary` |
| Trading | badge `mode` (PAPER/DRY RUN→SIMULADO/LIVE) + `provenance_level` (MANUAL/EXCHANGE/…) + N trades + EMERGENCY STOP | `/api/trading/copy/status` + `/api/investment/status` |
| Trading › Backtest | SIMULADO | definición del endpoint |
| InvestmentHub header | `provenance_level` + trades count | `/api/investment/status` |
| DecisionsCenter | copy de seguridad: cola = única vía de ejecución real; capability approve = solo registro | verified en V5.1 §4, reafirmado en UI |

## 3. Bugs / gaps encontrados

**Arreglados (frontend):**

1. `IncomeHome.vue` usaba `<Card>` y `<Badge>` sin importarlos — Vue los
   renderizaba como elementos nativos sin estilos (14 usos). Agregados imports
   de `components/ui/Card.vue` y `Badge.vue`.
2. `DecisionsCenter.vue`: si TODAS las fuentes fallaban, la UI mostraba
   "Sin decisiones pendientes" (empty state mentiroso). Ahora trackea
   `failedSources` y muestra banner "Datos parciales / No se pudieron cargar"
   con la lista de fuentes caídas; el empty state solo aparece con las 4
   fuentes OK. `DigestDecision.why` agregado al tipo (el template ya lo leía).
3. `Trading.vue`: fallo de `/investment/status` era silencioso → ahora muestra
   `statusError` visible.

**Gaps de backend (NO fixeados — ownership backend / coordinador):**

- **GAP-1 (alto, documentado)**: `api/routers/agent_bounties_dashboard.py`
  define `APIRouter(prefix="/agent-bounties")` pero **no está montado** en
  `api/main.py` (verificado: ningún `include_router` lo referencia). Los
  endpoints `/agent-bounties/{status,opportunities,daily-brief,sources}` dan
  404 en runtime. El mandato pedía "agent bounties dashboard data" para el
  flujo income — se usó `/api/discovery/live/*` (montado, con provenance real)
  como sustituto honesto. **Acción coordinador**: montar el router o eliminarlo.
- **GAP-2 (conocido V5.1)**: `GET /targets/ev-ranking` no devuelve `platform`
  ni `usd_per_hour`; `/api/capital/*` y `capital-dashboard` no devuelven un
  campo `provenance`/`mode` propio — la UI etiqueta por fuente de endpoint
  (legítimo), pero si el backend quiere provenance por campo debe agregarlo.
- **GAP-3**: `/api/revenue-multiplier/status|metrics|events` existe y expone
  `mode` (ExecutionMode) pero ninguna página del Command Center lo consume —
  candidato para un badge "MAX REVENUE mode" en Capital/Income si el
  coordinador lo considera.
- **GAP-4**: `POST /targets/{id}/scan` devuelve el dict de `launch_scan`, no
  `{success}` — el toast "Scan iniciado" es optimista (preexistente).
- **GAP-5**: `IncomeHome` ya separa realizado vs esperado, pero
  `/applications/income-plan` (`income_command_center`) no trae campo de
  provenance — se etiqueta ESTIMADO por contrato del plan, no por campo.

## 4. Tests

```
npx vitest run        → 25 files, 242 tests — ALL PASS
npm run build         → vite 6.4.6, built in ~17s — OK
npx biome check (touched files) → clean
```

Nuevos tests:

- `src/__tests__/provenance.test.ts` — 7 tests del mapa de tokens (incl.
  fallback honesto para tokens desconocidos).
- `src/pages/__tests__/DecisionsCenter.test.ts` — 5 tests: render de las 4
  fuentes, approve→endpoint real, capability decide→`{granted:false}`, empty
  state solo con fuentes OK, banner parcial cuando fallan fuentes.
- `src/pages/__tests__/Trading.test.ts` — 4 tests: badges PAPER/MANUAL/42
  trades, dry_run→SIMULADO, backtest SIMULADO, error state visible.

## 5. Lo que NO se hizo (a propósito)

- No se creó un segundo frontend ni stores nuevos; todo reusa `api`,
  `ownexData.ts`, `Badge`/`Card`/`DataTable` existentes.
- No se inventaron campos: donde el backend no declara provenance se etiqueta
  por fuente de endpoint y se documenta el gap arriba.
- No se tocó `agent_bounties_dashboard` (router desmontado = endpoints muertos).
- `monthlyChart`/`findingsChart` canvases en Capital siguen vacíos (gap
  preexistente V5.1 §5 — requiere decisión de chart lib).
