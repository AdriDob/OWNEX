# OWNEX V5 — ROADMAP (living)

## OLEADA 0 — Bootstrap ✅ DONE
- Baseline audit, git state, protected files, 6,516-test baseline (running), agent map.

## OLEADA 1 — Parallel fronts ✅ DONE
- [x] Income: eligibility gate + competition-aware ranking (109 tests)
- [x] Security: fail-closed all real-order paths + 13 adapter-gate tests
- [x] Honesty: memecoin fake-executed fixed; TRADING_MODE honored
- [x] Economy: EconomicEvent wiring complete (payment_trail PAID, live_pipeline, API) + idempotent CAPITAL_AVAILABLE
- [x] QA: E2E flows A/B/C green (tests/test_e2e_flows.py, 10 tests)
- [x] Frontend: DecisionsCenter.vue (/decisions) + Capital 5 tabs wired; build clean
- [x] Infra: persistence gaps fixed (wallet, TradingStore, adapter dirs) + risk_guardian job real check
- [x] Security Audit domain: Morpho contest fully audited — 315/315 tests, 0 findings, package ready
- [x] Full suite: 6,554 passed / 0 failed (test_investment isolation root-caused & fixed)

## OLEADA 2 — Integration ✅ DONE (core)
- [x] E2E flows 1-3 green in tests/test_e2e_flows.py.
- [x] Decision/economy/income states surfaced in Command Center (Decisions Center + Capital tabs).
- [x] /decision root-mount fixed end-to-end (backend.ts, vite proxy, spa_fallback).
- [ ] Reconciliation: PaymentTrail ↔ RevenueLedger ↔ EconomicEvent consistency check — PARTIAL (wired at call sites; RevenueLedger.record_amount direct callers bypass events — documented gap).

## OLEADA 3 — Controlled autonomy (LATER, needs approval gates)
- Scheduled discovery scans; autonomous workspace prep for AUTONOMOUS_READY only.
- NO auto submissions/payments — human approval stays.

## OLEADA 4 — Supervised integral test
- Full system walkthrough with read-only real data + paper trading.

## OLEADA 5 — Expansion
- More contest platforms (Sherlock/Code4rena need API keys — human), Node 24 for JS bounties, BYMA/Cedears coverage, Decisions-driven prioritization.

## Immediate next actions (post-OLEADA-1)
1. Collect agent results; run full suite; fix regressions.
2. Independent review of fail-closed patches (Security Reviewer role).
3. Wire `/api/discovery/live/task-queue` eligibility fields into frontend (agent may have covered via ownexData — verify).
4. PaperTradingExecutor test gap → add tests.
