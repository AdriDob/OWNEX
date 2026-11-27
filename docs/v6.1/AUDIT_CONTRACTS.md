# OWNEX V6.1 — Phase-1 Audit: Frontend ↔ Backend Contract Map

**Scope:** `/home/adriel/projects/Rastro` — current Vue 3 frontend (`frontend/src`) vs FastAPI backend (`api/main.py` + `api/routers/*` + `cores/api/routers`).
**Method:** backend routes enumerated by importing `api.main:app` and expanding the lazy `_IncludedRouter` objects (this FastAPI version mounts routers lazily — `app.routes` shows 175 top-level entries that expand to **1,513 routes**, of which **1,299 are `/api/*`** and ~214 are root-mounted without `/api`). Frontend calls extracted statically from all `.ts`/`.vue` under `frontend/src` (643 `api.*`/`fetch`/WS call sites + 11 `axios` call sites) and matched against backend routes with `{param}`/`${expr}` normalization.

**Result headline:** ~566 frontend call sites resolve to a real backend route; **~40 call sites are verified dead (404)**; 1 real method mismatch; the rest are dynamic-template calls verified by inspection.

---

## 0. Transport & prefix rules (critical for the rebuild)

| Layer | File:line | Rule |
|---|---|---|
| API base | `frontend/src/lib/backend.ts:143-146` | `getApiBase()` → `/api` (web) or `http://127.0.0.1:{port}/api` (Tauri, port discovered 8000–8099) |
| Path resolution | `frontend/src/lib/backend.ts:159-173` | `resolveApiUrl()`: strips a leading `/api`, then re-adds `/api` — **except** `ROOT_MOUNTED_PREFIXES = ['/direct-work','/mobile','/wear-os','/decision']` which are sent to the host root. |
| Vite dev proxy | `frontend/vite.config.ts:14-25` | Proxies `/api`, `/direct-work`, `/mobile`, `/wear-os`, `/decision/` → `127.0.0.1:8000`. **No proxy for `/finance`, `/career`, `/zero-barrier`, `/revenue-timeline`, `/result-based`, `/version-backup`, `/enhanced-personalization`, `/remote`, `/oar`, `/devin`, `/life-management`, `/productivity`, `/supabase`, `/fiverr`, `/onboarding`, `/opensource`.** |
| Auth middleware | `api/middleware/auth_middleware.py:34-83` | JWT (`Authorization: Bearer` or `ownex-session` cookie) required **only for paths starting `/api/`**. Public: `/api/health`, `/api/version`, `/api/system/health`, `/api/auth/*`, `/api/license/*`. **Every root-mounted router (`/finance/*`, `/mobile/*`, `/wear-os/*`, `/direct-work/*`, `/career/*`, `/zero-barrier/*`, `/revenue-timeline/*`, `/result-based/*`, `/version-backup/*`, `/enhanced-personalization/*`, `/remote/*`, `/oar/*`, `/devin/*`, `/life-management/*`, `/productivity/*`, `/supabase/*`, `/fiverr/*`, `/onboarding/*`, `/opensource/*`, `/decision/*`) bypasses authentication entirely** (line 49-50). WebSockets exempt; auth via `?token=` query param. |
| SPA fallback | `api/main.py:816-834` | `/{full_path:path}` catch-all serves `frontend/dist`; explicitly 404s `api/`, `direct-work/`, `mobile/`, `wear-os/`, `decision/` prefixes. |

**Consequence for the rebuild:** the backend exposes two disjoint namespaces. `/api/*` = authenticated, CSRF-protected, rate-limited. Root-mounted = unauthenticated. The new frontend must pick ONE convention; today `resolveApiUrl` only whitelists 4 of ~20 root-mounted namespaces, which is the root cause of most dead calls below.

---

## 1. Frontend-called endpoints → backend status

Legend: **OK** = route+method exist · **DEAD** = verified 404 · **405** = path exists, method doesn't · **UNVERIFIED** = dynamic template, inspected manually · **WS** = socket/SSE.

### 1a. Verified DEAD calls (404 at runtime)

| Frontend call (method, path) | Call site | Backend reality |
|---|---|---|
| GET `/api/sources/outlier` | `pages/IncomeHome.vue:241` | No `/api/sources/*` router exists. Closest: `/api/discovery/sources/*`, `/api/intel/sources`. Dead. |
| GET `/api/sources/mindrift` | `pages/IncomeHome.vue:258` | Same — dead. (Code comment at :252 even admits "el backend NO expone /sources/mindrift".) |
| GET `/api/sources/remoexperts` | `pages/IncomeHome.vue:267` | Dead. |
| GET `/api/sources/oneforma` | `pages/IncomeHome.vue:280` | Dead. |
| GET `/api/sources/hackerone` | `pages/IncomeHome.vue:294` | Dead. |
| GET `/api/sources/bugcrowd` | `pages/IncomeHome.vue:306` | Dead. |
| GET `/api/sources/intigriti` | `pages/IncomeHome.vue:318` | Dead. |
| GET `/api/mobile/pending-approvals` | `pages/MobileCompanion.vue:688` | Backend route is `GET /mobile/pending-approvals` (root, no `/api`). Frontend hardcodes `/api/mobile/...` → 404. |
| POST `/api/mobile/approve/{id}` | `pages/MobileCompanion.vue:701` | Same — backend `POST /mobile/approve/{approval_id}`. Dead. |
| POST `/api/mobile/reject/{id}` | `pages/MobileCompanion.vue:717` | Same — backend `POST /mobile/reject/{approval_id}`. Dead. |
| WS `/api/mobile/ws/approvals` | `pages/MobileCompanion.vue:732` | Backend WS is `/mobile/ws/approvals`. Dead socket. |
| GET `/api/mobile/status` | `composables/useCompanion.ts:10` | Backend `GET /mobile/status`. Dead. |
| GET `/api/confidence/audit` | `pages/ConfidenceDashboard.vue:42` | Only `GET /api/system/confidence[/{type}/{id}]` exists. Dead. |
| POST `/api/connections/sync-all` | `pages/Connections.vue:233` | `connections` router exposes only platforms/payout-accounts/withdrawals/payout-recommendations. Dead. |
| POST `/api/connections/sync/{provider}` | `pages/Connections.vue:246` | Dead. (Real equivalent: `POST /api/connection-manager/accounts/{provider}/sync`.) |
| GET `/api/financial-truth/sync-assets` | `components/dashboard/InvestmentCommandPanel.vue:80` | Real namespace is `/api/financial/*` (`financial_truth.py:40` prefix `/api/financial`). Dead. |
| GET `/api/investment/proposals` | `components/dashboard/InvestmentCommandPanel.vue:91` | No such route under `/api/investment/*`. Dead. |
| POST `/api/investment/execute/{id}` | `components/dashboard/InvestmentCommandPanel.vue:100` | Dead. |
| GET `/api/financial-truth/balance` | `components/dashboard/FinancialRealityWidget.vue:82` | Dead (should be `/api/financial/*`). |
| GET `/api/financial-truth/pipeline` | `components/dashboard/FinancialRealityWidget.vue:83` | Dead. |
| POST `/api/financial-truth/payment/{id}/confirm` | `components/dashboard/FinancialRealityWidget.vue:93` | Dead. |
| GET `/api/mission/status` | `components/ui/StatusBar.vue:25` | `api/routers/mission.py` exposes only `GET /health` at root; no `/api/mission/*`. Dead. |
| GET `/api/aegis/targets` (+`?limit`, `/active`) | `apps/aegis/SettingsAegis.vue:17,32`, `apps/aegis/DashboardAegis.vue:43,45` | No aegis router mounted. Dead (5 calls). |
| GET `/api/aegis/findings` (+`?limit`, `/open`) | `apps/aegis/DashboardAegis.vue:44,46` | Dead. |
| GET `/api/aegis/scans/today` | `apps/aegis/DashboardAegis.vue:47` | Dead. |
| GET `/api/atlas/health` | `apps/atlas/SettingsAtlas.vue:50` | `/api/atlas/*` exists (opportunities/platforms/sync) but no `/health`. Dead. |
| GET `/api/odyssey/analytics/{summary,roi,performance}` | `apps/odyssey/DashboardOdyssey.vue:54-56` | No odyssey router. Dead (3 calls). |
| GET `/api/source-intel` | `apps/odyssey/DashboardOdyssey.vue:75` | Real route is `POST /direct-work/source-intel`. Dead. |
| GET `/api/assets/branding/themes/{id}.json` | `composables/useThemeEngine.ts:101` | No static-asset route under `/api/`; SPA fallback 404s `api/*`. Dead theme loader. |
| GET `/api/result-based/first-day` | `composables/useFirstDayGuide.ts:9` | Backend mounts `/result-based/*` at root; `result-based` is NOT in `ROOT_MOUNTED_PREFIXES` → resolved to `/api/result-based/*` → 404. Dead. |
| POST `/api/result-based/first-day/step` | `composables/useFirstDayGuide.ts:19` | Same. Dead. |
| GET `/api/system/readiness` | `startup/composables/usePreloadData.ts:45` | No such route (`/api/system/*` has health/status/state/…). Dead. |
| GET `/api/dashboard/summary` | `startup/composables/usePreloadData.ts:46` | Closest: `/api/project-dashboard/summary`, `/api/overview`. Dead. |
| POST `/api/auth/internal/sessions/validate` | `stores/auth.ts:72` | No `auth/internal` routes. Dead. |
| GET `/api/career/status` | `services/ownexData.ts:1714` | Backend `GET /career/status` is root-mounted; called via `api.get('/api/career/status')` → 404. Dead. |
| GET `/api/zero-barrier/stats` | `services/ownexData.ts:1723` | Backend `GET /zero-barrier/stats` root-mounted → 404. Dead. |
| POST `/api/revenue-timeline/calculate` | `services/ownexData.ts:1733` | Backend `POST /revenue-timeline/calculate` root-mounted → 404. Dead. |
| GET `/api/files/list` | `services/controlPanel.ts:206` | Files router has `/api/files/browse`, `/search`, `/read`, `/info` — no `/list`. Dead. |
| GET `/api/setup/enhanced-personalization/steps` | `pages/EnhancedPersonalizationWizard.vue:164` (axios) | Backend mounts `/enhanced-personalization/*` at **root** and `/api/setup/personalization/*` separately. `/api/setup/enhanced-personalization/*` doesn't exist. Dead. |
| POST `/api/setup/enhanced-personalization/step` | `pages/EnhancedPersonalizationWizard.vue:195` | Dead. |
| POST `/api/setup/enhanced-personalization/complete` | `pages/EnhancedPersonalizationWizard.vue:218` | Dead. |
| GET `/api/version-backup/current-version` | `pages/VersionBackup.vue:315` (axios) | Backend `/version-backup/*` is root-mounted → `/api/version-backup/*` 404. Dead. |
| GET `/api/version-backup/backups` | `pages/VersionBackup.vue:327` | Dead. |
| POST `/api/version-backup/backup` | `pages/VersionBackup.vue:339` | Dead. |
| GET `/api/version-backup/backup/{path}/verify` | `pages/VersionBackup.vue:358` | Dead. |
| POST `/api/version-backup/rollback` | `pages/VersionBackup.vue:378` | Dead. |
| POST `/api/version-backup/restore-latest` | `pages/VersionBackup.vue:400` | Dead. |

### 1b. Method mismatches (405)

| Call | Call site | Backend |
|---|---|---|
| POST `/api/learning/export` | `pages/PersonalIntelligence.vue:86` | Only `GET /api/learning/export` exists. |

(All other apparent mismatches — `modes/set`, `alerts/resolve`, `voice/*`, `progressive-scaling/*`, `core/health/run`, `personal-infrastructure/objectives/{id}/start`, `settings/all`, `settings/ai/config`, `reports`, `investigations`, `agents/pipelines`, `connections/platforms`, `connections/payout-accounts`, `opportunities/profile`, `reports/{id}`, `connections/payout-accounts/{id}`, `micro/batch/{action}`, `account-verification/{p}/{pause|resume}`, `guided-earning/*`, `zap/alerts`, `knowledge/*`, `daily-tasks`, `payout-net`, `wear-os/notifications`, `discovery/*`, `investment/events|ccxt|acceptance|stocks|defi`, `revenue/summary`, `reports/submissions`, `findings`, `targets/*` — were verified OK: backend exposes the called method; earlier flags were fetch-method/template artifacts.)

### 1c. UNVERIFIED / dynamic calls (inspected, believed OK)

- `GET /api/capital/{runway|risk|allocation|forecasting|diversification}` — `pages/Capital.vue:106`; all 5 keys exist as `GET /api/capital/*`.
- `GET/POST /api/micro/batch/{export|sync|delete|tag}` — `composables/useMicroInteractions.ts:122`; action whitelisted in code, all 4 routes exist.
- `POST /api/account-verification/{platform}/{pause|resume}` — `services/ownexData.ts:1962`; both routes exist.
- `POST /api/zap/hypotheses/{targetId}` — `pages/TargetDetail.vue:93`; exists. (`zapGetAlerts` POST `/api/zap/alerts` exists; query-string variant OK.)
- `GET /api/investment/events?limit=`, `/ccxt/*`, `/stocks/algopaca/*`, `/stocks/ibkr/*`, `/defi/{aave,morpho,pendle,lido}/*`, `/polymarket/*`, `/reports/acceptance/*` — all exist in `investment.py`/`reports_acceptance.py` routers.
- `GET /api/agents/pipelines/{id}`, `POST .../cancel`, `DELETE ...` — exist.
- `POST /api/copilot/polymarket/scan` — exists (was a false MISS).
- `GET /api/opportunities/remote-jobs/search`, `POST /api/auth/users/verify` — exist.
- `POST /api/guided-earning/workbank/{id}/{snooze|dismiss|steps/{step}/complete}`, `GET .../guide|workspace|progress` — exist.
- `GET /api/discovery/programs`, `/live/opportunities`, `/live/rank` — exist (template artifacts).
- `GET /api/knowledge/{search,note,context,history,snapshots}`, `POST /api/knowledge/scan` — exist.

### 1d. WebSocket / SSE endpoints used by frontend

| Endpoint | Call site | Backend status |
|---|---|---|
| WS `/api/ws` (+`?token=`) | `composables/useBountyStream.ts:20`, `stores/notifications.ts:80` | OK — `WS /api/ws` exists |
| WS `/api/ws/terminal` | `pages/TerminalView.vue:73` | OK — `WS /api/ws/terminal` exists |
| SSE `GET /api/agents/events/stream` | `pages/AgentCenter.vue:71` | OK — route exists |
| WS `/api/mobile/ws/approvals` | `pages/MobileCompanion.vue:732` | **DEAD** — backend is `/mobile/ws/approvals` (root) |
| SSE `POST /api/assistant/chat/stream` | `lib/api.ts:872` | OK — exists |
| WS `/remote/ws/{session_id}` | (backend only; `pages/RemoteJobs.vue` area) | root-mounted, no `/api` |

---

## 2. Income Home & Payouts — what they REALLY call

There is **no** `/api/income/home` and **no** `/api/payouts` endpoint — confirmed by full route dump (0 matches). The earlier 404 probes were correct.

**Income Home** (`pages/IncomeHome.vue`, routed legacy → redirects to `/`; `router/index.ts:106-107`) calls:
- `GET /overview` (:114) — OK
- `GET /revenue/summary` (:115, :501) — OK
- `GET /payment-tracker` (:500) — OK (`/api/payment-tracker`)
- `GET /sources/{outlier,mindrift,remoexperts,oneforma,hackerone,bugcrowd,intigriti}` (:241–318) — **ALL 7 DEAD**
- `POST /copilot/income-goal` (:422) — OK

**Payouts** surface = `pages/Capital.vue` + `components/mission-control/PayoutNet.vue` + `components/mission-control/*`:
- `GET /api/revenue/capital-dashboard` (`Capital.vue:128`) — OK
- `GET /api/capital/{runway,risk,allocation,forecasting,diversification}` (`Capital.vue:106`) — OK
- `GET /connection-manager/portfolio/detail` (`Capital.vue:132`) — OK
- `GET /api/payout-net`, `POST /api/payout-net/{recommend,resolve}`, `GET /api/payout-net/status` (`services/controlPanel.ts:940-953`) — OK
- `GET /api/payout-planner`, `POST /api/payout-planner/configure` (`controlPanel.ts:818-824`) — OK
- `GET/POST/PUT/DELETE /api/connections/payout-accounts*`, `GET /api/connections/payout-recommendations*`, `GET /api/connections/payout-platforms`, `GET /api/connections/withdrawals` — OK (except the 2 dead sync calls in §1a)
- `GET /api/offramp*`, `/api/tax-ar*`, `/api/invoicer-ar*`, `/api/finance-guru*` (MissionControl components via `controlPanel.ts`) — OK
- `POST /api/bank-payout/*` (Plaid link-token/exchange/sync/webhook) — backend exists, **frontend never calls it**

---

## 3. Dead frontend calls — consolidated list

~40 verified-dead call sites (§1a), grouped:

1. **IncomeHome source-status probes** — 7× `GET /api/sources/*` (all dead; page degrades to 'unknown' badges).
2. **Mobile/Companion approvals** — 3× `/api/mobile/*` + 1 WS + `useCompanion` status poll (should be root `/mobile/*`).
3. **Mission-control financial widgets** — 6× `/api/financial-truth/*` + 2× `/api/investment/{proposals,execute}` (wrong namespace; real is `/api/financial/*`).
4. **App-shell micro-apps** — aegis (6), odyssey (4), atlas/health (1), source-intel (1): routers not mounted under those names.
5. **Root-mounted routers called with `/api` prefix** — `/api/result-based/*` (2), `/api/career/status`, `/api/zero-barrier/stats`, `/api/revenue-timeline/calculate`, axios `/api/setup/enhanced-personalization/*` (3), axios `/api/version-backup/*` (6). Root cause: `ROOT_MOUNTED_PREFIXES` (`backend.ts:159`) whitelists only 4 of ~20 root namespaces.
6. **Misc singletons** — `/api/confidence/audit`, `/api/connections/{sync-all,sync/{p}}`, `/api/mission/status`, `/api/system/readiness`, `/api/dashboard/summary`, `/api/auth/internal/sessions/validate`, `/api/files/list`, `/api/assets/branding/themes/*.json`.
7. **Method mismatch** — `POST /api/learning/export` (backend GET-only).

---

## 4. Backend capabilities NEVER called by the frontend (income/investment/economy-relevant)

Full uncalled-namespace analysis: 311 backend path-prefixes, ~188 not referenced by any frontend call (several are dynamic-template false negatives, e.g. `/api/capital/*` is called via `/api/capital/${k}`). Highlights:

| Backend surface | Routes | Notes |
|---|---|---|
| `/finance/*` (Personal Finance Command Center, `finance.py`) | ~30: `/finance/{transactions,assets,budgets,opportunities,work-income,analytics/*,summaries,briefing/daily,freedom,quick/*}` | **Entire finance suite unused.** Root-mounted (unauthenticated!). |
| `/api/bank-payout/*` | 7: plaid link-token/exchange/sync, csv/import, webhook, status, detected | Real payout/bank integration — never wired to UI. |
| `/api/revenue-multiplier/*` | 8: activate/config/events/metrics/report/status/tools | Never called. |
| `/revenue-timeline/*` | 3: calculate/compare/milestones | Called wrongly under `/api` (dead); real routes unused. |
| `/zero-barrier/*` | 6 | Same — dead call + unused routes. |
| `/career/*` | 6 | Same pattern. |
| `/direct-work/income-dashboard` | POST | Only `income-projector` is called (`ownexData.ts:838`); dashboard endpoint unused. |
| `/api/investment/*` sub-surface | portfolio, health, allocation POST, exposure, pause/resume, ccxt connect, defi connect/supply flows | Partially called via `lib/api.ts`; `proposals`/`execute` calls are dead while real routes differ. |
| `/api/financial/*` (financial_truth+sync, ~20 routes) | state/summary/by-*, ledger, reconciliation, sync/*, withdrawals | Frontend calls the dead `/api/financial-truth/*` instead — **the real finance-truth API is completely unused**. |
| `/api/trading/*`, `/api/crypto/*`, `/api/micro/*` | large | Mostly called; trading intelligence partially. |
| Root-mounted app suites | `/oar`, `/devin`, `/remote`, `/life-management`, `/productivity`, `/supabase`, `/onboarding`, `/opensource`, `/fiverr`, `/decision`, `/enhanced-personalization` | No `/api` prefix; several have dedicated frontend pages calling wrong prefixes or not at all. |

---

## 5. Recommended contract subset for the new frontend (~45 endpoints)

Income/economy-first, all verified OK today. Keep `/api` prefix convention; drop or re-mount the root namespaces.

**Auth/session (4):**
`POST /api/auth/login`, `POST /api/auth/logout`, `POST /api/auth/register`, `GET /api/license/status` (+`POST /api/license/activate`)

**System/health (4):**
`GET /api/health`, `GET /api/version`, `GET /api/system/status`, `GET /api/system/health`

**Income & money truth (10):**
`GET /api/overview`, `GET /api/revenue/summary`, `GET /api/revenue/capital-dashboard`, `GET /api/payment-tracker`, `GET /api/payment-tracker/pending`, `POST /api/payment-tracker/confirm`, `GET /api/financial/state/summary`, `GET /api/economic/financial-summary`, `GET /api/economic/money-radar`, `GET /api/capital/{runway,risk,allocation,forecasting,diversification,snapshot}` (6)

**Payouts & connections (10):**
`GET/POST/PUT/DELETE /api/connections/payout-accounts[/{id}]`, `GET /api/connections/withdrawals`, `GET /api/connections/payout-recommendations[/{platform_id}]`, `GET /api/connections/payout-platforms`, `GET /api/payout-net`, `POST /api/payout-net/{recommend,resolve}`, `GET /api/payout-planner`, `POST /api/bank-payout/plaid/{link-token,exchange,sync}` (wire the unused Plaid flow)

**Platforms/accounts (6):**
`GET /api/connection-manager/accounts`, `GET .../{provider}/status`, `POST .../{provider}/connect`, `POST .../{provider}/disconnect`, `GET /api/connection-manager/portfolio/detail`, `GET /api/platforms/status`

**Opportunities & pipeline (8):**
`GET /api/targets`, `GET /api/targets/{id}`, `GET /api/targets/ev-ranking`, `POST /api/targets/{id}/scan`, `GET /api/findings`, `GET /api/findings/{id}`, `PUT /api/findings/{id}/status`, `GET /api/pipeline`

**Reports & acceptance (6):**
`GET /api/reports`, `GET /api/reports/{id}`, `POST /api/reports/{id}/submit`, `GET /api/reports/submissions`, `GET /api/reports/acceptance/summary`, `GET /api/reports/acceptance/predict`

**Investment (5+):**
`GET /api/investment/status`, `GET /api/investment/snapshot`, `GET /api/investment/metrics`, `GET /api/investment/allocation`, `GET /api/investment/events` (+ optional `/api/investment/strategies*`)

**Realtime (3):**
`WS /api/ws`, `WS /api/ws/terminal`, `SSE GET /api/agents/events/stream`

**Deliberately excluded:** all `/api/sources/*` probes, `/api/financial-truth/*`, `/api/mobile/*` (re-mount under `/api` or use root correctly), micro-app namespaces (aegis/odyssey/atlas-health), version-backup/setup-enchanced (root-mounted, unauthenticated — needs auth decision first).

---

## 6. Security note for the rebuild

`AuthMiddleware` (`api/middleware/auth_middleware.py:49`) skips auth for **any non-`/api/` path**. That means `/finance/*` (full personal-finance CRUD), `/version-backup/*` (backup/restore!), `/enhanced-personalization/*`, `/mobile/*` approvals, `/wear-os/*`, `/remote/*` chat, `/oar/*`, `/devin/*` are all reachable unauthenticated when the backend port is exposed (Tailscale/LAN). The new frontend should not rely on this; backend should add auth to root-mounted routers or migrate them under `/api`.

---

## Appendix — method

- Backend routes: `python -c "from api.main import app; …"` expanding `_IncludedRouter.original_router.routes` (FastAPI lazy-include). 1,513 routes total.
- Frontend calls: regex extraction of `api.(get|post|put|patch|delete|postForm)`, `fetch(`, `axios.*`, `new WebSocket|EventSource` across `frontend/src/**/*.{ts,vue}` → 654 raw call sites → normalized via `resolveApiUrl` rules (`backend.ts:159-173`) → matched against route table with `{param}`/`${expr}` → `[^/]+` wildcards, query stripped, methods unioned across duplicate paths.
- Known static-analysis limits: fully dynamic paths (e.g. `/api/capital/${k}`) verified by hand; fetch `method:` detection window ±15 lines; calls constructed via string concatenation outside template literals may be missed (none found in spot checks).
