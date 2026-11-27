# DATA FORENSICS — `~/.ownex/investment/trades.jsonl` (OWNEX V5.1)

Investigation only. No data file was modified. Snapshot taken at 442 lines
(file is still growing — tests keep appending).

## 1. Schema

Every record is a flat JSON object written by
`core/investment/metrics.py::InvestmentMetrics.record_trade` (lines 58–101)
and appended by `_persist_trade` (lines 332–338). Fields observed:

`strategy_id, symbol, side, entry_price, exit_price, quantity, pnl, pnl_pct,
fee, duration_hours, won, timestamp, metadata, currency,
net_pnl_completeness`

- `timestamp` is `datetime.now(UTC).isoformat()` — always the *write* time.
- `won = pnl > 0` (derived, metrics.py:93).
- `currency` / `net_pnl_completeness` are only present as keys when the
  caller passes them; older records carry `""` or the key is absent in
  practice (all records have the keys; values are `""` for legacy writes).
- `metadata` is `{}` for test writes; paper-trade writes carry
  `{type: "paper", buy_on, sell_on}`; attribution tests carry
  `{provenance_level: ...}`, `{gross_pnl, slippage}`, `{leg_unhedged: ...}`.

## 2. Timestamp distribution — three distinct clusters

| Cluster | Lines | Window (UTC) | Content |
|---|---|---|---|
| A — "paper" | 1–35 | 2026-08-04 19:03 → 20:26 | `global_arbitrage`, `side=arb`, `metadata.type="paper"` |
| B — integrity s1 | 36–75 | 2026-11-23 21:27 → 2026-11-24 03:16 | `s1` only, 100→110 / 100→90 fixtures |
| C — pytest bursts | 76–442 | 2026-11-24 03:20, 04:09, 04:17, 04:28 | all test strategy_ids, repeated identical payload blocks |

Cluster C repeats the *same payload blocks* at 03:20, 04:09 and 04:17 —
three separate pytest invocations of `tests/test_investment.py` (each run
re-writes ~90 records because the leak is per-process). Cluster B matches
repeated runs of `tests/test_investment_integrity.py`.

## 3. Test-source mapping (exact payload matches)

All non-paper records match test fixtures byte-for-byte on
`(strategy_id, symbol, side, entry, exit, quantity, pnl, pnl_pct, fee)`:

| strategy_id | Count | Source |
|---|---|---|
| `s1` | 92 | `tests/test_investment_integrity.py` `_metrics().record_trade(...)` (lines 69–160: 100→110 COMPLETE/USDT, 100→90 INCOMPLETE, provenance_level EXCHANGE/MANUAL/simulated) + `tests/test_investment.py:447` (100→105 / 100→98) and orion-migrated s1 rows |
| `ccxt_spot` | 95 | `tests/test_investment.py:380-381` (50000→51000 buy, 51000→50000 sell), `:392`-adjacent pnl_chart loop (100→102 ×5/run), attribution tests `:1414,1433,1448,1484` (100→110, fee=1, currency=USDT) |
| `strategy_a` | 75 | `tests/test_investment.py:391-394` — `range(10)` wins + `range(5)` losses per run |
| `strategy_b` | 40 | `tests/test_investment.py:403-406` — 3×(+10) + 5×(−15) per run |
| `strategy_c` | 10 | `tests/test_investment.py:413-414` — 1 win + 1 loss per run |
| `strategy_d` | 30 | `tests/test_investment.py:422-423` — 6×(−5) per run |
| `healthy` | 25 | `tests/test_investment.py:440-441` — 5×(100→103) per run |
| `s2` | 5 | `tests/test_investment.py:449` — ETH 2000→2100 per run |
| `polymarket` | 10 | `tests/test_investment.py:1485` (100→90, currency=USDT) + `:1461` block (100→110 COMPLETE) |
| `global_arbitrage` (non-paper) | 25 | `tests/test_investment.py:1586` (LEG_UNHEDGED 100→0), `:2004-2011` (COMPLETE 100→101 pnl 0.65, gross_pnl/slippage metadata), `:2040` variants |

## 4. Migration overlap with `~/.orion/investment/trades.jsonl`

- `.orion` file: 226 lines. `.ownex` file: 442 lines.
- **`.ownex` lines 1–219 are byte-identical to `.orion` lines 1–219**
  (md5-verified, 219/219 shared). This is the one-shot `copytree` migration
  in `core/investment/_paths.py:28-33` (`data_dir()` copies legacy →
  `$OWNEX_DATA_DIR/investment` on first use).
- `.orion` lines 220–226 (7 `s1` fixture rows, 100→110/100→90, fee=0) are
  **not** in `.ownex` — they were appended to `.orion` *after* the migration
  by test runs where `OWNEX_DATA_DIR` was unset (direct `core.investment`
  imports resolve to `~/.orion/investment`, `_paths.py:26-27`).
- Consequence: the migrated copy already contained test pollution; the
  migration carried it forward, and post-migration test runs kept appending
  to **both** files.

## 5. `trades_metrics.jsonl` vs `trades.jsonl`

- `trades_metrics.jsonl` (123 lines, mtime 2025-11-07... actually Nov 7):
  **orphaned**. A repo-wide grep finds **zero readers and zero writers** in
  `core/`, `api/`, `scripts/`, `tests/`. Schema is a different, richer
  trade-ledger shape (`trade_id`, `gross_pnl`, `verification_status`,
  `provenance_level`, `evidence_refs`) — legacy from an earlier design.
  Sample rows use fixture ids (`uk1`, `z1`, `uf1`, strategy `s1`,
  `created_at: 2024-01-20`) → fixture/test data copied over by the same
  migration. It does not feed `InvestmentMetrics`.
- `daily_snapshots.jsonl` (123 lines) **is** live: written by
  `_persist_snapshot` (metrics.py:340-346) via `manager.snapshot()`
  (manager.py:215-218) on every `/api/investment/portfolio` hit and status
  call. Its rows mirror the polluted state (e.g. `total_pnl` jumps,
  `deployed: 29678.94` for `global_arbitrage` in manager_state).

## 6. Consumers of `trades.jsonl` / `_trade_history`

Load path: `InvestmentMetrics.__init__` → `_load_history` (metrics.py:56,
348-356) reads **every line** into `_trade_history`. Consumers:

| Consumer | Location | What it does with the data |
|---|---|---|
| `get_strategy_metrics` | metrics.py:116-118 | per-strategy RiskMetrics (win_rate, sharpe, drawdown, consecutive_losses, should_pause) |
| `get_all_strategy_metrics` | metrics.py:120-124 | same for all strategy_ids present — including fake `s1`, `strategy_a`… |
| `consolidated_metrics` | metrics.py:284-321 | total_trades, win_rate, **total_pnl** across all records |
| `pnl_chart_data` | metrics.py:323-330 | 30-day P&L chart fed to UI |
| `trade_evidence` / `strategy_attribution` / `data_provenance` | metrics.py:126-201 | API attribution + provenance label |
| `InvestmentManager.record_trade_result` | manager.py:153-211 | write path; calls `get_strategy_metrics` → **auto-pauses strategy** if `risk.should_pause` (manager.py:203-211) |
| `InvestmentManager._check_risk_limits` | manager.py:302-308 | **gates `deploy()`** on `should_pause` / drawdown |
| `InvestmentManager.risk_report` / `get_status` / `get_metrics` / `get_pnl_chart` / `get_strategy_attribution` | manager.py:217-254, 374-387 | status & reports |
| `RiskGuardian.check_all_strategies` / `report` | risk_guardian.py:32-70, 170-200 | **auto pause/resume of real strategies** every scheduler tick |
| Scheduler job `risk_guardian_check` | core/scheduler/jobs.py:582-584 (handler `core.investment.risk_guardian:run_risk_guardian_check`, risk_guardian.py:229-236) | runs every ~15 min |
| `core/full_auto.py` | full_auto.py:107-111 | full-auto cycle invokes guardian |
| API endpoints | api/routers/investment.py:226-236 (`/status` → `data_provenance`), 239-258 (`/metrics` → consolidated + attribution + chart), 207-211 (`/portfolio` → snapshot→daily_snapshots) | everything the dashboard shows |
| `manager.record_trade_result` → `_allocation.record_pnl` | manager.py:187 | mutates `allocation_state.json` P&L per strategy |

Only non-test writer of `record_trade_result` in the repo:
`scripts/paper_trade.py:225,260` (manual script, `STRATEGY="global_arbitrage"`,
`metadata.type="paper"`). **No adapter, task, or API endpoint records real
exchange trades** — `record_trade_result` has no production caller.

## 7. Impact assessment

If `_trade_history` is treated as trusted, the polluted file causes:

1. **Corrupt headline P&L**: `consolidated_metrics().total_pnl` ≈ **+6,816,426.77**
   — almost entirely the five corrupt paper rows (lines 16–20,
   `U/USD 0.000337→0.99901`, pnl ≈ +1.48M each). Any dashboard/`/metrics`
   consumer reports ~$6.8M fake profit.
2. **Risk Guardian acts on fake risk**: `strategy_d` has 30 consecutive
   −5% "losses" → `should_pause` true; `strategy_b` −225 cumulative →
   drawdown flags. The guardian iterates **registered** strategies
   (`models.py` StrategyProfiles: `ccxt_spot` :224, `polymarket` :239,
   `global_arbitrage` :254, plus polymarket_* :329-401). Fake ids
   (`s1`, `strategy_a`…) have no StrategyProfile so `risk_report` shows
   them but guardian skips `STOPPED`/unknown? — guardian iterates
   `get_all_strategies()`, so fake ids don't pause real strategies
   directly, **but** `global_arbitrage`/`ccxt_spot`/`polymarket` metrics are
   polluted by their test rows (ccxt_spot +50, polymarket 0,
   global_arbitrage +6.8M incl. corrupt paper) → wrong drawdown/win-rate/
   sharpe for **real** strategy ids → wrong pause/resume and wrong
   `_check_risk_limits` deploy gating (manager.py:302-308).
3. **Allocation state already polluted**: `allocation_state.json` shows
   `global_arbitrage.pnl_usd = 3.0`, `deployed_usd = 500`,
   `total_capital_usd = 10,000`, plus two `payout_allocated` events with
   `source: "test"` — written by test runs through
   `manager.record_trade_result`/`allocate_payout`.
4. **Provenance downgrade**: `data_provenance()` returns `UNKNOWN`
   (all records undeclared) → `/status` honestly reports unverified, but
   `total_pnl` is still summed into `consolidated_metrics` regardless.
5. **`pnl_chart_data`** shows spikes on 2026-08-04 and 2026-11-23/24 only.

## 8. Classification

Criteria (all required for TEST_CONFIRMED): exact payload match to a test
fixture AND timestamp inside a pytest-run cluster AND strategy_id used only
by tests. REAL_CONFIRMED requires a confirmed non-test write path.
AMBIGUOUS = everything else.

| Class | Lines | Count | Detail |
|---|---|---|---|
| **TEST_CONFIRMED** | 36–442 | **407** | s1 92, ccxt_spot 95, strategy_a 75, strategy_b 40, strategy_c 10, strategy_d 30, healthy 25, s2 5, polymarket 10, global_arbitrage(test) 25 |
| **REAL_CONFIRMED** (app-written, *simulated paper* — not exchange-verified) | 1–15, 21–35 | **30** | `global_arbitrage` `metadata.type="paper"`, `buy_on`/`sell_on` ∈ {kraken, binance, coinbase, mexc}; written by `scripts/paper_trade.py` runs on 2026-08-04 |
| **AMBIGUOUS** | 16–20 | **5** | same paper pipeline but corrupt payloads: symbol `U/USD`, entry 0.000337 → exit 0.99901, qty ~1.48M, pnl ≈ +1,481,710 each (×4 near-identical + 1). Almost certainly a `paper_trade.py` parsing bug, but the intended record cannot be reconstructed |

**REAL_CONFIRMED (genuine live/exchange-verified trades): ZERO.** No record
in the file comes from a real exchange fill; the only non-test writes are
simulated paper trades, and 5 of those are corrupt.

Explicitly **not** classified fake merely for test-like names: the 30 paper
rows were kept REAL_CONFIRMED because `metadata.type="paper"` +
`buy_on`/`sell_on` matches `scripts/paper_trade.py` output and no test
writes that shape; the 5 corrupt rows are AMBIGUOUS rather than assumed
test.

## 9. Reversible recovery proposal (NOT implemented)

Recommended order, all reversible:

1. **Quarantine copy (safest first step)**: copy
   `~/.ownex/investment/trades.jsonl` →
   `~/.ownex/investment/trades.jsonl.quarantine-2026-11-24` and the same
   for `~/.orion/investment/trades.jsonl`, `allocation_state.json`,
   `manager_state.json`, `daily_snapshots.jsonl`. Originals untouched.
2. **Filtered rebuild**: write a new `trades.jsonl` containing only the 30
   non-corrupt paper rows (or empty it entirely if paper trades should not
   count as performance), keeping a `.bak`. Because `_load_history` reads
   the whole file, filtering the file is sufficient — no code change needed
   for metrics correctness.
3. **Provenance flag (code, optional)**: extend `record_trade` metadata with
   `"origin": "test"|"paper"|"live"` and have `_load_history` skip or tag
   `origin=="test"`; or add `OWNEX_INVESTMENT_TRUSTED_ONLY=1` env filter.
   Longer-term: fix the leak — `tests/test_investment_integrity.py::_metrics`
   and `TestStrategyAttributionEndpoint._isolated_metrics` clear
   `_trade_history` in memory but `_persist_trade` still appends; they need
   the same `OWNEX_DATA_DIR`/`tmp_path` isolation `test_investment.py`'s
   `isolate_state` fixture now has (tests/test_investment.py:27-42), and
   `_persist_trade` should be monkeypatched like `_isolated_manager` does
   (tests/test_investment.py:1524).
4. **Stop the bleed**: ensure every test that constructs
   `InvestmentMetrics`/`InvestmentManager` runs under `OWNEX_DATA_DIR`
   override; consider making `_persist_trade` a no-op when
   `PYTEST_CURRENT_TEST` is set (defense in depth).
5. **Do not delete `.orion` copy** — it is the migration source; keep as
   forensic archive.
