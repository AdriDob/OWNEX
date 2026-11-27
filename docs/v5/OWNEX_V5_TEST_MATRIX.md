# OWNEX V5 — TEST MATRIX (as of OLEADA 1)

| Flow | Coverage | Evidence | Status |
|---|---|---|---|
| Discovery→Eligibility→Ranking→Prepare | unit+integration | tests/test_task_classifier.py (22), test_live_pipeline.py, test_live_eligibility_mapping.py — 109 pass post-agent | UNIT_TESTED |
| Payment evidence→PAYMENT_CONFIRMED→CAPITAL_AVAILABLE→snapshot | unit+integration | tests/test_economic_events.py, test_economic_orchestrator.py, test_economic_wiring.py (12) — 40 pass; wired at payment_trail PAID, live_pipeline record_external_status, /live/revenue paid | UNIT_TESTED |
| Live-order fail-closed | unit | tests/test_live_execution_gate.py (13), test_connection_permissions.py (14) | UNIT_TESTED |
| Adapter order gates (ccxt/futures/forex/arb/polymarket) | unit | tests/test_live_execution_gate.py — 13 tests: blocked without LIVE_ORDER + testnet/practice exemptions | UNIT_TESTED |
| Paper trading executor | none found | audit: no test exercises PaperTradingExecutor | GAP |
| E2E cross-domain flows A/B/C | tests/test_e2e_flows.py | 10 tests + idempotency assertion — all pass | UNIT_TESTED |
| Persistence/migration (OWNEX_DATA_DIR) | e2e Flow C (4 tests) + infra agent verification | paper wallet path, TradingStore lazy dir, freqtrade/hummingbot adapter dirs, risk_guardian job — all fixed; test_investment isolation fixed (OWNEX_DATA_DIR pinned by api.main import) | UNIT_TESTED |
| Frontend↔API wiring | manual + build | DecisionsCenter.vue + Capital tabs wired; `npm run build` + biome clean; `/decision` root-mount fixed (backend.ts + vite proxy + spa_fallback guard) | VERIFIED_BUILD |
| Smart-contract audit pipeline | forge suite 315/315 + slither triaged (Morpho workspace) | external repo, reproducible | VERIFIED (one-off) |

Baseline suite: 6,577 collected → **final: 6,554 passed / 0 failed / 21 skipped / 2 xfailed** (5m24s). Intermediate run had 9 failures, all diagnosed and fixed: 2 economic_wiring (pre-dedup-fix) + 7 test_investment ordering flake (root cause: api.main pins OWNEX_DATA_DIR=~/.ownex at import → shared investment state; fixed via per-test override).
