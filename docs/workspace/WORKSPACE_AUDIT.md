# OWNEX Workspace — Fase 0 Capability Audit

> **Status**: READ-ONLY audit. No code was modified.
> **Date**: 2026-12-04 · **Repo**: `/home/adriel/projects/Rastro`
> **Spec referenced**: `docs/workspace/ANNEX_REQUIREMENTS.md` (only spec artifact found in-repo; the main Workspace spec with modules Earn/Invest/Manage/Agents/System and Fase 0–7 is assumed external — items derived from it are marked *(spec)*).
> **Confidence**: endpoint lists were extracted mechanically from decorators; mount status verified against `api/main.py` + `core/app_registry.py`. Anything not directly verified is marked **UNVERIFIED**.

---

## 1. Current architecture

### Backend

- **Framework**: FastAPI + Uvicorn, single app object in `api/main.py` (`app = FastAPI(...)`, `api/main.py:392`). Python 3.11+ (`.venv` is 3.14).
- **Scale**: **~1,516 HTTP endpoints** across **~150 router files** in `api/routers/` + **~90 endpoints** in `cores/api/routers.py` (`/api/core/*`) + per-app plugin routers under `apps/*/api/routers.py` mounted via `core/app_registry.py`. 162 `include_router` calls in `api/main.py` (~lines 502–690).
- **Secondary entrypoints**: `api/investment_main.py` (mounts `ownex_investment_engine` routes, used by `desktop/native/services/backend.py`), `desktop/main_desktop.py` (Tauri sidecar runs uvicorn in a thread, `desktop/main_desktop.py:133`), `src-tauri/binaries/start_backend.py` (frozen sidecar, injects `OWNEX_DATA_DIR`/`OWNEX_DESKTOP`, binds its own port discovered by the frontend via a `backend-ready` event — `frontend/src/lib/backend.ts`).
- **Binding**: default `127.0.0.1`, port 8000 (`api/main.py:203` argparse; `desktop/` services also 127.0.0.1). `scripts/web_dashboard.py:281` is the only `0.0.0.0` binding found — legacy script, not the main path.
- **Scheduler**: three mechanisms coexist —
  1. `api/scheduler.py` `ScanScheduler`: asyncio loop, `STAGE_INTERVALS` per pipeline stage (discover 3600s, recon 1800s, hypothesis 900s, …, `api/scheduler.py:61-71`), started in lifespan.
  2. `core/cron_scheduler.py`: in-process interval jobs persisted under `~/.rastro/cron`.
  3. `core/scheduler/` package (`jobs.py`, `runs.py`, `ev_engine.py`) + per-app `scheduler_jobs` declared in `apps/*/manifest.py` (aegis, atlas, cateye, forge, hermes, odyssey, pulse, vault).
- **EventBus**: `cores/events/event_bus.py` — singleton pub/sub with priority classification (`EventPriority`, `EVENT_PRIORITY_MAP` ~line 30), wildcard handlers, history persisted to `event_bus_history` table. Exposed read-side via `/api/agents/events` + `/api/agents/events/stream` (SSE, `api/routers/agents_router.py:206,217`), `/api/canonical/events` (`api/routers/canonical.py:90`), WS `/api/ws` (`api/routers/ws.py:14`) and `/api/dashboard/ws/logs` (`api/routers/dashboard.py:192`).

### Auth / session

- Token: HMAC-SHA256 signed, stdlib-only (`cores/auth/auth.py:17-66`), secret from `OWNEX_AUTH_SECRET` env or a key file; 30-day TTL.
- Two user systems coexist: `api/routers/auth.py` (`/api/auth/*`, device/session model via `cores/auth/auth_manager.py` + `session_validator.py`, sets httpOnly cookie `ownex-session`) and `api/routers/auth_users.py` (`/api/auth/users/*`, register/verify/login) plus legacy `auth_user.py` (`/auth/*`). **UNVERIFIED** which is canonical — `docs/architecture/CANONICAL_COMPONENTS.md` should be consulted.
- `AuthMiddleware` (`api/middleware/auth_middleware.py`) gates **only paths starting `/api/`**. Public: `/api/health`, `/api/version`, `/api/system/health`, docs, `/api/auth/*`, `/api/license/*`. Accepts `Authorization: Bearer` or `ownex-session` cookie.
- Routers mounted **outside `/api/` bypass AuthMiddleware entirely**; only `devin.py`, `mobile.py`, `mobile_approvals.py`, `remote_control.py` opt back in via `require_session` (`api/middleware/session_auth.py`). **All other root-mounted routers are unauthenticated** (see §6).
- Rate limit: `api/middleware/rate_limit_middleware.py` — per `path:identity` token bucket (`cores/gateway/rate_limit.py`).

### Persistence

| Store | Location | Used by |
|---|---|---|
| Main DB | `database/catseye.db` (SQLite; `DATABASE_URL` env override, `database/db.py:76-89`; `scripts/migrate_to_postgres.py` exists) | targets, endpoints, findings, evidence, verdicts, reports, sessions, notifications, devices, ledger_entries, metric_events, knowledge_assets, mobile_approvals, + `models_economic.py` (programs, revenue_payouts, revenue_events…), `models_cycles.py`, `models_assets.py` |
| Per-app DBs | `~/.ownex/database/*.db` via `core/database/manager.py` (`DatabaseManager`, one engine per `app_id`, `db_path` in each `apps/*/manifest.py`) | app plugins |
| JSON file stores | `data/workbank.json` or `$OWNEX_DATA_DIR/workbank.json` (`cores/direct_work_engine/workbank.py:163-169`), `~/.ownex/devbounty_autopilot/`, `~/.rastro/cron` | WorkBank, autopilots, cron |
| Env-file secrets | `~/.config/ownex/opportunity.env` (`core/credentials/vault.py`, pydantic-settings, **plaintext**) | platform API keys |
| Secrets manager | `get_secrets_manager()` behind `/api/core/secrets/*` (`cores/api/routers.py:229-270`) | runtime secrets |

Migrations: `database/migrations/` (only `001_user_auth.sql` found) + Alembic dir `alembic/` — **two migration systems, UNVERIFIED which is live**.

### Existing frontend

- `frontend/` — Vue 3 + TS + Vite 6 + Tailwind CSS v4 + Pinia + vue-router + axios-dep-but-fetch-based client (`frontend/src/lib/api.ts`, 1369 lines) + Tauri v2 (`tauri.config.json`) + Capacitor Android. ~65 pages in `frontend/src/pages/` (Dashboard, Findings, InvestmentHub, Trading, Capital, GuidedEarning, TerminalView…). Token stored in **localStorage** (`CATEYE-token`), session cookie also used.
- Build output served by backend at `/` when `Accept: text/html` (`api/main.py:455-470`) — the same mechanism a new frontend could reuse or replace.
- This frontend is **not** the target of this audit's "keep old frozen" rule — the Workspace is a new isolated app (see §7).

---

## 2. Capability map

Legend: **R** = read, **W** = write/action. Paths are absolute (prefix + route). Line = decorator line in the router file.

### 2.1 EARN *(spec)*

#### Sources / connectors

| Endpoint | RW | Source |
|---|---|---|
| `GET /api/discovery/sources/{candidates,adaptation,families,overview,onboarding}` | R | `api/routers/discovery.py:49-91` |
| `POST /api/discovery/sources/{discover,/{id}/probe,/{id}/verify,/{id}/activate}` | W | `discovery.py:149-189` |
| `GET /api/discovery/programs`, `/stats`, `/changes`, `/monitor`, `/live/*` (stats, opportunities, task-queue, connections, revenue/summary, rank) | R | `discovery.py:205-598` |
| `POST /api/discovery/{scan, /live/scan, /live/{key}/analyze|status|payment-inquiry|approve|prepare, /monitor/start|stop, /live/promote, /live/eligibility/check, /live/ethics-screen, /live/revenue/{id}/amount, /live/connections/{env_var}, /programs/{url}/import, /import-all}` | W | `discovery.py:266-674` |
| `GET /agent-bounties/{status,opportunities,sources,sources/{slug}/status,daily-brief,trail/{id}}` + `POST /agent-bounties/trail/{id}/status` | R/W | `api/routers/agent_bounties_dashboard.py:75-311` — **root-mounted, NO auth** |
| `GET /api/infinite-sources/{status,opportunities,criteria}` + `POST /{discover,update-criteria}` | R/W | `api/routers/infinite_sources.py:38-99` |
| `GET /api/vault/{platforms,opportunities,sync-logs}` + `POST /sync`, `PATCH /opportunities/{id}` | R/W | `api/routers/vault_app.py:27-89` (bug-bounty platforms: H1, Bugcrowd, Intigriti, Synack, YesWeHack, Immunefi) |
| `GET/POST /zero-barrier/{opportunities,stats,platforms,sync/{platform},revenue-potential}` | R/W | `api/routers/zero_barrier.py:67-332` — **root-mounted, NO auth** |
| `GET /api/platforms`, `GET /api/settings/runtime/platforms[/{id}]`, `PUT …/{id}` | R/W | `api/routers/platforms.py`, `settings_runtime.py:42-54` |
| `GET /api/connections/{platforms,payout-platforms,payout-recommendations}` + payout-account CRUD | R/W | `api/routers/connections.py:63-364` |

#### WorkBank / opportunities

| Endpoint | RW | Source |
|---|---|---|
| `GET /direct-work/workbank`, `/workbank/{item_id}` | R | `api/routers/direct_work.py:526-532` — **root-mounted, NO auth** |
| `POST /direct-work/workbank/cycle` | W | `direct_work.py:515` |
| `POST /direct-work/workbank/{id}/deliver/{prepare,approve,auto-submit}` | W | `direct_work.py:541-617` — **delivery actions, unauthenticated** |
| `GET /direct-work/deliver/pending` | R | `direct_work.py:656` |
| `GET /api/guided-earning/{next, workbank/{id}/guide|workspace|progress}` + step/snooze/dismiss POSTs | R/W | `api/routers/guided_earning.py:31-89` |
| `GET /api/opportunity/{overview,top,recommendations,evh,catalog,score-breakdown/{id},categories,emerging,independent,web3,by-category/{c},history,providers}` + `POST /refresh` | R/W | `api/routers/opportunity_intelligence.py:156-356` |
| `GET /api/opportunity-score/top5` | R | `api/routers/opportunity_score.py:40` |
| `GET /api/opportunities/` + profile + `remote-jobs/*` (search/save/saved/import/draft/transition) | R/W | `api/routers/opportunities.py:9-122` — note: this is **remote-jobs**, not the WorkBank |
| `GET /api/agent-bounties/opportunities`, `/api/discovery/live/opportunities`, `/api/discovery/live/task-queue`, `/api/infinite-sources/opportunities`, `/api/vault/opportunities` | R | (above) — **4+ parallel opportunity surfaces, no unified feed** |
| `POST /api/opportunity-feedback/record`, `/multipliers`; `GET /summary` | W/R | `api/routers/opportunity_feedback.py:69-104` |
| `POST /api/task-hub/sync`; `GET /api/task-hub/{tasks,tasks/{id},connections,dashboard}` | R/W | `api/routers/task_hub.py:27-125` |

#### Deliveries / submissions

| Endpoint | RW | Source |
|---|---|---|
| `GET /api/auto-submit/pending`, `/history`, `/config`; `POST /{approve/{finding_id},reject/{finding_id},config,trigger/{finding_id}}` | R/W | `api/routers/auto_submit.py:260-468` — human-gate for report submission |
| `GET /api/reports/` + `/{id}` + export/versions/submit/submissions; `POST /` create, `PUT /{id}` | R/W | `api/routers/reports.py:20-232` |
| `GET /api/reports/pipeline/{daily,weekly,ready,{id}/download,{id}/submit-url}` + `POST /pipeline/generate/{finding_id},/{id}/edit,/{id}/mark-submitted` | R/W | `api/routers/report_pipeline.py:19-153` |
| `GET /api/reports/quality/{finding_id}` + optimize POSTs; `/api/reports/acceptance/*` | R/W | `reports_quality.py:17-69`, `reports_acceptance.py:24-179` |
| `POST /api/revenue/submit`, `GET /submissions[/{id}]`, `POST /sync/{platform}`, `POST /payouts`, `GET /summary`, `/capital-dashboard` | R/W | `api/routers/revenue.py:40-135` |
| `GET /fiverr/{catalog,status,assets}` + plan/delivery/asset/ethics POSTs | R/W | `api/routers/fiverr.py:51-106` — **root-mounted, NO auth** |

#### Payouts

| Endpoint | RW | Source |
|---|---|---|
| `POST /api/bank-payout/{plaid/link-token,plaid/exchange,plaid/sync,csv/import,webhook}`; `GET /{status,detected}` | W/R | `api/routers/bank_payout.py:36-120` |
| `GET/POST /api/connections/withdrawals`, `GET /api/connections/payout-accounts` CRUD | R/W | `connections.py:63-222` |
| `GET /api/financial/withdrawals[/summary]`; `POST …/{id}/{pending,complete,fail}` | R/W | `financial_truth.py:202-285` |
| `GET /api/financial-hub/payout-advisor/{platforms,best-routes,platforms/{id}}` + `POST /simulate` | R/W | `financial_hub.py:37-55` |
| `GET /payment-methods/*`, `GET /api/payment-compat/*` + evaluate POSTs | R/W | `payment_methods.py:34-97`, `payment_compat.py:41-90` — **payment_methods root-mounted `/payment-methods`, NO auth** |
| **`/api/manage/*` (balance, MRR, pipeline, payment confirm)** | — | `core/manage/api.py:7-61` — **router EXISTS but is NOT mounted anywhere** → gap (§6) |

### 2.2 INVEST *(spec + ANNEX §2)*

#### Balances / positions

| Endpoint | RW | Source |
|---|---|---|
| `GET /api/investment/{snapshot,portfolio,exposure,allocation,strategies[/{id}],metrics,status,health,events,ccxt/info,ccxt/balance}` | R | `api/routers/investment.py:94-404` |
| `GET /api/investments/{status,metrics,strategies,allocation,portfolio}` + capital POSTs | R/W | `api/routers/investments.py:41-114` — **duplicate/parallel engine, same `/api/investment` prefix** |
| `GET /api/crypto/wallets[/{id}]`, `/summary`; `POST /{sync,register,walletconnect/*,disconnect,sync-all,record}` | R/W | `api/routers/crypto.py:54-213` |
| `GET /api/defi/{positions,snapshot,summary,strategy/*}` + positions POST/DELETE, publish-events | R/W | `api/routers/defi.py:18-101` |
| `GET /api/trading/dashboard/summary`, `/api/trading/mt5/{status,positions,pnl}` | R | `trading.py:51`, `trading_mt5.py:45-105` |
| `GET /api/atlas/portfolio[/{value,detail}]`, `/assets`, `/transactions`, `/performance[/daily]`, `/risk`, `/analytics/allocation`, `/wallets` | R | `apps/atlas/api/routers.py:25-230` (plugin) |
| `GET /api/odyssey/{bankroll[/total],bets[/active],analytics/{roi,summary,performance},strategies}` + `POST /strategies/kelly` | R/W | `apps/odyssey/api/routers.py:22-220` (plugin, prediction-market bankroll) |
| `GET /api/financial/state[/summary|by-category|by-platform|sync-health]`, `/capital/snapshot`, `/dashboard` | R | `financial_truth.py:71-302` |

#### Trades / orders / strategies

| Endpoint | RW | Source |
|---|---|---|
| `POST /api/investment/strategies/{id}/{deploy,pause,resume}`, `/allocation/update-capital|allocate-payout`, `/pause|resume`, `/max-revenue`, `/config` | W | `investment.py:146-297` |
| `POST /api/investment/stocks/{algopaca,ibkr}/{connect,order}`; GET account/positions/market-data/options-chain | W/R | `investment.py:472-550` — **live order endpoints exist; no read-only mode enforced at router level** |
| `POST /api/investment/defi/{aave,morpho,pendle,lido}/{connect}` + APY/market GETs | W/R | `investment.py:576-654` |
| `GET /api/investment/polymarket/strategies[/diagnostic]` + `POST …/{name}/run`; `POST /backtest` | W/R | `investment.py:668-699` |
| `POST /api/investment/ccxt/connect` | W | `investment.py:397` |
| `POST /api/trading/copy/{masters,ingest,emergency-stop,release}`; master toggle/delete; `/copy/status` | W/R | `trading.py:71-146` |
| `POST /api/trading/intelligence/{score,validate,alerts}`; `GET /discover`; `POST /reasoning/{correlate,approve/{id},reject/{id}}` | W/R | `trading.py:151-204` |
| `POST /api/trading/mt5/{arm,disarm,kill,order}` | W | `trading_mt5.py:56-116` — **arm/order = live trading, gated only by auth** |
| `POST /api/defi/positions`, `/positions/refresh-apy`, `/publish-events`, `/strategy/project` | W | `defi.py:25-81` |

#### Reconciliation / sync

| Endpoint | RW | Source |
|---|---|---|
| `GET /api/financial/reconciliation/{state,history}`; `POST /reconciliation/resolve` | R/W | `financial_truth.py:588-600` |
| `POST /api/financial/sync/{platforms,crypto,all}`; `GET /status`, `/history` | W/R | `financial_sync.py:12-73` |
| `POST /api/financial/refresh` | W | `financial_truth.py:417` |
| `GET /api/connection-manager/accounts/{provider}/{status,verify,sync/latest,sync/history,normalized}`; `POST …/{connect,disconnect,sync,import/preview,import/confirm,permissions,live-grant[/revoke]}` | R/W | `api/routers/connection_manager.py:162-697` — **generic connector framework w/ permissions + live-grant revocation** |
| `GET /api/connection-manager/portfolio[/detail|/transactions|/income-candidates]` + import POST | R/W | `connection_manager.py:494-525` |
| `GET /api/connection-manager/{permissions,matrix,audit,mcp/consent,mcp/audit}` | R | `connection_manager.py:568-623` |
| `GET /api/accounts-hub/{status,sync-history}` | R | `accounts_hub.py:18-72` |

**Spec gap**: ANNEX §2 requires IOL/PPI/IBKR/Binance/Bybit/OKX/MetaMask/Solana/BTC/Ledger/AR-fintech providers with a common adapter contract + normalization engine + unified patrimonio screen. Today: crypto (EVM-ish via `crypto.py`), DeFi positions, Alpaca/IBKR stocks, MT5, Polymarket exist as **separate silos**; `connection_manager` is the closest thing to the universal connector contract but provider coverage is **UNVERIFIED** (check `core/connections/` + `platform_connectors.py`); **no Argentine broker (IOL/PPI/Cocos/Balanz) adapter found**; no single consolidated net-worth endpoint — must be composed client-side or added.

### 2.3 MANAGE *(spec)*

| Endpoint | RW | Source |
|---|---|---|
| `GET /api/financial/ledger?limit=` | R | `financial_truth.py:157` → `cores/ledger` (append-only `ledger_entries` table) |
| `POST /api/financial/adjustment` | W | `financial_truth.py:162` |
| `POST/GET/PATCH/DELETE /finance/transactions[/{id}]` | R/W | `api/routers/finance.py:135-204` — **root-mounted `/finance`, NO auth** |
| `POST/GET /finance/opportunities[/{id}|/pipeline|/top]` | R/W | `finance.py:217-278` |
| `POST/GET /finance/work-income[/analysis|/platform/{p}]` | R/W | `finance.py:294-337` |
| `POST/GET /finance/budgets[/alerts|/expense]` | R/W | `finance.py:347-371` — **budget exists** |
| `POST/GET /finance/assets`, `/summaries[/generate|/latest]`, `GET /freedom` + PATCH, `/briefing/daily`, `/analytics/{spending,income,work-income,opportunities}`, `/quick/{record-income,record-expense,complete-work}` | R/W | `finance.py:384-557` |
| `GET /api/financial-hub/{kyc[/summary|/{p}],documents[/summary|/{id}],tax-notes[/by-category|/for-platform/{p}|/{id}],verifications/{progress,pending},routes[/optimize|/{id}],fees/{estimate,compare},platforms[/compare|/argentina/ranked|/{id}],emergency-routes[...]}` | R/W | `financial_hub.py:37-289` |
| `GET/POST /api/capital/{runway,risk,allocation,forecasting,diversification,snapshot}` | R/W | `api/routers/capital.py:58-205` |
| `GET /api/economic/*` | R | `economic.py` (prefix `/api/economic`) |
| **`/api/manage/{balance,mrr,pipeline}` + `POST /payment/{id}/confirm`** | — | `core/manage/api.py` — **NOT MOUNTED** (see §6) |

### 2.4 AGENTS / DEVIN *(spec)*

#### Sessions / executions

| Endpoint | RW | Source |
|---|---|---|
| `POST /api/internal/sessions/{create,validate,refresh}` | W | `api/routers/sessions.py:30-80` — internal/device sessions, prefix `/api/internal` |
| `GET /api/auth/session`, `/devices`, `/me`, `/stats`; `POST /{login,refresh,logout,validate,secure-token}` | R/W | `auth.py:33-177` |
| `POST /api/device/register`, `/{id}/heartbeat|push-token`; GET/DELETE | W/R | `device.py:48-110` |
| `GET /api/execution/{tracker,tracker/recent,actions,actions/history,actions/stats,scorecard,outcomes,explain[/{id}],traces,decisions,insights[/source/{s}]}` | R (read-only observability) | `execution.py:15-113` |
| `POST /api/execution-queue/`; `GET /[?state]`, `/{id}`, `/pending/{state}`, `/states/{terminal,transitions}`; `POST /{id}/transition`, `/{id}/approve` | R/W | `execution_queue.py:40-166` — **approval gate for queued work** |
| `GET /api/agents/{health,pipelines[/{id}],coordinator/pipelines[/{id}],strategy/recommendations,memory/stats,memory/{ns},financial/summary,events,events/stream,replay/{corr}}` + pipeline start/cancel/delete POSTs + financial metric/goal POSTs | R/W | `agents_router.py:31-245` |
| `POST /api/agent-coordinator/{start,stop,add-bounty,config}`; `GET /{status,queue}`; `DELETE /completed/{id}` | W/R | `agent_coordinator.py:46-154` |
| `GET /api/commands[?]`, `/categories`, `/{name}`, `POST /{name}/execute`, `/history/all` | R/W | `commands.py:38-100` |
| `GET /api/orchestrator/{decisions,next-action,highlights}` + `POST /suppress-noise` | R/W | `orchestrator.py:9-34` |

#### Devin

| Endpoint | RW | Source |
|---|---|---|
| `GET /devin/{status,tasks[?status&limit],tasks/{id},models,command-types}` | R | `api/routers/devin.py:26-259` — **`require_session` on whole router** |
| `POST /devin/{run,refactor,implement,debug,test,optimize,review,plan}` | W | `devin.py:44-211` |

Backend: `cores/ai/devin_tool.py` — builds `opencode run "<prompt>" --model …` shell commands, runs them via **synchronous `subprocess.run`** (timeout default 300s), stores `DevinTask` dataclasses **in memory only** (`self.tasks` dict — lost on restart, no streaming, no cancel API). Models enum includes `anthropic/claude-sonnet-4-5`, `opencode/deepseek-v4-flash-free`, etc. (`devin_tool.py:36-56`). Separate provider exists at `cores/ai/providers/devin_provider.py` (141 lines, UNVERIFIED usage).

#### Terminal / live control

| Endpoint | RW | Source |
|---|---|---|
| `WS /api/ws/terminal` | stream | `terminal_ws.py:115` — **real PTY shell bridge** (bash/pwsh/cmd), auth via `?token=` |
| `WS /api/ws` | stream | `ws.py:14` — event stream, `?token=` auth |
| `WS /api/dashboard/ws/logs` | stream | `dashboard.py:192` |
| `WS /remote/ws/{session_id}`, `WS /mobile/ws/approvals` | stream | `remote_control.py:140`, `mobile_approvals.py:410` — session-gated |
| `GET /api/agents/events/stream` | stream (SSE) | `agents_router.py:217` |

### 2.5 SYSTEM *(spec)*

#### Health / services / state

| Endpoint | RW | Source |
|---|---|---|
| `GET /api/health`, `/api/system/status`, `/api/system/health`(main.py inline) | R | `api/main.py` (~line 700+) |
| `GET /api/system-state/{state,state/events}` | R | `system_state.py:17-27` |
| `GET /api/system/{timeline,replay,replay/{target_id},definitions,confidence,confidence/{t}/{id},review,state,state/events,update-check,daemon/status}` + `POST /{restart,daemon/start,daemon/stop}` | R/W | `system.py:11-273` |
| `GET /api/stability/{tools,status}` | R | `stability.py:48-65` |
| `GET /api/core/{health,health/history,health/checks,health/summary,status,version,update/{status,check,prepare,rollback,history}}` + `POST /health/run`, `/update/{check,prepare,rollback}` | R/W | `cores/api/routers.py:162-830` |
| `GET /api/version`, `/api/agents/health` | R | `version.py:13`, `agents_router.py:31` |

#### Connectors / accounts / credentials

Covered in §2.2 (connection-manager). Additional:

| Endpoint | RW | Source |
|---|---|---|
| `GET /api/authhub/providers`; `POST /{gmail/authorize,gmail/callback,whatsapp/send,telegram/send,register}` | R/W | `authhub.py:18-108` |
| `GET/POST /api/credentials/{rotation-status,expiring-soon,check/{p}}` + rotate/force-rotate-all/record-failed-auth/set-expiration | W/R | `credentials_rotation.py:21-137` |
| `GET /api/secrets/{audit,scan,platform/{p}}` + `POST /rotate` | R/W | `secrets.py:28-67` |
| `GET /api/core/secrets` (keys only), `/secrets/health`; **`GET /api/core/secrets/{key}` returns the VALUE**; `PUT`/`DELETE /{key}` | R/W | `cores/api/routers.py:229-270` — ⚠ see §5 |
| `GET /api/core/integrations[/{name}]` + `POST /{name}/test` | R/W | `cores/api/routers.py:384-402` |

#### Config

| Endpoint | RW | Source |
|---|---|---|
| `GET /api/settings/all`, `/all/{key}`, `/export`; `PUT /all`, `POST /import`, `DELETE /all/{key}` | R/W | `settings_unified.py:18-131` — **generic KV config store** |
| `GET/PUT /api/settings/ai/{providers,config}` | R/W | `settings_ai.py:9-38` |
| `GET /api/settings/runtime`, `/mode` + PUT, `/platforms[/{id}]` | R/W | `settings_runtime.py:21-54` |
| `GET/POST /api/setup/*` (personalization, checklist) | R/W | `setup.py:21-134` |
| `POST /api/license/{activate,deactivate}`; `GET /status` | W/R | `license.py:18-51` (public prefix) |

#### Logs / events / files

| Endpoint | RW | Source |
|---|---|---|
| `GET /api/canonical/{pipeline,evidence,quickwins,screenshots,differential,insights,execution,attack-surface,roi,hypotheses,artifacts,events,metrics,anti-drift}` | R | `canonical.py:29-106` — canonical read-model aggregator, useful for the new UI |
| `GET /api/notifications/hub`, `/preferences`, `/types`, `/devices`, `/delivery`, `/digest`, `/pending-actions`, `/smart[/config]`, `/dedup-config` + POSTs | R/W | `notifications.py:11-286` |
| `GET /api/operations/{briefing/morning,briefing/evening,timeline,favorites,tasks,session,metrics,notifications}` + task/notification mutations | R/W | `operations.py:131-803` |
| `GET /api/files/{browse,search,read/{path},info/{path}}` + obsidian CRUD/search/folders + sync methods | R/W | `files.py:18-215` — file browser API exists |
| `GET /api/sync/{pull,devices}` + `POST /{push,register,session}` | R/W | `sync.py:10-62` |
| `POST /api/webhooks/{platform}` | W | `webhooks.py:16` — inbound platform webhooks |
| **Backend log file access** | — | **No REST endpoint for app logs found** — only WS streams (`/api/dashboard/ws/logs`) and per-app `sync-logs`. Gap (§6). |

---

## 3. Devin integration surface

**API-exposed** (`/devin/*`, session-required): thin synchronous wrapper over the `devin`/`opencode` CLI — task types run/refactor/implement/debug/test/optimize/review/plan, task registry in-memory, status/models/command-types discovery. No streaming, no cancellation, no persistence, no session reuse, no repo/worktree isolation parameters beyond `working_dir`.

**CLI-only** (not reachable via API):
- `scripts/devbounty_autopilot.py` — funded GitHub issue → `devin` implements → human approves publish/claim. State in `~/.ownex/devbounty_autopilot/jobs/*/job.json`. Spawns `DEVIN_BIN=/home/adriel/.local/bin/devin` detached (`subprocess.Popen`, line 324).
- `scripts/makefun_autopilot.py`, `scripts/makefun_watch.py` — competition entries via detached `devin -p` builds.
- `scripts/taskmarket_autopilot.py`, `scripts/security_research_autopilot.py` — same pattern.
- `scripts/agent-startup.py` (`make work`), `scripts/agent_platforms_watch.py`, `scripts/copilot.py`.

**Gap for Workspace**: no API to list/monitor/cancel these autopilot jobs; the `/devin` API cannot attach to a running `devin` session, stream output, or inject human approval mid-run. A "Devin sessions" UI needs either new endpoints wrapping the autopilots' job state or a proper session manager.

---

## 4. Data contracts

- **DB models** (`database/models.py` + siblings): `Target`, `Endpoint`, `Finding` (severity/status/vulnerability_type, FK target+endpoint), `Evidence` (verdict-linked: request/response, headers/body JSON, `response_body_hash`, `curl_command` replay — strong provenance), `ValidationResult`, `Verdict`, `Report`/`ReportVersion`/`SubmissionRecord`, `Session`, `Notification`, `Device`, `LedgerEntry` (append-only: event/amount/currency/source/source_id/platform/`reconciled`/`metadata_json`), `MetricEvent`/`MetricRollup`, `KnowledgeAsset`, `MobileApproval`, `TargetIdentity`/`TargetSession`, `Investigation`, `PipelineRun`, `QuickWin`, `Favorite`, `Task`.
- **Economic models** (`database/models_economic.py`): `Program`, `BountyTier`, `ScopeDocument`, `ProgramIntel`, `FinancialMetric`, `RevenuePayout`, `RevenueEvent`.
- **WorkBank** (`cores/direct_work_engine/workbank.py:124-169`): `@dataclass WorkBankItem` — JSON-file persisted, fields incl. `deliverables`, `ready_to_deliver`, `payout_method`, `access_status`; `Opportunity` dataclass in `models.py` with rich enums (`OpportunityKind` JOB/TASK/BOUNTY/COMPETITION, `PaymentMethod` + `PAYMENT_RELIABILITY` weights, `ZeroBarrierScore`).
- **Provenance**: `cores/ledger/provenance.py` — `DataProvenance` enum (external_api > synced_cache > manual_input > system > seed_data) + `ProvenancedValue` — **exactly the contract the spec's "evidencias/provenance" needs; reuse it**.
- **Ledger**: `cores/ledger/__init__.py` — `LedgerEvent` StrEnum (~24 event types), `record_event()` → `ledger_entries` table, balances by replay. **Three parallel ledger implementations exist**: `cores/ledger` (canonical, DB), `core/manage/ledger.py` (`RevenueRecord`/`RecurringContract`/`RevenueLedger`, DB tables `revenue_records`/`recurring_contracts`), and `LedgerEntry` model duplicated. Consolidation needed.
- **API DTOs**: minimal — most routers return raw dicts/dataclass `to_dict()`; `api/schemas/models.py` + `economic.py` exist but coverage is spotty. `execution_queue.py` has proper pydantic models. Expect shape drift → the new frontend needs an adapter/normalization layer.

---

## 5. Security posture

**Good**
- Auth on all `/api/*` except explicit public paths; httpOnly session cookie + Bearer coexistence; segment-aware public-prefix matching (`auth_middleware.py:55-58` — `/api/auth` does not leak to `/api/authhub`).
- WS endpoints validate `?token=` individually (`session_auth.py:46-58`).
- CSRF middleware implemented (double-submit) but see below.
- Rate limiting per path+identity; security headers middleware; localhost default bind; desktop CORS restricted to Tauri origins + credentials (`api/main.py:419-437`).
- Evidence-required payment confirmation (`core/manage/api.py:34-53` — though unmounted).
- `connection_manager` has granular permission grants + live-grant revoke + MCP consent/audit — aligns with ANNEX "read-only first, human gate".

**Risks / gaps**
1. **CSRF is effectively disabled in shipped/dev environments**: `.env:47` sets `CATEYE_CSRF_DISABLED=1`; portable launcher exports it (`scripts/package_portable.py:204`). Moreover the first-party frontend **cannot satisfy** the double-submit flow: the `csrf-token` cookie is `httponly=True` (`csrf_middleware.py:74-80`) so JS can't echo it in `X-CSRF-Token`, and `frontend/src/lib/api.ts` never sends that header. Any browser frontend MUST fix this (readable cookie or token endpoint) — do not copy the pattern.
2. **Unauthenticated root-mounted routers**: `direct_work` (incl. `deliver/auto-submit`!), `finance` (transactions/budgets), `agent_bounties_dashboard`, `zero_barrier`, `fiverr`, `career`, `decision`, `enhanced_personalization`, `life_management`, `onboarding`, `oar`, `productivity`, `result_based`, `revenue_timeline`, `supabase`, `version_backup` (restore/rollback!), `voice`, `wear_os` (approval respond), `payment_methods`, `mission`, `control` (`/api` prefix — actually gated), `overview`/`dashboard` (prefix `/api` — gated). Safe today only because of localhost binding + (disabled) CSRF; **any non-localhost exposure or DNS-rebinding makes these writable by any website**. New frontend work should not rely on them until `require_session` is added.
3. **`GET /api/core/secrets/{key}` returns secret values** (`cores/api/routers.py:243-251`) to any authenticated session; `PUT`/`DELETE` also exposed. ANNEX requires masked secrets — needs a mask-by-default variant.
4. **Credentials vault is plaintext** `~/.config/ownex/opportunity.env` (`core/credentials/vault.py`).
5. **Live-trading endpoints** (`/api/trading/mt5/order|arm`, `/api/investment/stocks/*/order`, `/api/investment/polymarket/*/run`, `/api/orion_cli/trade`) have auth but no additional human-gate at the router level — spec demands reinforced human authorization for financial actions.
6. Token in localStorage (existing frontend) = XSS-exfiltratable; the httpOnly cookie path exists but frontend prefers Bearer. New frontend should prefer cookie or in-memory token.
7. Two/three auth systems (`auth.py` device sessions vs `auth_users.py` user accounts vs legacy `auth_user.py`) — pick canonical before building login UX. **UNVERIFIED canonical choice.**

---

## 6. Gaps & risks for the Workspace frontend

**Missing backend capabilities (spec-driven)**
- `/api/manage/*` router unmounted → no canonical balance/MRR/payment-confirm API (partially covered by `/api/financial/*` + `/finance/*` — pick one, mount the other or migrate).
- No unified **patrimonio/net-worth** endpoint aggregating crypto+defi+stocks+bank+polymarket (ANNEX §2). Compose from `/api/financial/state`, `/api/crypto/summary`, `/api/defi/summary`, `/api/atlas/portfolio`, `/api/odyssey/bankroll`, `/api/investment/snapshot` or add a BFF endpoint.
- No AR broker adapters (IOL, PPI, Cocos, Balanz, Bull Market, Ripio, Belo, Lemon, Mercado Pago, Ualá, Prex) — ANNEX priority #3-5.
- No in-app **notification inbox** API matching spec categories (Earn/Pagos/Invest/Wallets/Riesgo/Conectores/Sistema/Devin/Seguridad/Human Gate): pieces exist (`/api/notifications/*`, `/api/operations/notifications`, EventBus history, `mobile_approvals`) but no unified, persisted, categorizable feed with archive/mute/link-to-Devin-session.
- No Devin session manager API (list live sessions, stream output, cancel, approve-in-session) — only fire-and-forget `/devin/*` + CLI autopilots.
- No backend **logs** endpoint (file/structured) — only WS streams.
- No pagination/envelope conventions — most lists return full arrays (**UNVERIFIED** per endpoint; assume unpaginated).

**Tech debt relevant to a new frontend**
- ~150 routers, massive overlap: `investment.py` vs `investments.py` (same prefix!), `finance.py` (`/finance`) vs `financial_truth.py` (`/api/financial`) vs `financial_hub.py` (`/api/financial-hub`) vs `core/manage` (`/api/manage`, unmounted); 4+ opportunity surfaces (workbank JSON, discovery live, vault, infinite-sources, agent-bounties, opportunity-intelligence catalog).
- Root-mounted non-`/api` routers bypass auth middleware (see §5.2) — new UI calling them inherits the exposure.
- Response shapes are heterogeneous dicts; OpenAPI is auto-generated and customized with `BearerAuth` (`api/main.py:473-497`) — usable for typed client generation but schemas are `dict`-heavy.
- WorkBank is a JSON file, not DB — no query/pagination; `direct_work.py` is a 1200-line god-router.
- Two migration systems (`database/migrations/` vs `alembic/`), `desktop-legacy/` duplicate tree, `.bak`/`.orig` files in `core/opportunity/`.
- `frontend/dist` is served at `/` — a second frontend needs its own mount or a path prefix decision.

---

## 7. Recommended stack + structure & phased plan

### Stack (matches repo conventions, isolated)

- **New app dir**: `workspace/` (top-level; do NOT reuse `apps/` — that's the backend plugin system, and do NOT touch `frontend/`).
- **Vue 3 + TypeScript + Vite + Pinia + vue-router + Tailwind CSS v4** — identical to `frontend/` so components/patterns transfer; Biome for lint, Vitest + Playwright for tests.
- **API layer**: typed client generated from `GET /api/openapi.json` (FastAPI already emits it with BearerAuth) + a thin normalization adapter per module (earn/invest/manage) to absorb the dict-shape drift. WS client for `/api/ws`, `/api/ws/terminal`, `/api/agents/events/stream`.
- **Auth**: prefer the httpOnly `ownex-session` cookie (`credentials:'include'`) **after** fixing CSRF (make `csrf-token` non-httponly or add `GET /api/auth/csrf-token`); fallback Bearer in memory (never localStorage).
- **Serving**: Vite dev proxy → `127.0.0.1:8000` in dev; in prod either (a) backend mounts `workspace/dist` at `/workspace/` (small `api/main.py` change, deferred) or (b) standalone `vite preview`/static server on another localhost port — both keep `frontend/` frozen.
- **Isolation rule**: Workspace consumes the API only; zero imports from `frontend/src`; shared nothing except the OpenAPI contract.

### Phased plan (aligned to spec Fase 0–7)

| Phase | Scope | Backend work needed first |
|---|---|---|
| **Fase 0** ✅ | This audit | — |
| **Fase 1 — Scaffold + Auth + Shell** | `workspace/` Vite app, login (cookie or Bearer), app shell w/ module nav (Earn/Invest/Manage/Agents/System), design tokens from `docs/OWNEX_DESIGN_SYSTEM.md`, health badge from `/api/health` | Fix CSRF cookie readability; decide canonical auth router (`auth.py` vs `auth_users.py`) |
| **Fase 2 — Earn read-only** | Sources list/status (`/api/discovery/sources/*`, `/api/infinite-sources`, `/api/vault/platforms`), WorkBank browser (`/direct-work/workbank*` — **add `require_session` first**), opportunity feeds (`/api/opportunity-intelligence/*`, `/api/agent-bounties/opportunities`), daily brief | Mount/normalize a canonical opportunities read-model (recommend new `/api/workspace/*` facade over the 4 existing surfaces rather than editing them) |
| **Fase 3 — Earn actions + Deliveries + Payouts + Notifications** | WorkBank deliver prepare/approve (human gate), auto-submit approvals (`/api/auto-submit/*`), reports pipeline, bank-payout status, unified notification inbox | Build **Notification Engine** persistence + category mapping on top of EventBus (spec §1); add `require_session` to `direct_work`/`fiverr`/`agent_bounties_dashboard`/`zero_barrier` |
| **Fase 4 — Invest read-only + Conexiones** | Balances/positions across crypto/defi/atlas/odyssey/investment snapshot; connection-manager account cards; reconciliation state | Add missing AR broker adapters (IOL/PPI first per ANNEX); unified patrimonio endpoint or client-side aggregator with `DataProvenance` labels |
| **Fase 5 — Manage** | Ledger view (`/api/financial/ledger`), budgets/transactions (`/finance/*`), capital dashboard (`/api/capital/*`), financial-hub KYC/docs/tax | Resolve ledger duplication (pick `cores/ledger` canonical); mount or replace `/api/manage`; add `require_session` to `/finance` |
| **Fase 6 — Agents/Devin** | Agent pipelines + events stream, execution queue + approvals, Devin task launcher (`/devin/*`), terminal WS (`/api/ws/terminal`) embedded | Devin session manager (persistent tasks, streaming via WS, cancel); expose autopilot job state (`~/.ownex/*/jobs`) via API |
| **Fase 7 — Hardening** | Secrets masking, audit log UI, human-gate enforcement for all financial POSTs, E2E tests | Mask `/api/core/secrets/{key}` values by default; gate trading/order endpoints behind `execution_queue` approval; security review of root-mounted routers |

**Backend facade recommendation**: rather than having the frontend call 150 routers directly, add a thin `api/routers/workspace.py` (`/api/workspace/*`) that composes canonical read-models per module. This isolates the new UI from the router sprawl and gives Fase 1-7 a stable contract while legacy routers stay frozen.

---

## Appendix — verification notes

- Endpoint inventory: mechanical extraction of `@router.<method>` decorators → 1,516 hits; router prefixes read from each file's `APIRouter(prefix=...)`. Routes defined via `app.get` directly in `api/main.py` (health, status, root) listed separately.
- Mount status: verified against `api/main.py` include_router list + `core/app_registry.py` (`apps/*/manifest.py` → `/api/{app_id or router_prefix}`). `core/manage/api.py` confirmed **not imported/mounted** anywhere.
- UNVERIFIED items: canonical auth system choice; whether `alembic/` or `database/migrations/` is the live migration path; full provider coverage inside `connection_manager`; whether the Tauri bundle disables CSRF via env not found in `start_backend.py`; per-endpoint pagination; `api/investment_main.py` vs `investment.router`/`investments.router` overlap resolution at runtime.
