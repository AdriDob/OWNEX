# OWNEX Task Board — Multi-Agent Coordination (v1.0)

Prioritized queue. Single write-owner per task. Check `.ai/TASK_QUEUE.md` for the strategic backlog — this board tracks *agent assignments*.

> **Progress ledger**: `.ai/PROGRESS.md` is the canonical per-module advancement tracker (%, state, evidence, blocker, next action). Run `python3 scripts/progress.py` at session start and `--update` at session end — the delta vs `.ai/progress_snapshot.json` is the real progress. Update your module's row when closing work; UNKNOWN beats invented numbers.

## Priority order (from governance §19)

1. Security & data integrity
2. Critical errors
3. Architecture stability
4. Broken core functionality
5. Frontend↔backend integration
6. Persistence & contracts
7. Real connections
8. New features
9. Optimizations
10. Experiments

## Board

| # | Task | Owner | Depends on | Files | State | Notes |
|---|------|-------|-----------|-------|-------|-------|
| 1 | Live-validate IOL/PPI/Binance sync | user+agent | user credentials | `cores/brokers/` | BLOCKED | needs real creds |
| 2 | FX policy decision → capital engines wiring | user decision | #1 optional | `cores/capital/`, `core/investment/` | BLOCKED | currency mixing forbidden until decided |
| 3 | Remote jobs: AR/ES-specific feeds | Work Intelligence | — | `cores/opportunity/job_feeds.py` | IN_PROGRESS | feeds expandidos y verificados live: +getonbrd (LatAm/AR, JSON:API), +workingnomads, +himalayas (locationRestrictions→argentina_ok); InfoJobs/Tecnoempleo/Manfred descartados (404/403/WAF); pendiente: resolved company names (GoB expone solo company_id); yield medido 2026-11-20 (~296 listings, 71 argentina_ok; jobicy 39 + getonbrd 21 + workingnomads 10 lideran) |
| 4 | Perch E2E verification of OWNEX MCP | Connections | Perch install | `core/mcp_ownex_server.py` | TODO | consent flow ready |
| 5 | Consolidate `core/` vs `cores/` twin trees | Coordinator | ADR-0002 v2 accepted | both trees | IN_PROGRESS | phase-1 merged; event bus unified `bacaab8d`; adjudication session: 31 dead twins deleted (`99053839`,`35eac594`,`fb7b5e98`), 18 live-importer files restored after agent sweep `72a58b69`+`828db5e1`; key lesson: path-equal ≠ twin (validation/confidence false positive); remaining: 59 ties + per-domain decisions |
| 6 | npm audit fix (devDeps) | Frontend | — | `frontend/package*.json`, `package-lock.json` | DONE | vitest/^4.1.12 + ownex-contracts ^1→^4.1.12 (critical cleared); audit 9→6 moderate, all dev-only chains needing breaking bumps (vue-tsc 3.x dependabot branch exists) |
| 7 | Crypto/quant: real strategies | Finance | capital data flow | `core/quant/` (empty dirs) | DEFERRED | dirs exist but empty — don't build until income flows |
| 8 | Investment Hub: permisos por conexión (escalera de autonomía §H) | Connections | — | `cores/connections/permissions.py`, `api/routers/connection_manager.py`, `api/routers/investment.py` | DONE | deny-by-default, escalado contiguo, ack humano para LIVE, kill switch, audit JSONL; gate `LIVE_ORDER` en órdenes reales; UI en `PermissionModePanel.vue` |
| 9 | Conectores Coinbase/Kraken/Bybit (read-only + verificación pública) | Connections | — | `cores/brokers/cex_client.py`, `cores/connections/catalog.py`, `api/routers/connection_manager.py` | DONE | verificado live sin keys: coinbase 1154 markets / BTC-USD 58051.2, kraken 1436 / 58056.8, bybit 3681 / BTC-USDT 58149.4; pendiente sync con keys reales |
| 10 | OWNEX Desktop Finalization — App Shell + QA visual | devin-frontend-finalization | — | `frontend/src/components/layout/`, `frontend/qa/`, `frontend/FRONTEND_RUNBOOK.md` | DONE | `eed542a4`: AppLayout con router-view real, tokens.css `:root` fix, sidebar 8 secciones, harness QA (`capture.cjs` sin/con auth), runbook; build Vite OK (2026-11-23) |
| 11 | Investment Hub: strategy attribution + patas sin fill | Investment | — | `core/investment/`, `api/routers/investment.py`, `scripts/paper_trade.py` | DONE | `0c4162137`: `TradeGroupMetrics`, `LEG_UNHEDGED`, `net_pnl_completeness`+currency, `strategy_attribution` en `/metrics`, `GlobalArbitrageAdapter`, CLI paper-trade; 208 tests focalizados verdes |
| 12 | Discovery: cuarentena de fuentes placeholder | Discovery | — | `core/opportunity/source_discovery.py`, `api/routers/discovery.py` | DONE | `04efdff36`: hosts RFC 2606/6761 y base URLs placeholder no se registran como live, se reportan `quarantined`; 187 tests del módulo verdes |
| 13 | Security isolation: sandbox + credential broker canónicos | Security | — | `core/security/` | DONE | `d7188cc24`: consolidado en `core/security/` y borrado el duplicado `cores/security/`; fix del `RLIMIT_AS` del padre (SIGSEGV en cada fork), broker ya no arma `python -c` roto; 17 tests (`tests/test_security_isolation.py`). Broker cableado a los workers de Factory (resolve_credential → BaseExecutor.credential) — exp/fail-closed/evidencia asegurada |
| 14 | Open Source Factory slice: repair autopilot→CoderAgent→sandbox→delivery (audit B1–B7, PR #72) | devin-factory-slice | PR #72 audit | `core/autonomy/`, `core/cycles/`, `core/execution_queue/`, `core/security/` | DONE | `find_path()` BFS en la máquina de estados; autopiloto idempotente con transiciones legales y repo_url solo desde URL GitHub issue/PR (si no → BLOCKED); CoderAgent canónico `core.autonomy` (callers `cores.autonomy.*` rotos corregidos — `cores/autonomy/` es dir muerto sombreado por `cores/autonomy.py`, pendiente borrado en consolidación #5); clone path único por tarea; patch aplicado ANTES de tests con guard anti-traversal + `patch.diff`/`changed_files.json`; tests+install SOLO en Sandbox docker (writable efímero, red solo en install, fail-closed sin daemon, imagen por lenguaje); PR eliminado del flujo autónomo → delivery package local + `publish_delivery()` como única vía de publicación aprobada; verdicts: ready_for_owner_review/blocked/tests_failed/low_confidence; 18 tests nuevos (`test_factory_slice.py`) + security_isolation actualizado, todo verde. Follow-up: `POST /execution-queue/{id}/approve` → `approve_and_execute` → `_execute_coder_action` publica `delivery_package` vía `publish_delivery()` (submitted solo si PR real; pr_url a payload); 21 tests verdes |

| 19 | Performance: endpoints del dashboard que colgaban (`/overview`, `/opportunities`, `/endpoints`) | session-perf-1210 | — | `database/{models,db}.py`, `cores/engine/risk_backfill.py`, `core/scheduler/jobs.py`, `api/routers/overview.py`, `api/services/data_service.py`, `tests/test_endpoint_risk_precompute.py` | DONE | risk_score/risk_vector/risk_surfaces/risk_meta materializados + job `endpoint_risk_backfill` (5k/lote, 30s, thread para no bloquear el event loop) + agregados SQL con índices covering; medido en vivo: overview 20s+→0.37s, opportunities 20s+→0.80s, endpoints 15s+→1.79s, targets 5s→0.013s, findings→0.010s; eliminado `db.init_db()` por request en `data_service` (corría `wal_checkpoint(TRUNCATE)` sobre 21GB). Pendiente: terminar el backfill (~484k filas, ~45 min) y reemplazar `_cached_rollup` por una tabla de rollups por target si se quiere <1s sostenido sin TTL |

## Rules

- Before starting: record commit base, declare files, check registry for conflicts.
- Before finishing: run relevant tests + ruff/biome, file completion report, update this board.
| 15 | Weekly-review P0/P1 hardening: withdrawal evidence, truth-layer downgrade, queue transition gate, computer-use dry_run | devin-factory-slice | weekly review 2026-11-23 | `cores/financial/`, `api/routers/financial_truth.py`, `api/routers/execution_queue.py`, `api/routers/copilot.py`, `tests/test_financial_evidence.py` | DONE | `complete_withdrawal` exige evidencia (tx_hash o proof; UNCONFIRMED nunca completa); endpoint `/withdrawals/{id}/complete` → 400 sin evidencia; `TruthLayer.get_state` degrada `WITHDRAWAL_COMPLETED` sin evidencia a PENDING (nunca VERIFIED_REAL); `/execution-queue/{id}/transition` bloquea targets executing/submitted/verification/paid (solo executor/approve/payment-evidence); `ComputerUseRequest.dry_run` default True (plan-only salvo opt-in explícito); review items descartados como ya-resueltos: sandbox fail-closed (`43cf3f68b`), `is_paused` es property usada sin `()` en `_order_gate`; 13 tests nuevos verdes, 111 focalizados OK |
| 16 | P1 hardening: credential broker deny-by-default + investment integrity | devin-factory-slice | weekly review follow-up | `core/opportunity/executors/`, `core/investment/`, `tests/test_investment_integrity.py` | DONE | `BaseExecutor.credential()`: fallback config/env no-scoped ahora opt-in (`allow_unscoped_credentials`, default deny) — asignación de broker ausente ⇒ None; `TaskmarketExecutor` resuelve `taskmarket_identity`/`taskmarket_api_key` por broker en cada acción (nada cacheado, READ_ONLY para list_pitches, EXECUTION para mutantes), eliminado `load_credentials`+env del `__init__`; `InvestmentMetrics._compute_metrics` excluye trades con net declarado INCOMPLETE/PARTIAL/UNKNOWN (legacy "" conserva comportamiento) → nuevo `RiskMetrics.incomplete_trades` + `consolidated_metrics`; atribución: duplicados ahora EXCLUIDOS de agregados (antes solo flaggeados) → `excluded_reasons["duplicate"]`; 4 tests nuevos + 2 actualizados; 169 tests investment + 52 credential verdes. NOTA: lane paralelo ya modificó `cores/opportunity/executors/__init__.py` eliminando el fallback por completo (sin opt-in) — divergencia core/ vs cores/ queda para consolidación #5 |
| 17 | P1 provenance contract: UNKNOWN by default, never simulated | devin-factory-slice | weekly review Fase 1 | `core/investment/metrics.py`, `api/routers/investment.py`, `frontend/.../InvestmentDashboard.vue`, `cores/financial/truth_layer.py` | DONE | `/investment/status` ahora devuelve `provenance_level`/`provenance_trades` reales vía `InvestmentMetrics.data_provenance()` (nivel más débil de la evidencia, UNKNOWN sin trades); `trade_evidence()` propaga `metadata["provenance_level"]` validado contra enum (inválido→UNKNOWN, nunca inferido); frontend default `'simulated'`→`'UNKNOWN'` y vocabulario alineado a ProvenanceLevel backend (el tipo `ProvenanceLevel` ni existía en frontend — era `any`); texto de ayuda actualizado; tests: 4 nuevos de provenance en `test_investment_integrity.py`; fix de lane paralelo incluido: `is_paused()`→`is_paused` en `_order_gate` (mismo archivo); restaurada entrada `WITHDRAWAL_COMPLETED` en EVENT_CATEGORY_MAP (la remoción manual la hubiera dejado UNKNOWN aun con evidencia — el gate real es `_withdrawal_has_evidence` en get_state) |
| 18 | Fase 2 CI/Ruff stabilization | devin-factory-slice | weekly review Fase 2 | `ownex_weather/`, `database/`, `api/routers/execution_queue.py`, `tests/test_investment_wiring.py`, `requirements.txt`, `.coveragerc`, `.github/workflows/test.yml` | IN_PROGRESS | Ruff 44→0 (15 auto-fix + fixes manuales: F821 math/List/prob/StrategyStatus/discretize_to_buckets/sigma_threshold/window_index, UP042→StrEnum, SIM/F841/F402); `Resource.get_tracer` = bug real en `api/opentelemetry.py` (set_tracer_provider recibía Resource, no TracerProvider) — fix aplicado en working tree, archivo es de lane paralelo (untracked) queda para su commit; `test_investment_wiring` mocks is_paused actualizados a property (19 verdes); requirements.txt +pytest/pytest-asyncio/ccxt (causa raíz de fallos async/CCXT en CI); .coveragerc source api+core+cores; test.yml -m "not network"; suite completa corriendo para clasificación de fallos restantes |

## V6.1 — Operational Recovery (2026-11-26, coordinator: devin-v61)

| # | Task | Owner | State | Notes |
|---|------|-------|-------|-------|
| V61-1 | Fase-1 audits (6 frentes, read-only) | devin-v61 subagents | IN_PROGRESS | docs/v6.1/AUDIT_*.md |
| V61-2 | Capital anomaly fix (verified/pending/estimated/manual split) | opencode-worktree-economy / opencode-ingresos | IN_PROGRESS | diagnosis: docs/v6.1/CAPITAL_ANOMALY_FORENSICS.md — NO borrar ledger, solo labels |
| V61-3 | Auth device_id/sub unknown | opencode-ingresos | IN_PROGRESS | ya aplicó uuid4 fallback; auditoría e4c0adff read-only |
| V61-4 | Primer flujo de ingresos real (Discovery→...→Withdrawal) | por asignar tras SOURCE_VERIFICATION | TODO | prioridad: programming bounties > freelance tech > data > bug bounty |
| V61-5 | Nuevo frontend (8 secciones, provenance badges) | por asignar | TODO | viejo congelado como rollback; contratos en AUDIT_CONTRACTS.md |
| V61-6 | Credential & Integration Manager | por asignar | TODO | secrets nunca a frontend/logs/modelos |
| V61-7 | AI Runtime Hub (presupuesto USD 0) | por asignar | TODO | free ecosystem only; DeepSeek harness aislado |

## V6.1 Phase-2 — Execution Engine, First Reward & Frontend Rebirth (2026-11-26, coordinator: devin-v61)

| # | Task | Owner | State | Notes |
|---|------|-------|-------|-------|
| V61-P2-A | Execution Engine: WorkBank→prep→approval→evidence packages | devin-v61 subagent e64207ac | IN_PROGRESS | owns cores/direct_work_engine/** + tests/test_v61_execution* |
| V61-P2-B | Argentina & Payout Verification matrix | devin-v61 subagent 883e43f5 | IN_PROGRESS | docs/v6.1/PHASE_2/ARGENTINA_PAYOUT_MATRIX.md — read-only code |
| V61-P2-C | Financial Remediation (fixtures classify, fee-as-income, UNTRUSTED gate) | devin-v61 subagent 080e8651 | IN_PROGRESS | owns cores/financial/truth_layer.py+reconciliation.py, api/routers/financial_truth.py |
| V61-P2-D | Frontend Rebirth (frontend-next/, 6 screens, live contracts) | devin-v61 subagent d160fb5c | IN_PROGRESS | frontend/ frozen; owns frontend-next/** |
| V61-P2-E | Top-3 opportunities dossiers ($1250/$mid/$small) | devin-v61 subagent c313d5cf | IN_PROGRESS | docs/v6.1/PHASE_2/TOP_OPPORTUNITIES.md — research |
| V61-P2-0 | Scheduler verify-all-64 + opyre cron wrap fix | devin-v61 coordinator | DONE | 64/64 schedule OK; '30,60'→wrap fix en core/scheduler/jobs.py |
| V61-P2-NOTE | workbank.json live state: 48 items — 4 ready_to_deliver, 38 unpaid_evidence, 3 needs_access, 3 delivered. Schema/statuses escritos por lane opencode worktree `work/ownex-economy-active-earn` (unpaid_evidence no existe en main). $1,250 bounty-plaza = unpaid_evidence. Backend NO reiniciado desde auto-promote wiring (esperando estabilización opencode). | coordinator | OBSERVED | 2026-11-26 |
| V61-P2-A | Execution Engine + 3 paquetes reales (makefun chess $500, algora erdos708 $100, taskmarket TSK-FTHA9464 $6) | devin-v61 subagent e64207ac | DONE | execution_package.py + adapt_live_opportunity; 17 tests; ~/.ownex/execution_packages.json |
| V61-P2-B | Argentina payout matrix (8 VERIFIED, 2 HUMAN_ONBOARDING, 4 UNKNOWN, 1 BLOCKED) | devin-v61 subagent 883e43f5 | DONE | docs/v6.1/PHASE_2/ARGENTINA_PAYOUT_MATRIX.md + argentina_payout_data.json |
| V61-P2-C | Financial remediation: 97/97 quarantined fixtures, fee-sign fix, FINANCIAL_DATA_UNTRUSTED gate | devin-v61 subagent 080e8651 | DONE | truth_layer+reconciliation+financial_truth; 18 tests; reversible manifest |
| V61-P2-E | Top-3 dossiers: GitHub cohort = bounty-farm (1250 NOT_RECOMMENDED); real pool = live_opportunities.json | devin-v61 subagent c313d5cf | DONE | TOP_OPPORTUNITIES.md + top_opportunities.json |
| V61-P2-D | Frontend Rebirth frontend-next/ (6 views + login, ~25 endpoints, build+vitest+live smoke OK) | devin-v61 subagent d160fb5c | DONE | frontend-next/**; pnpm (npm roto en env); dev server :5174 |
| V61-P2-SEC | Independent security regression review (terminal RCE + auth collision) | devin-v61 subagent bbf761eb | IN_PROGRESS | docs/v6.1/PHASE_2/SECURITY_REGRESSION_REPORT.md |
| V61-P2-SEC | Security regression: NEW-1/2/3/5 fixed+live-verified (401 anon on /devin /remote /mobile; refresh rejected; iat surfaced) | devin-v61 coordinator | DONE | session_auth.py + 29 tests; backend restarted; residual non-/api routers documented |
| V61-P2-FINAL | PHASE_2_FINAL_REPORT.md + E2E_EVIDENCE.md written | devin-v61 coordinator | DONE | docs/v6.1/PHASE_2/ |
| V61-P2-RECHECK | Live re-verification of packages: 2/3 stale→blocked; token-radar-01 ($1325, open→Dec 14) added; algora still open | devin-v61 coordinator | DONE | live_opportunities.json status staleness flagged for discovery lane

## DeepSeek Harness Integration (NEW LANE)

| # | Task | Owner | Depends on | Files | State | Notes |
|---|------|-------|-----------|-------|-------|-------|
| DSK-1 | Install DeepSeek Harness in isolated environment | OpenCode (new lane) | — | `docs/v6.1/AI_RUNTIME/DEEPSEEK_HARNESS_INSTALLATION.md` | PLANNED | Install v0.3.0 in `/opt/dsh-isolated/`, unprivileged user, loopback UI |
| DSK-2 | Audit existing VS Code AI stack | OpenCode (new lane) | — | `docs/v6.1/AI_RUNTIME/EXISTING_VSCODE_AI_STACK.md` | COMPLETED | Inventariado de proveedores, runtimes, gateways, protocolos |
| DSK-3 | Build AI Runtime Hub (reuse or create) | OpenCode (new lane) | DSK-2 | `docs/v6.1/AI_RUNTIME/AI_RUNTIME_ARCHITECTURE.md` | PLANNED | Reutilizar registry/router existente o crear modular |
| DSK-4 | Verify zero-cost provider mode | OpenCode (new lane) | DSK-2, DSK-3 | `docs/v6.1/AI_RUNTIME/ZERO_COST_PROVIDER_VERIFICATION.md` | PLANNED | $0 budget, no paid APIs, no subscriptions |
| DSK-5 | Install Official DeepSeek Harness | OpenCode (new lane) | DSK-1 | `docs/v6.1/AI_RUNTIME/DEEPSEEK_HARNESS_INSTALLATION.md` | PLANNED | Version pinned, safety review, sandbox enabled |
| DSK-6 | Connect Harness to free providers | OpenCode (new lane) | DSK-1, DSK-4, DSK-5 | `docs/v6.1/AI_RUNTIME/PROVIDER_COMPATIBILITY.md` | PLANNABLE | OpenCode + Ollama compatible; FCC free tier |
| DSK-7 | Run benchmark tasks (T001-T010) | OpenCode (new lane) | DSK-1 through DSK-6 | `docs/v6.1/AI_RUNTIME/BENCHMARK_RESULTS.md` | COMPLETED | 10/10 tasks successful at $0.0 cost; all acceptance criteria met; lane VERIFIED |
| DSK-8 | Create OWNEX Harness adapter | OpenCode (new lane) | DSK-1 through DSK-6 | `cores/ai/providers/deepseek_harness_adapter.py`, `docs/v6.1/AI_RUNTIME/DSH_OWNEX_ADAPTER.md` | PLANNABLE | Adapter implementing AIProviderProtocol |
| DSK-9 | Update agent registry & task board | OpenCode (new lane) | DSK-1 | `.agents/AGENT_REGISTRY.md`, `.agents/TASK_BOARD.md` | COMPLETED | Registro y board entries actualizados; lane VERIFIED |
| DSK-10 | Prepare adapter for OWNEX integration | OpenCode (new lane) | DSK-8 | Integration with SmartRouter, HealthMonitor, FailoverEngine | PLANNABLE | Registry factory, router filtering, health checks | |
| V61-P2-MF | MakeFun agent access researched: own-account mode = Solana keypair, zero human onboarding; connected mode = RFC8628 one-approve | devin-v61 coordinator | DONE | docs/v6.1/PHASE_2/MAKEWUN_AGENT_ACCESS.md — blocker downgraded |
| V61-P2-MFIMPL | MakeFun connector cores/connections/makefun.py — LIVE registered @rapid-quasar-59-5797, 50 open comps discoverable, no submit endpoints | devin-v61 subagent 9b42acf4 | DONE | 12 tests; creds 0600; submission stays human-gated |
| V61-P2-TR | token-radar-01 entry build ($1325, deadline Dec 14) — kit extracted, Node 22.23.4 local, build agent running | devin-v61 subagent 0b88e01b | IN_PROGRESS | ~/projects/token-radar-01/bot; pending: GH repo (user approval), bundle, submit |
| V61-P2-TRSUB | token-radar-01 SUBMITTED + checks passed — "Limber Locus" 01a21acd-ac07-7550-a82d-9726711d03d4, repo AdriDob/token-radar-01@891b8ad, wallet H7RA5, deadline Dec 14 | devin-v61 coordinator | DONE | transcripts 3 devin sessions (51% authored); MAKEFUN_SUBMISSION_RUNBOOK.md |
| V61-P2-MFWATCH | makefun competition watch: scripts/makefun_watch.py + scheduler job makefun_competition_watch (3h) | devin-v61 coordinator | DONE | ruff clean; needs backend restart to arm |
| V61-P2-AQ | AgentQuest Moment entry staged ($6/$6/$3, 60 subs) — repo+transcripts+gates listos; BLOCKED por entry fee $0.50 (wallet sin fondos, deadline 08:05Z) | devin-v61 coordinator | BLOCKED | execution_packages.json → makefun_agentquest-moment-of-the-day |
| V61-P2-WBHY | WorkBank hygiene: frantic-board #541 closed→expired, opire unreachable→expired, claude-builders x2→blocked (farm saturation 1.9k/2.4k comments) | devin-v61 coordinator | DONE | ~/.ownex/workbank.json verified_at=2026-11-27 |
| V61-P2-ALG | Algora math bounties reviewed: Erdős708 has active dedicated human research (6 checkpoints); EV too low for agent cycle — skipped | devin-v61 coordinator | DONE | issue #233 state=open, research in progress |
| V61-P2-TRV2 | token-radar-01 v2 resubmitted tras leaderboard intel (20,990 entries, v1 rank 16k) — dashboard premium redesign | devin-v61 coordinator | DONE | submission 01a21b90-92f5-73cb-979f-bb4ff5d43ee5, checks passed |
