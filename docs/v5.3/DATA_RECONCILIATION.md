# DATA RECONCILIATION — residual stores (OWNEX V5.3)

Scope: the residual test contamination identified in V5.2 FINAL_REPORT §9.
V5.2 already rebuilt `trades.jsonl` → `trades_verified.jsonl`
(`scripts/rebuild_trades_verified.py`). This document covers the remaining
stores, the consumer audit, the classification, and what V5.3 changed.

All originals under `~/.ownex/investment/` and repo `data/` were opened
**read-only**; verified derived files are new files written next to them.
Rollback for every derived artifact: **delete the `*.verified.*` file and
the manifest** — consumers then fall back to the original path and the
trust label flips back to `UNTRUSTED`.

## 1. Consumer audit

Grep across `core/`, `cores/`, `api/`, `scripts/` for every reader/writer of
the residual stores.

| Store | Writers | Readers / decision consumers | Test-contamination risk | Trust label needed |
|---|---|---|---|---|
| `~/.ownex/investment/daily_snapshots.jsonl` | `InvestmentMetrics._persist_snapshot` (metrics.py) via `InvestmentManager.snapshot()` (manager.py) — fired on every `/api/investment/portfolio` hit and `strategist` cycle | `InvestmentMetrics._load_history` → only surfaces as `snapshots_count` in `consolidated_metrics()`; no risk/allocation decision reads it | **HIGH content, LOW blast radius** — 28 rows inside the 2026-11-23/24 pytest window; values mirror contaminated allocation state | `REBUILT_FILTERED` / `UNTRUSTED` / `NO_STATE` |
| `~/.ownex/investment/allocation_state.json` | `RevenueAllocationController._save_state`/`_save_config` (allocation.py) — every `allocate_payout`, `deploy_capital`, `record_pnl`, `update_capital` | `RevenueAllocationController._load_state` → `snapshot()`, `get_high_risk_exposure()`, `deploy_capital`, `can_deploy` gating via `InvestmentManager`; `manager.get_status`/`risk_report` figures | **HIGH** — 2 `payout_allocated` events with `source:"test"`, `global_arbitrage` deployed=500/pnl=3.0, capital=10000 all test-written; no production writer of `allocate_payout` exists | `REBUILT_BASELINE` / `UNTRUSTED` / `NO_STATE` |
| `~/.ownex/investment/manager_state.json` | `InvestmentManager._save_state` (manager.py) — pause/resume/deploy/config updates | `InvestmentManager._load_state` → `is_paused`, `is_strategy_paused`, `drawdown_protection`, `_check_risk_limits` deploy gating, `RiskGuardian.check_all_strategies` pause/resume every scheduler tick | **HIGH** — `global_arbitrage.total_deployed=29678.94`, `drawdown_protection=false`, `max_consecutive_losses=10` are test mutations | `REBUILT_BASELINE` / `UNTRUSTED` / `NO_STATE` |
| `~/.ownex/investment/trades.jsonl` | `InvestmentMetrics._persist_trade` | `InvestmentMetrics._load_history` → all metrics/attribution/risk-guardian paths | **CRITICAL** — resolved in V5.2 (407 TEST / 30 paper / 5 ambiguous / 0 real) | `PAPER_ONLY_RECOVERED` / `UNTRUSTED` (V5.2, unchanged) |
| `~/.ownex/investment/trades_verified.jsonl` + manifest | `scripts/rebuild_trades_verified.py` (V5.2) | preferred read+append target via `_paths.trades_path()` | n/a — derived, annotated | `PAPER_ONLY_RECOVERED` |
| `~/.ownex/trading/paper_wallet.json` | `cores/trading/virtual_wallet.py` via `PaperTradingExecutor` (cores/trading/executor.py:414-416, `config.paper_wallet_path`) | `VirtualWallet` balance/ledger for paper trading only | **LOW** — 3 ledger rows, all 2026-07-19 paper buys (USDC/SOL); `performance.total_trades=0`; no test cluster observed | **Audit-only** — owned by `cores/trading/`, outside V5.3 write scope; labeled PAPER by design of `VirtualWallet` |
| `data/execution_queue.json` (repo) | `ExecutionQueueStore._save` — `core/execution_queue/models.py:128` and legacy `core/execution_queue.py:88` (two store impls, same filename) | `ExecutionQueueStore` readers: `core/execution_queue/driver.py` (process/retry/DLQ scheduler jobs), `api/routers/execution_queue.py`, `api/routers/daily_digest.py`, `cores/opportunity/revenue_ledger.py`, `cores/direct_work_engine/payment_pipeline.py`, `core/investment/strategist.py:80` | **HIGH** — 1,076 items; ids like `workflow-test-4`, `e2e-test`, `op-*`, `deliv-1`, `pend-1`; states: 610 ready / 442 discovered / 17 submitted / 4 executing / 2 paid / 1 qualified. Scheduler jobs `execution_queue_process/retry/dlq` (core/scheduler/jobs.py:738-754) will keep transitioning test items | **Audit-only** — owned by `core/execution_queue/`, outside V5.3 write scope; see §5 residual risks |
| `~/.ownex/investment/trades_metrics.jsonl` | none (orphaned) | **zero readers/writers** repo-wide (V5.1 §5 confirmed) | n/a — dead file, richer legacy schema with fixture ids (`uk1`, `z1`, `s1`) | none needed; recommend archive/delete by owner |

## 2. Classification results (actual files, read-only)

Forensic criteria per `docs/v5.1/DATA_FORENSICS.md`: test strategy_ids,
timestamps inside the documented pytest clusters (2026-11-23 21:27 →
2026-11-24 04:28 UTC), `source:"test"` markers, fixture-shaped payloads.

### `daily_snapshots.jsonl` — 123 rows

| Class | Count | Basis |
|---|---|---|
| TEST_CONFIRMED | **28** | timestamps in `2026-11-24T03:*`/`T04:*` — exact pytest burst window (trades forensic cluster C: 03:20/04:09/04:17/04:28); values mirror test allocation state (`total_capital=10000`, fixture deployed totals) |
| APP_OBSERVED | **95** | all other timestamps (2026-08-04 → 2026-11-07) — written by `manager.snapshot()` on real app/dashboard hits, **but values derive from the contaminated allocation state** → kept as observational, never performance |
| AMBIGUOUS | **0** | every line parses and has a timestamp |

### `allocation_state.json`

| Class | Detail |
|---|---|
| TEST_CONFIRMED content | both `events[]` entries (`payout_allocated`, one `source:"test"`, timestamps 2026-11-24T04:17); `strategies.global_arbitrage` position (deployed=500, pnl=3.0, `last_rebalanced` in test window); `total_capital_usd=10000` fixture value |
| REAL_CONFIRMED content | **none** — no production caller of `allocate_payout`/`deploy_capital` exists; the whole file is test-derived |
| Verdict | not reconstructible per-field → replaced by clean **baseline** (empty strategies/events, capital 0.0) |

### `manager_state.json`

| Class | Detail |
|---|---|
| TEST_CONFIRMED content | `active_strategies.global_arbitrage.total_deployed=29678.9365625` (absurd fixture accumulation), `drawdown_protection=false`, `max_consecutive_losses=10` (code default 5), `updated_at` in test window |
| REAL_CONFIRMED content | **none** |
| Verdict | replaced by clean **baseline** (code defaults: empty active, protection on, 5 losses, 15% drawdown) |

## 3. What V5.3 built vs labeled

### Rebuilt (derived verified files, read-only sources)

`scripts/rebuild_residual_verified.py` — same pattern as V5.2: atomic
writes, sha256 of every source in `residual_verified.manifest.json`,
`rebuilt_at` pinned to source mtime (deterministic), `--dry-run` mode.

| Output | Content | Consumer path |
|---|---|---|
| `daily_snapshots_verified.jsonl` | 95 APP_OBSERVED rows, each annotated `_recovery{source_line, classification, original_file, rebuilt_at}`; test-window + unparseable rows excluded and listed in manifest. Rows appended post-rebuild by the live app (no `_recovery`) are **preserved verbatim** on re-runs | `metrics._snapshots_path()` → `_load_history` + `_persist_snapshot` |
| `allocation_state.verified.json` | clean baseline: `total_capital_usd=0.0`, empty strategies/events, `provenance.classification=REBUILT_BASELINE` | `allocation._allocation_file()` → `_load_state` + `_save_state`/`_save_config` (reads AND writes the verified file; original frozen) |
| `manager_state.verified.json` | clean baseline: code defaults, `provenance` block | `manager._state_file()` → `_load_state` + `_save_state` |
| `residual_verified.manifest.json` | per-store source sha256, counts/forensic summaries, notes, rollback instruction | audit only |

Already executed against production (`OWNEX_DATA_DIR=$HOME/.ownex`):
28 test snapshots excluded; both JSON states baselined; originals
sha256-verified untouched.

### Labeled UNTRUSTED until rebuilt (fallback semantics)

- If a verified file is absent, consumers read the original and every
  output carries `data_trust: "UNTRUSTED"`, `data_provenance:
  "untrusted_original"`. If neither file exists: `NO_STATE`.
- `trades.jsonl` keeps the V5.2 semantics unchanged.

### Provenance propagation

- `core/investment/_paths.py`: `daily_snapshots_path/data_trust`,
  `allocation_state_path/data_trust`, `manager_state_path/data_trust`,
  and aggregate `stores_provenance()` covering **all four** consumed
  stores.
- `InvestmentMetrics.consolidated_metrics()` now returns
  `stores_provenance: {trades, daily_snapshots, allocation_state,
  manager_state}` alongside the existing flat trades keys — so
  `/api/investment/metrics`, `risk_report`, `get_metrics`,
  `get_strategy_attribution` consumers all see the labels.
- `InvestmentManager.get_status()` exposes the same `stores_provenance`
  at top level (and inside `summary`).
- UNTRUSTED is a label, never silently upgraded: verified rebuilds carry
  their own honest labels (`PAPER_ONLY_RECOVERED`, `REBUILT_FILTERED`,
  `REBUILT_BASELINE`).

## 4. Tests

`tests/test_residual_stores_v53.py` — 13 tests, all green:

- rebuild: test-window exclusion + `_recovery` annotation, ambiguous
  listing, baseline contents, verified-files-kept-on-rerun, byte-identical
  derived outputs, post-rebuild append preservation, `--dry-run` purity,
  originals sha256 untouched.
- trust labels: UNTRUSTED fallback, NO_STATE, verified labels.
- consumers: metrics reads contaminated snapshots unfiltered+UNTRUSTED
  before rebuild and filtered+REBUILT_FILTERED after; new snapshots
  append to the verified file only; allocation controller loads the
  baseline (empty) and writes only to the verified file; manager restores
  defaults and `get_status()` propagates `stores_provenance`.

Regression: `tests/test_investment.py` + `tests/test_trades_recovery.py`
+ `tests/test_investment_integrity.py` — **181 passed**.

## 5. Residual risks (for owners outside V5.3 write scope)

1. **`data/execution_queue.json`** (1.1 MB, 1,076 items, mostly test ids)
   is read by `core/execution_queue` (driver + scheduler jobs every
   minute/15min/hourly), `api/routers/execution_queue.py`,
   `daily_digest`, `cores/opportunity/revenue_ledger`,
   `direct_work_engine/payment_pipeline`, and
   `core/investment/strategist.py:80`. Test items in `ready`/`queued`
   states will keep being processed by the scheduler. Needs a dedicated
   reconciliation by the execution-queue owner (quarantine + verified
   rebuild or test-isolation fix at the writer).
2. **`~/.ownex/trading/paper_wallet.json`** — paper-only by design
   (`VirtualWallet`), 3 ledger rows from 2026-07-19. No action needed for
   metrics; flagged for completeness.
3. **`trades_metrics.jsonl`** — orphaned dead file with fixture data;
   recommend archive/delete (no consumer).
4. **Two `ExecutionQueueStore` implementations** exist
   (`core/execution_queue.py` legacy flat module and
   `core/execution_queue/models.py` package) resolving the same
   `execution_queue.json` — a canonical-implementation debt item.
5. The 95 APP_OBSERVED snapshot rows are kept but derive from
   contaminated allocation state; they feed only `snapshots_count`.
   If a stricter stance is wanted, delete `daily_snapshots_verified.jsonl`
   and re-run with an empty keep-set — documented, not implemented.
6. Test-isolation root cause (V5.1 §9.3-9.4) is still open: tests that
   construct `InvestmentMetrics`/`InvestmentManager` without
   `OWNEX_DATA_DIR` still append to `~/.orion/investment/`. The verified
   files bound the blast radius for metrics/allocation/manager reads,
   but new test writes keep landing in the originals.

## 6. Rollback

```bash
rm ~/.ownex/investment/daily_snapshots_verified.jsonl \
   ~/.ownex/investment/allocation_state.verified.json \
   ~/.ownex/investment/manager_state.verified.json \
   ~/.ownex/investment/residual_verified.manifest.json
# (and trades_verified.* for a full V5.2+V5.3 rollback)
```

Consumers immediately fall back to the original files and report
`data_trust: UNTRUSTED`. No code change or restart of data is required;
persisted verified-file appends made after the rebuild are discarded with
the file (they were writes to derived state, not to the originals).
