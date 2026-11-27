# OWNEX V6.1 — Phase-2 / LANE D: Frontend Rebirth Progress

**App:** `frontend-next/` — standalone Vite + Vue 3 + TypeScript + Tailwind v4.
**Status:** FIRST FUNCTIONAL VERSION — build ✅, typecheck ✅, 14 vitest tests ✅, live-backend smoke ✅.
**Old frontend `frontend/`:** untouched (frozen).

## How to run

```bash
cd frontend-next
pnpm install        # pnpm 12 (npm 9.x hits an arborist 'edgesOut' bug in this env)
pnpm run dev        # http://localhost:5174 — proxies /api, /direct-work, /mobile → 127.0.0.1:8000
pnpm run build      # → dist/
pnpm test           # vitest (tests/)
pnpm run typecheck  # vue-tsc --noEmit
```

Requires backend on `:8000` (`python run.py` / `start_backend.sh`).

## Architecture

| Piece | File | Notes |
|---|---|---|
| API client | `src/lib/api.ts` | `/api/*` → Bearer + `{version,data|error}` envelope unwrap; root-mounted (`/direct-work`, `/mobile`) → no prefix, no auth header (matches `AUDIT_CONTRACTS.md` §0). 401 → clears token + notifies auth store. Network fail → `ApiError(kind:'network')` → "disconnected" UI state. |
| Device auth | `src/lib/api.ts` + `src/stores/auth.ts` + `src/views/LoginView.vue` | `POST /api/auth/login {device_id, device_info}` → token in `localStorage('ownex-next-token')`; device id editable, persisted in `ownex-next-device-id`. Route guard redirects to `/login`. |
| Data fetching | `src/lib/useEndpoint.ts` | path/params accept getters (reactive filters); status machine `idle/loading/ready/empty/error/disconnected` + `reload()`. |
| Provenance | `src/lib/provenance.ts` + `components/ui/ProvenanceBadge.vue` | Canonical badges **REAL / PAPER / SIMULADO / PENDIENTE / NO_VERIFICADO** (+API/IMPORTED/MANUAL/DERIVADO/RECHAZADO/DESCONOCIDO). `payment_state` outranks `status` — advertised reward never renders as REAL. `unverified` cannot substring-match into REAL. |
| Generic renderer | `components/ui/ObjectView.vue` | Recursive JSON → key/value grid; status-ish fields auto-get provenance badges. Every panel shows the real endpoint it consumed. |
| States | `components/ui/DataState.vue` + `Panel.vue` | loading spinner / empty message / error+retry / **disconnected+retry** on every data view. |

## Screens (6 views + login)

| Route | View | Endpoints consumed (all verified live) |
|---|---|---|
| `/login` | LoginView | `POST /api/auth/login` |
| `/` | CommandCenterView | `GET /api/system/status`, `/api/system/health`, `/api/overview`, `/api/revenue/summary`, `/api/human-actions`, `/api/alerts/active`, `GET /api/health` (shell liveness dot) |
| `/income` | IncomeEngineView | WorkBank tab: `GET /direct-work/workbank`, `GET /direct-work/deliver/pending`. Live tab: `GET /api/discovery/live/opportunities` (+`status`/`platform` filters), `GET /api/discovery/live/stats`, `POST /api/discovery/live/scan` (real fetchers). Store tab: `GET /api/opportunities` (search/sort). |
| `/opportunities/:kind/:id` | OpportunityDetailView | kind=`workbank` → `GET /direct-work/workbank/{id}` + `GET /api/guided-earning/workbank/{id}/{workspace,progress}`; kind=`live` → `GET /api/discovery/live/opportunities` (list-find, no single-item route exists); kind=`store` → `GET /api/targets/{id}` + `/summary`. |
| `/execution` | ExecutionPrepView | `GET /api/execution-queue` (+state filter), `GET /api/execution-queue/{id}`, `POST /api/execution-queue/{id}/transition` (backend rejects evidence-gated states), `GET /api/execution-queue/states/transitions` (state machine), `GET /api/execution/tracker/recent`, `POST /direct-work/workbank/{id}/deliver/prepare`. |
| `/approvals` | ApprovalsView | `GET /api/human-actions` (read-only doc queue, by_state counts), `GET /mobile/pending-approvals`, `GET /mobile/approvals/count`, `POST /mobile/approve/{id}`, `POST /mobile/reject/{id}?rejection_reason=` (real mutations). |
| `/integrations` | IntegrationsView | `GET /api/connection-manager/accounts` (+state filter), `GET /api/connection-manager/accounts/{provider}/status` (session_health drill-down), `POST /api/connection-manager/accounts/{provider}/sync`, `GET /api/platforms/status`. No secrets rendered — API never returns them. |

## Verified vs stub

**VERIFIED against live backend (:8000, 2026-11-26):**
- Login flow end-to-end through Vite proxy → real JWT returned, stored, sent as Bearer.
- All panel endpoints above returned 200 with real payloads (e.g. `/api/system/status` = DEGRADED, 22 human actions, execution queue had `deliv-1` submitted, 48 workbank items / 42 ready_to_deliver).
- `pnpm run build` ✅ · `vue-tsc --noEmit` ✅ · `vitest` 14/14 ✅ (envelope unwrap, path resolution, provenance rules incl. unverified≠REAL, Bearer-on-/api-only, 401→logout, network→disconnected).

**NOT verified / known gaps:**
- No browser/E2E run (no Playwright suite yet) — UI verified by build + typecheck + live API smoke only.
- Live-opportunity detail uses list-find (`limit=1000`) because backend has no `GET /api/discovery/live/opportunities/{id}`.
- `/mobile/*` approvals are root-mounted = **unauthenticated** backend namespace (AUDIT_CONTRACTS §6 security note). Frontend works; backend should re-mount under `/api`.
- Execution-queue `POST /{id}/approve` exists but not wired (needs human-approval UX decision).
- No WebSocket/SSE (`/api/ws`, `/api/agents/events/stream`) yet — polling only.
- `/api/opportunities` "store" items are scored targets; detail links to `/api/targets/{id}` — the scored-ROI fields themselves have no single-item endpoint.
- Guided-earning step completion (`POST .../steps/{step}/complete`) endpoint exists but no step checklist UI yet.

## Endpoint coverage vs contract §5

Consumed: auth login/logout-adjacent, system status/health, overview, revenue summary, human-actions, alerts/active, opportunities, discovery live (opportunities/stats/scan), targets (+summary), execution-queue (list/get/transition/states/transitions), execution tracker, guided-earning workspace/progress, direct-work workbank + deliver/pending + deliver/prepare, mobile approvals (pending/count/approve/reject), connection-manager accounts (+status/sync), platforms/status.

Deliberately not consumed (per contract exclusions or out of scope): `/api/financial-truth/*`, `/api/mobile/*` under `/api` (dead anyway), aegis/odyssey/atlas, version-backup, root-mounted finance/career/zero-barrier suites, bank-payout Plaid flow, investment suite, reports suite.
