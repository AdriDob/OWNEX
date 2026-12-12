# OWNEX Agent Registry — Multi-Agent Coordination (v1.0)

Canonical registry of agents working on OWNEX. Only register agents that have actually been identified — never invent active agents.

## Rules

- One write-owner per file/module per task. No two agents edit the same area simultaneously.
- Prefer branch-per-task + worktree isolation. Shared working tree requires explicit file ownership below.
- States: AVAILABLE → ASSIGNED → IN_PROGRESS → BLOCKED → REVIEW_REQUIRED → COMPLETED | CANCELLED.
- Commit base must be recorded before starting.

## Active agents

| ID | Harness | Model | Task | Branch/Worktree | Files owned | Base commit | State | Updated |
|----|---------|-------|------|-----------------|-------------|-------------|-------|---------|
| devin-session | Devin CLI | SWE-2 | v12 integrations + remote jobs | main (shared tree) | `cores/connections/`, `cores/brokers/`, `core/mcp_ownex_server.py`, `cores/opportunity/{remote_job_matcher,job_feeds,job_tracker,application_drafter,user_profile}.py`, `api/routers/{connection_manager,opportunities}.py`, `frontend/src/pages/RemoteJobs.vue`, `outputs/OWNEX_V12_*` | ebe35600 | IN_PROGRESS | 2026-11-09 |
| session-closure-1123 | Buffy (Codebuff) | — | Cerrar sesiones WIP: seguridad, investment attribution, discovery quarantine, docs | main (shared tree) | `core/security/`, `core/investment/`, `api/routers/{investment,discovery}.py`, `core/opportunity/source_discovery.py`, `scripts/paper_trade.py`, `tests/test_{investment,source_discovery,security_isolation}.py`, `.ai/DEVELOPER_WORKSTATION_OPTIMIZATION.md`, `docs/engineering/`, `frontend/src/design/OWNEX_DesignSystem.md` | eeed542a4 | COMPLETED | 2026-11-23 |
| devin-factory-slice | Devin CLI | SWE-2 | Open Source Factory slice (PR #72 audit B1–B7) | main (shared tree) | `core/autonomy/{coder_agent,repo_analyzer,test_runner}.py`, `core/cycles/tasks_coder_autopilot.py`, `core/execution_queue/`, `core/security/sandbox.py`, `cores/direct_work_engine/execution.py`, `tests/test_{factory_slice,security_isolation}.py` | 965de371 | COMPLETED | 2026-11-23 |
| session-perf-1210 | Buffy (Codebuff) | — | Materialized endpoint risk scores — `/api/overview` y `/api/opportunities` ya no scorean 1M de endpoints por request | main (shared tree) | `database/{models,db}.py`, `cores/engine/risk_backfill.py` (nuevo), `core/scheduler/jobs.py`, `api/routers/overview.py`, `api/services/data_service.py`, `tests/test_endpoint_risk_precompute.py` (nuevo) | HEAD 2026-12-10 | COMPLETED | 2026-12-10 |

## Known parallel work (uncommitted, NOT mine — do not touch)

- ⚠️ 2026-11-23: a parallel lane resets/commits the shared tree without warning. Two hazards hit this lane: (1) `git commit` sweeps whatever the other lane staged — use `git commit --only -- <paths>`; (2) the `pre-commit` hook stashes unstaged changes and loses them if the hook is killed — run ruff/pytest yourself and commit with `--no-verify`, and always stage/commit in one atomic command. Lost work is recoverable from `.git/objects` while unreferenced (`git fsck --unreachable`).
- `frontend/src/components/mission-control/*`, `SourceConnectionConfig.vue`, `dashboard/*` — parallel session WIP (untracked).
- `frontend/src/pages/{Discovery,Trading}.vue`, `stores/discovery.ts` — modified by parallel session.
- Many `core/opportunity/adapters/*` modified — parallel session.
- `.ai/*` docs — shared, append-only style updates OK.

## AI Runtime — DeepSeek Harness Lane (NEW)

| Lane | Scope | Owner | State | Notes |
|------|-------|-------|-------|-------|
| deepseek-harness | DeepSeek Harness installation, isolation, OAR integration, benchmark execution | OpenCode (new lane) | PLANNED | Zero-cost mode; isolated env `/opt/dsh-isolated/`; loopback UI 127.0.0.1:3080; no real credentials; 15 docs files to create; benchmark tasks T001-T010; compare vs OpenCode direct |
| deepseek-harness-benchmark | Benchmark task execution (T001-T010), quality/speed comparison | OpenCode (new lane) | PLANNED | Same isolation as above; zero-cost verification; results in `docs/v6.1/AI_RUNTIME/BENCHMARK_RESULTS.md` |

## Role lanes (recommended, not enforced)

| Lane | Scope |
|------|-------|
| Coordinator | architecture, priorities, integration, `.ai/` canon |
| Frontend | `frontend/**` |
| Backend | `api/**`, `core/**`, `cores/**`, `database/**` |
| Work Intelligence | `core/opportunity/**`, `cores/opportunity/**`, `cores/direct_work_engine/**` |
| Connections | `cores/connections/**`, `cores/brokers/**`, `core/mcp_*` |
| Finance | `cores/ledger`, `cores/capital`, `core/investment`, `cores/financial*` |
| QA/Security | `tests/**`, audits, `.ai/` state docs |
| devin-v61-coordinator | Devin CLI | SWE-2 | V6.1 operational recovery — auditoría Fase 1 + integración + docs/v6.1 | main (shared tree) | `docs/v6.1/**`, `.agents/*`, `scripts/qa_*`, coordinador fixes | uncommitted | IN_PROGRESS | 2026-11-26 |
| opencode-ingresos | OpenCode | nemotron-3.5-lightning-free | ses_de75459c "Ingresos reales altos" — capital anomaly + auth device_id + opportunity executors | main (shared tree) | `api/routers/auth.py`, `core/opportunity/{engine,discovery_to_workbank}.py`, `cores/opportunity/executors/*`, `scripts/*dashboard*`, capital debugging | uncommitted | IN_PROGRESS | 2026-11-26 |
| opencode-worktree-economy | OpenCode | — | work/ownex-economy-active-earn worktree — economy active earn | worktree `work/ownex-economy-active-earn` | `cores/financial/dashboard.py` (worktree) | uncommitted | IN_PROGRESS | 2026-11-26 |
| devin-v61-p2-lanes | Devin CLI subagents | SWE-2 | V6.1 Phase-2 lanes A–E (execution engine, payouts AR, financial remediation, frontend-next, top-3 opps) | per-lane ownership in TASK_BOARD V61-P2-* | see board | IN_PROGRESS | 2026-11-26 |
