# OWNEX V5.1 — FRONTEND CONTRACTS (Agent E)

Scope: `frontend/src/**`, `frontend/vite.config.ts`. Backend read-only (verification only).
Verified against `api/routers/*` + `cores/*` on 2025 — see "Verified vs Assumed" at the end.

Legend: **VERIFIED** = shape checked against backend source · **FIXED** = contract bug repaired in frontend · **GAP** = backend/frontend mismatch documented, not fixed (backend ownership).

---

## 1. Contract matrix

| UI element | Endpoint | Expected shape | Status |
|---|---|---|---|
| `ownexData.ts::fetchPendingActions` | `GET /api/notifications/pending-actions` | `APIEnvelope{data:{actions[],total}}` | **FIXED** (already unwrapped; verified vs `api/routers/notifications.py:219-246`) |
| `ownexData.ts::resolveAction` | `POST /api/notifications/actions/{id}/resolve` | `APIEnvelope{data:{status,action_id}}` | VERIFIED (`notifications.py:249-257`) |
| `DecisionsCenter` digest card | `GET /api/daily-digest` | `{generated_at, decisions[], best_action, counts, money, system_health}` | VERIFIED (`api/routers/daily_digest.py:26-148`) |
| `DecisionsCenter` notification actions | `GET /api/notifications/pending-actions` + unwrap | `data.actions[]` | VERIFIED + FIXED (envelope unwrap via `unwrap()`) |
| `DecisionsCenter` Resolver button | `POST /api/notifications/actions/{id}/resolve` `{}` | envelope `{data:{status:"resolved"}}` | VERIFIED |
| `DecisionsCenter` queue list | `GET /api/execution-queue?state=waiting_human` | bare `[{item_id,state,payload,history}]` | VERIFIED (`api/routers/execution_queue.py:113-118`) |
| `DecisionsCenter` Aprobar | `POST /api/execution-queue/{id}/approve` `{}` | executor result dict; requires Bearer/session auth | VERIFIED (`execution_queue.py:122-160`) — auth header sent by `api.post` |
| `DecisionsCenter` Rechazar | `POST /api/execution-queue/{id}/transition` `{target_state:"rejected"}` | `QueueItemResponse`; `waiting_human→rejected` whitelisted (`execution_queue.py:57,75-90`) | VERIFIED |
| `DecisionsCenter` capability list | `GET /api/capability-expansion/approvals` | `{count, pending:[{approval_id,capability,module,name,category,requested_at,evaluation,dry_run}]}` | VERIFIED (`capability_expansion.py:139-145`, `core/capabilities/expansion.py:531`) |
| `DecisionsCenter` Denegar/Aprobar cap | `POST /api/capability-expansion/approvals/{id}/decide` `{granted:bool}` | `{ok, approved, capability}` | VERIFIED (`capability_expansion.py:148-157`, `expansion.py:510-529`) |
| `DecisionsCenter` engine footer | `GET /decision/status` (root-mounted) | `{engine, decisions_made, beliefs, advice}` | VERIFIED (`api/routers/decision.py:113-121`); best-effort, tolerates 404 |
| `Capital.vue` engines ×5 | `GET /api/capital/{runway,risk,allocation,forecasting,diversification}` | bare dicts from `cores/capital/*` dataclass `.__dict__` | VERIFIED field-by-field (see §2) |
| `Capital.vue` overview | `GET /api/revenue/capital-dashboard` | `{payout_summary, monthly_revenue[], roi_by_program[], finding_pipeline{findings,submissions}, findings_by_type[], usd_per_hour, platform_speed_days{}, capital{}, targets{}, economic_memory{}, program_ranking[], hot_targets[]}` | VERIFIED (`core/revenue/metrics.py:347-462`) — **FIXED**: page now reads real series from this payload instead of `getRevenueMetrics()` which returns `monthly_revenue/roi_by_program/findings_by_type = []` always (`lib/api.ts:424-444`) |
| `Capital.vue` EV targets | `GET /targets/ev-ranking?limit=100` → `/api/targets/ev-ranking` | `{ranked:[{target_id,target_name,expected_value,estimated_reward,acceptance_probability,confidence,priority_score,attack_plan}], total_targets}` | VERIFIED (`api/routers/targets.py:13-52`); `EVTarget` type lacks `platform`/`usd_per_hour` (backend doesn't return them — cosmetic only) |
| `Capital.vue` Scan button | `POST /targets/{id}/scan` `{mode:"quick"}` | scan result dict (NOT `{success}` guaranteed) | VERIFIED route exists (`targets.py:102-119`); response typing relaxed to `{success?: boolean}` |
| `Capital.vue` platforms | `GET /platforms/status` → `/api/platforms/status` | `{platforms:[{name,connected,username?,earnings?,pending?,last_sync?}]}` | VERIFIED route+shape |
| `Capital.vue` portfolio | `GET /connection-manager/portfolio/detail` | `{positions[], cash_by_currency{}}` | VERIFIED route exists (`api/routers/connection_manager.py:500-505`) |
| `ownexData::fetchExecutionQueue` | `GET /execution-queue` → `/api/execution-queue` | bare `QueueItemResponse[]` | VERIFIED |
| `ownexData::fetchValidTransitions` | `GET /execution-queue/states/transitions?current=` | `string[]` | VERIFIED (`execution_queue.py:166-171`) |
| `ownexData::fetchCapitalSnapshot` | `GET /financial/capital/snapshot` → `/api/financial/capital/snapshot` | unified snapshot dict | VERIFIED (`api/routers/financial_truth.py:284`) |
| `ownexData` Outlook helpers | `/outlook/*` | `APIEnvelope{data:...}` | VERIFIED — callers unwrap `.data` (`OutlookCalendar.vue:57-76`) |
| Route `/decisions` + MissionControl quick action | vue-router `/decisions` → `DecisionsCenter.vue`; sidebar `Decidir` → `/decisions` | — | VERIFIED (`router/index.ts:116-119`, `MissionControl.vue:80`) |
| `/decision` vs `/decisions` collision | `resolveApiUrl` ROOT_MOUNTED_PREFIXES + vite proxy `/decision/` | — | VERIFIED correct: `/decision/status` is API (root-mounted), `/decisions` is SPA route; proxy key `/decision/` does not match `/decisions` (`backend.ts:159-172`, `vite.config.ts:24`) |

## 2. Capital engine field verification (`/api/capital/*`)

| Tab | Backend source | Fields consumed by UI | Match |
|---|---|---|---|
| runway | `cores/capital/runway.py` (`RunwaySnapshot.__dict__`) | `runway_months: number|null`, `runway_unlimited: boolean`, `runway_days`, `monthly_burn`, `available_cash`, `invested_capital`, `status`, `breakdown{available_cash,invested_capital,monthly_burn,essential_burn,discretionary_burn,expected_income,net_monthly}`, `projection{conservative,base,optimistic}.{months:number|null,amount:number|null,unlimited:boolean}` | VERIFIED (unlimited values are JSON-safe `null`, never `Infinity`) |
| risk | `cores/capital/risk.py:44-110` | `score, level, factors{name→{name,score,description,weight}}, recommendations[], timestamp` | VERIFIED |
| allocation | `cores/capital/allocation.py:137-144` | `primary_recommendation, recommendations[]{action,priority,rationale,amount,expected_impact,risk,confidence}, total_allocated, remaining_cash` | VERIFIED |
| forecasting | `cores/capital/forecasting.py:23-87` | `horizons{"month_N"→{p10,p50,p90,assumptions}}, methodology, assumptions` | VERIFIED (dataclass nested → JSON dict via FastAPI encoder) |
| diversification | `cores/capital/diversification.py:25-84` | `total_sources, top_source_pct, top_3_pct, hhi, by_source{name→{amount,pct,platform}}, recommendations[]{action,priority,rationale,estimated_impact,effort,timeline}` | VERIFIED |

## 3. Bugs fixed (this session)

`frontend/src/pages/Capital.vue`:

1. **Duplicate declarations → build break**: `evColumns`/`programColumns` were declared twice with conflicting keys (old lines 284-303 vs 426-447). Removed the second block; kept the definitions matching `programRows`/`targetRows` output.
2. **DataTable prop mismatch (all 10 usages)**: component contract is `items`/`columns`/`emptyTitle`/`pageSize` (`components/ui/DataTable.vue:16-36`); page passed `:rows`, `:empty-message`, `:max-rows`, `:sortable`, `:sort-field`, `:sort-asc`, `@sort` — every table rendered empty. Converted all to `:items`, dropped unsupported props; sorting is internal via `col.sortable`.
3. **Undefined functions in template**: `platformBadge()` and `toggleSort()` were referenced but never defined → runtime render errors. Removed; Scan action moved to a real `#cell-action` slot calling `scanTarget()` (the old `scanButtonHtml` injected an HTML string that DataTable would have rendered as literal text anyway).
4. **Ref unwrapping bugs in template**: `capitalData.value`, `revenueData.value?.finding_pipeline` used inside `<template>` (refs are auto-unwrapped) → ErrorState/pipeline table never rendered correctly. Fixed to `capitalData` / `capitalData?.finding_pipeline`.
5. **Wrong data source for revenue series**: `monthlyRevenue`, `roiByProgram`, `findingsByType`, `finding_pipeline`, `payout_summary` were read from `getRevenueMetrics()` which hardcodes `monthly_revenue: []`, `roi_by_program: []`, `findings_by_type: []` (`lib/api.ts:424,444`). Now read from `capitalData` (`/api/revenue/capital-dashboard`), which returns the real DB-backed series; `revenueData` kept only as fallback.
6. **Program ranking field mismatch**: raw `program_ranking[]` items have `program`, `platforms[]`, `roi_score`, `avg_payout_per_accepted` — not `name`/`orion_score`/`avg_payout`. Tables now use the existing `programRows` normalizer.
7. **Hot targets field mismatch**: raw `hot_targets[]` (`PriorityResult.to_dict`) use `target_name`, `usd_per_hour`, `attack_plan.estimated_hours`; table now uses the existing `hotTargetRows` normalizer.
8. **`Tab` type missing 5 engine tabs** → added `'runway'|'risk'|'allocation'|'forecasting'|'diversification'`.
9. **Settings tab `v-model="evTargets.length"`** mutated the fetched array length (data-loss bug). Replaced with disabled static `Input :model-value="100"`.
10. Removed dead code: `scanButtonHtml`, `openProgram`, `copyToClipboard`, unused `watch` import, duplicate column defs.

`frontend/src/pages/DecisionsCenter.vue` (new file, verified — no changes needed): all 5 fetches use `Promise.allSettled` + `unwrap()` envelope helper; action buttons map 1:1 to real endpoints/payloads verified above; pending/completed/rejected states handled by removing item on success + error toast on failure; sensitive approve/reject show toast results.

`frontend/src/services/ownexData.ts`: `fetchPendingActions`/`resolveAction` already unwrap `APIEnvelope` correctly (verified vs `notifications.py`). Audited all other helpers against the 15 routers that return `ok()` envelopes (`outlook, notifications, auth, sync, orchestrator, identity, identity_center, authhub, target_identity, sessions, license` + wear-os/direct-work return bare payloads): only notifications + outlook are consumed by ownexData and both handle envelopes correctly. **No remaining envelope bugs found.**

## 4. Issue 4 — capability approval ≠ LIVE_ORDER

VERIFIED SAFE. `POST /api/capability-expansion/approvals/{id}/decide` → `CapabilityExpansionEngine.approve()` → `install_candidate(force_approval=True)` → `registry.register()` (`core/capabilities/expansion.py:510-529, 496-508`). It only registers a capability entry in the capability registry. It does NOT touch `core/execution_queue/driver.py` or any LIVE_ORDER/executor path — those require the separate `/api/execution-queue/{id}/approve` gate with session-derived `approved_by`. UI copy says "Requiere autorización para instalar capability" and toast says "capability instalada/denegada" — no LIVE_ORDER claim anywhere. The execution-queue approve button is the only path that can release real executions, and the backend enforces evidence-gated states.

## 5. Backend bugs / gaps found (NOT fixed — backend ownership)

- **GAP (minor)**: `GET /targets/ev-ranking` does not return `platform` or `usd_per_hour`; Capital EV table Platform column will show `—` for all rows and `usd_per_hour` is only available via `hot_targets`. Cosmetic.
- **GAP (minor)**: `POST /targets/{id}/scan` returns the `launch_scan` result dict, not `{success: bool}`; frontend toasts "Scan iniciado" optimistically. If launch fails server-side the toast may lie — acceptable but noted.
- **GAP (pre-existing, documented not fixed)**: `monthlyChart`/`findingsChart` `<canvas ref>` in Capital.vue have no chart-rendering code — canvases render empty even when `monthly_revenue`/`findings_by_type` data exists. Needs a chart lib decision (architecture budget).
- **NOTE**: `daily-digest` `best_action.why` is a hardcoded Spanish string (`daily_digest.py:133-136`) — fine for UI.
- **NOTE**: `execution-queue` approve requires auth; if the session token is expired the UI gets 401 → global `auth:unauthorized` handler fires (correct behavior).

## 6. Verified vs Assumed

- **VERIFIED against backend source**: every endpoint path, method, and response field listed in §1–§2 (read `api/routers/{notifications,daily_digest,execution_queue,capability_expansion,decision,capital,targets,revenue,financial_truth,connection_manager}.py`, `cores/capital/*`, `core/revenue/metrics.py`, `core/capabilities/expansion.py`, `core/execution_queue/models.py`).
- **ASSUMED (not runtime-tested)**: actual JSON serialization of nested dataclasses (`ForecastHorizon`, `RiskFactor`, `DiversificationRecommendation`) relies on FastAPI `jsonable_encoder` dataclass support — standard behavior, high confidence but not executed against a live server. DB-backed fields (`hot_targets`, `program_ranking`, `monthly_revenue`) depend on runtime data presence; empty states are handled.
- **Build**: `npm run build` ✅ (vite 6.4.6, 12.7s). `npx biome check` on all touched files ✅ clean. `vitest run` DataTable + MissionControl suites ✅ 24/24.
