# OWNEX V5 — BASELINE (OLEADA 0)

**Date**: 2026-11-24 · **Repo**: /home/adriel/projects/Rastro · **Branch**: main (uncommitted work in progress — NO commits per policy)

## 1. Git state

- 55 modified tracked files + ~24 untracked entries. Mix of: V4/V4.1/V4.2/V4.3 session work (task_classifier, live_pipeline, economy events/orchestrator, investment _paths, trading store, github_bounties funding gate, payment_trail, global_sources, tests) AND pre-existing user/agent changes (frontend DirectWorkRadar.vue, ownexData.ts, daily_mode, job_feeds, workbank files, docs).
- Untracked protected/historical: `work/ownex-economy-active-earn`, `work/wip-backup-20261123/`, `work/phase-a-audit.patch`, `database/*.bak.gz`, `frontend/qa/*` logs/screenshots, `.quarantine/` (not touched).
- **Protected per rules**: PaymentTrail/RevenueLedger real data, WorkBank 75 frozen records, `.ai/` truth files (read-mostly), no commits/pushes.

## 2. Repo shape

- Backend: FastAPI, `api/routers/` ~100 routers, `core/` (legacy tree) + `cores/` (newer tree) — dual-tree debt known.
- Tests: `tests/` 267 files, **6,516 tests collected** (full suite running at baseline time).
- Frontend: Vue 3 + TS + Tailwind v4 + Vite in `frontend/`.
- Data: SQLite `database/catseye.db` + JSON stores under `OWNEX_DATA_DIR` (canonical per V4) with one-shot migrations (`core/investment/_paths.py`, `cores/trading/store.py`).

## 3. Domain status (verified this session + prior audits)

### Income Engine — PARTIALLY_VERIFIED
- Live pipeline works end-to-end locally: scan → classify → queue → prepare_execution (workspace+clone at pinned commit verified for Cantina contest).
- task_classifier: kind/reward_class/autonomy/queue_category implemented; 92+ tests pass.
- Contest discovery live-verified (Cantina Morpho $400k pool fetched, scope cloned @bbeda7b2).
- Gaps: competition-aware ranking penalty (agent running), eligibility states not yet a queue filter, EconomicEvent not wired to payments.

### Autonomous Work — PARTIALLY_VERIFIED
- prepare_execution produces PLAN.md + evidence packs; audit_contest scope-fetch + pinned clone implemented.
- Morpho audit executed manually + statically: 315/315 forge tests, Slither triaged, 0 validated findings (see workspace FINDINGS_PACKAGE/MANUAL_REVIEW/STATIC_ANALYSIS docs).
- Gaps: no generalized multi-agent finding pipeline; bounty execution blocked on toolchain/deps for JS repos.

### Investment Engine — IMPLEMENTED_NOT_VERIFIED (per prior audit, being re-verified by agent)
- ~20 adapters + trading executors + brokers exist; paper trading verified; real execution paths exist (Polymarket CLOB place_order) — fail-closed audit running.
- Persistence unified under OWNEX_DATA_DIR with migration (250 tests passed earlier).

### Economic Orchestrator — IMPLEMENTED_NOT_VERIFIED
- events.py + orchestrator.py created, 250+ tests pass, but PAYMENT_CONFIRMED not yet wired to real payment flow (agent running).

### Command Center — UNKNOWN (frontend audit running)

## 4. Active background work at baseline

- 6 subagents launched (see OWNEX_V5_AGENT_ASSIGNMENTS.md): economy wiring, polymarket audit, income ranking, investment audit, frontend audit, E2E harness.
- Full pytest baseline running (6516 tests).

## 5. Top risks / blockers

1. **Dual core//cores/ trees** — canonical-component ambiguity; mitigated by CANONICAL_COMPONENTS.md but not enforced.
2. **Real execution paths** — Polymarket CLOB can write if credentials present; fail-closed verification pending (agent).
3. **EconomicEvent unwired** — events exist but PAYMENT_CONFIRMED never fires from real flow (agent fixing).
4. **EV_UNKNOWN everywhere** — no grounded win probabilities; honest but limits prioritization.
5. **External account gates** — Cantina ($30+account), Sherlock/Code4rena/Cantina onboarding = HUMAN_ONBOARDING_REQUIRED.
6. **Test suite size** — 6,516 tests; baseline pass rate being measured now.

## 6. Protected files registry (do-not-touch without approval)

`core/opportunity/payment_trail.py` real store · RevenueLedger store · `work/` · `database/*.bak*` · `.quarantine/` · `.ai/PRODUCTION_RULES.md` · WorkBank frozen records · `data/workspaces/` audit workspaces (evidence).
