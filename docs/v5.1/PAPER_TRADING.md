# OWNEX V5.1 — Paper Trading Executor: Verification Report

**Scope:** `cores/trading/executor.py` → `PaperTradingExecutor` (lines 386–575)
**Test file:** `tests/test_paper_trading_executor.py` — **60 tests, all PASS**
**Lint:** `ruff check` — clean
**Command:** `.venv/bin/python -m pytest tests/test_paper_trading_executor.py -q`

This report verifies Agent B's work. Tests were not rewritten; 5 gap-documentation
tests were added (deferred execution, partial fills, risk limits) after the
original 55-test file was confirmed green.

---

## 1. Coverage matrix (mandated checklist)

| # | Mandated scenario | Test(s) | Verdict |
|---|---|---|---|
| 1 | Order creation | `TestOrderCreationAndFills::test_order_id_generated_and_unique`, `test_trade_record_fields`, `test_market_buy_fills_and_updates_wallet` | ✅ PASS |
| 2 | Immediate execution | `TestOrderCreationAndFills` (all market fills are synchronous) | ✅ PASS |
| 3 | Deferred execution | `TestDeferredExecution::test_latency_sleep_is_post_fill_cosmetic_delay`, `test_zero_latency_completes_normally` | ✅ PASS (documents: latency is cosmetic post-fill sleep, NOT deferred execution — executor.py:434,468) |
| 4 | Full fills | `test_market_buy_fills_and_updates_wallet`, `TestPartialFills::test_orders_always_fill_in_full_no_partial_support` | ✅ PASS |
| 5 | Partial fills | `TestPartialFills::test_orders_always_fill_in_full_no_partial_support` | ⚠️ DOCUMENTED GAP — no partial-fill logic exists; every fill is 100% (executor.py:464-466) |
| 6 | Rejections | `TestLimitOrders::test_limit_buy_below_market_rejected_not_rested`, `test_limit_sell_above_market_rejected`, `TestRejections::*`, `test_price_feed_returning_garbage_rejects_order` | ✅ PASS |
| 7 | Cancellations | `TestCancellations` (4 tests: filled/rejected/unknown/empty-open-orders) | ✅ PASS (all orders are terminal post-exec; nothing is ever cancellable — executor.py:509-517) |
| 8 | Fees | `TestSlippageAndFees` (fee asset, zero-fee, fee math in buy/sell tests, `test_config_validates_percentage_bounds`) | ✅ PASS |
| 9 | Slippage | `TestSlippageAndFees::test_buy_slippage_increases_price`, `test_sell_slippage_decreases_price`, `test_zero_slippage_zero_fee_exact_price` | ✅ PASS |
| 10 | Insufficient balance | `TestRejections::test_buy_insufficient_quote_rejected_wallet_untouched`, `test_sell_insufficient_base_rejected`, `test_buy_exact_balance_plus_unbudgeted_fee_corrupts_wallet` (BUG evidence) | ✅ PASS |
| 11 | Risk limits | `TestRiskLimits::test_position_size_limits_are_not_enforced`, `test_max_slippage_pct_does_not_cap_paper_slippage` | ⚠️ DOCUMENTED BUG — config fields exist but are never enforced (see §2, BUG-3) |
| 12 | Persistence | `TestPersistence::test_wallet_persists_across_restart`, `test_wallet_file_written_under_tmp_only` | ✅ PASS |
| 13 | Restart recovery | `TestPersistence::test_wallet_persists_across_restart`, `test_orders_and_trades_lost_on_restart`, `test_reset_wallet_restores_initial_state` | ✅ PASS (wallet persists; order/trade history does NOT — documented gap) |
| 14 | Idempotency | `TestIdempotency::test_same_order_object_executed_twice_double_charges` | ⚠️ DOCUMENTED GAP — no idempotency; re-executing double-charges and mints a new id (executor.py:410) |
| 15 | Duplicate orders | `TestIdempotency::test_identical_orders_are_not_deduplicated` | ⚠️ DOCUMENTED GAP — identical orders are never deduplicated |
| 16 | Concurrency | `TestConcurrency::test_concurrent_buys_preserve_wallet_invariants` (8 threads), `test_concurrent_sell_after_buy_no_negative_balance`, `TestInterleaved::test_mixed_order_flow_keeps_ledgers_consistent` | ✅ PASS (accounting invariants hold; see BUG-6 caveat) |
| 17 | State integrity | `TestStateViews` (positions, order status, balances, performance), `TestInterleaved::test_ledger_entries_record_every_mutation` | ✅ PASS (with documented quirks — see BUG-5) |
| 18 | TradingStore interaction | `TestPersistence::test_trading_store_not_touched_by_executor`, `test_trading_store_isolated_in_tmp` | ✅ PASS — executor never writes `trading_state.json` |
| 19 | No-real-adapter proof | `TestNoRealExecutionPaths` (6 tests): spies on `RealExecutor`/`JupiterClient`/`SolanaWallet`, mode assertions, `create_executor` routing, `RealExecutor` simulation guard, no `_jupiter` attr | ✅ PASS |

**Verdict: 19/19 checklist items have test coverage.** Items marked ⚠️ are
deliberate gap/bug-documentation tests — the tests assert current (deficient)
behavior so regressions are caught and the debt is explicit.

---

## 2. Bugs / gaps found in `cores/trading/executor.py`

| ID | Severity | Location | Description | Repro / evidence |
|----|----------|----------|-------------|------------------|
| BUG-1 | ~~HIGH~~ **FIXED (V5.1)** | executor.py:447-471 | **Fee not included in affordability check → wallet corruption on rejection.** FIXED by coordinator: fee is now computed upfront, BUY requires `notional + fee` and SELL verifies post-credit coverage; all wallet mutations are pre-validated so no `InsufficientBalanceError` can fire mid-mutation. Regression test renamed `test_buy_exact_balance_plus_unbudgeted_fee_rejected_cleanly` — asserts REJECTED + zero wallet mutation. | was: `test_buy_exact_balance_plus_unbudgeted_fee_corrupts_wallet` |
| BUG-2 | MEDIUM | executor.py:436-445 | **STOP_LOSS / TAKE_PROFIT ignore `stop_price` and fill immediately at market.** The `else` branch treats them as market orders with no trigger evaluation. | `TestConditionalOrders::test_stop_loss_fills_immediately_at_market`, `test_take_profit_fills_immediately_at_market` — sell with stop_price=50 fills at market 100; TP with target 200 fills at 100. |
| BUG-3 | MEDIUM | executor.py:427-491 + config.py:64-66 | **Risk limits never enforced.** `max_position_size_usd`, `min_position_size_usd`, `max_slippage_pct` are config fields never read by `_simulate_execution`. $500 order fills with max=$1; 50% slippage applies with max_slippage_pct=1%. | `TestRiskLimits` (2 tests). |
| BUG-4 | LOW | executor.py:438,444-445 | **LIMIT order with `price=None` silently fills at raw market price with NO slippage** (else-branch skips the slippage adjustment applied to MARKET orders). Also `price=Decimal(0)` is falsy → same path. | `test_limit_order_without_price_falls_back_to_market` — avg_fill_price=100 vs market fill would be 100.5. |
| BUG-5 | LOW | executor.py:541-563 | **`_trades_to_records` pairs trades by index step-2, not by round-trip.** BUY,BUY,SELL sequences mis-pair: real round trips are silently dropped from performance. | `test_performance_misalignment_two_buys_then_sell`, `test_performance_ignores_unpaired_trades`. |
| BUG-6 | ~~LOW~~ **FIXED (V5.1 red-team F6)** | executor.py:439-444 | **`_wallet.save()` failure left inconsistent state** — order marked FILLED + balances mutated, then raw exception propagated. FIXED: wallet state is snapshotted before simulation; on save failure it is rolled back, order → REJECTED, caller gets `ExecutionResult(success=False)`. | `test_wallet_save_failure_rolls_back_and_reports_failure` |
| BUG-7 | ~~LOW~~ **FIXED (V5.1 red-team F5)** | executor.py:537-545 | **`_resolve_price` swallowed ALL price-feed exceptions** → silent $100 fills. FIXED: feed exceptions now propagate → order REJECTED (the no-feed `$100` default remains, documented). Additionally `fill_price<=0` and `quantity<=0` are now rejected — they previously minted money (debit of negative amounts increased balances). | `test_price_feed_exception_rejects_order`, `TestPaperExecutorEdgeCases` (redteam) |
| GAP-A | — | executor.py (whole class) | **No positions tracking** — `get_positions()` always `[]`; PnL only derivable via `get_performance()` trade pairing. | `test_positions_never_tracked`. |
| GAP-B | — | executor.py:409-425 | **No idempotency / dedup** — re-executing an Order mints a new id and double-charges; identical orders never deduplicated. | `TestIdempotency` (2 tests). |
| GAP-C | — | executor.py:427-491 | **No partial fills, no resting orders** — every accepted order fills 100% synchronously; `get_open_orders()` always `[]`; `cancel_order` can never succeed post-exec. | `TestPartialFills`, `TestCancellations`, `TestDeferredExecution`. |
| GAP-D | — | executor.py (in-memory `_orders`/`_trades`) | **Order/trade history is memory-only** — restart loses all orders, trades, and order-status lookups; only the wallet persists. | `test_orders_and_trades_lost_on_restart`. |
| GAP-E | — | executor.py:534-536 + metrics | **`get_performance` start_balance quirk** — empty trade list early-returns `start_balance=0` despite configured paper balance. | `test_empty_performance_reports_zero_start_balance`. |

**Production code was NOT modified** — all findings documented via tests only,
per ownership rules.

---

## 3. Explicit NOT-covered list

The following were reviewed and intentionally left untested (out of scope or
not applicable to `PaperTradingExecutor`):

- **RealExecutor / DryRunExecutor order paths** — only isolation-guard tests
  exist (`RealExecutor` simulation refusal, `create_executor` routing). Their
  execution internals (Jupiter quote→tx→sign→send chain, `_resolve_mints`,
  `_amount_to_lamports`) are untested here; they require network/wallet mocks
  beyond this file's mandate.
- **Partial-fill simulation under low liquidity** — impossible: no liquidity
  model exists in the executor.
- **Multi-asset pairs beyond SOL/USDC and USDC-default pairs** — quote-asset
  generality is partially covered (`test_buy_without_slash_defaults_quote_usdc`)
  but exotic pairs (e.g., `SOL/USDT`, `BONK/SOL`) are untested.
- **Negative/zero/NaN quantities and prices** — pydantic `Order` validation may
  reject these upstream; not exercised.
- **`paper_latency_ms` large values / actual wall-clock timing** — tested via
  monkeypatched `time.sleep`, not real elapsed time.
- **Wallet file corruption / malformed JSON on restart** — `VirtualWallet`
  load path not fuzzed.
- **`reset_wallet` persistence semantics** — reset clears memory but the
  wallet file on disk is only overwritten on next `save()`; edge case not tested.
- **EventBus / metrics / capability-registry integration** — executor does not
  emit events; nothing to test.
- **`get_performance` with explicit `initial_balance` override** — only the
  config-default path is tested.

---

## 4. Isolation proof

All 60 tests run fully isolated — verified by construction and by test:

1. **`OWNEX_DATA_DIR` → `tmp_path`** via the `ownex_dir` autouse-style fixture
   (tests/test_paper_trading_executor.py:59-64), set via `monkeypatch.setenv`
   BEFORE any `TradingConfig`/`TradingStore`/`VirtualWallet` is constructed.
2. **`paper_wallet_path` is always an explicit `tmp_path` file**
   (`wallet_path` fixture, line 68-69) — never `~/.orion`, `~/.ownex`, or repo
   `data/`. `test_wallet_file_written_under_tmp_only` asserts the written path
   contains no `.ownex`/`.orion`/`data/trading` segments.
3. **`TradingStore` is never touched** — `test_trading_store_not_touched_by_executor`
   asserts `trading/trading_state.json` does not exist under the tmp OWNEX dir
   after order execution; `test_trading_store_isolated_in_tmp` confirms a
   manually-constructed store writes only under its own tmp dir.
4. **No network, no credentials, no real adapters** — price feeds are
   `FakePriceFeed`/`BadFeed` in-memory doubles; `TestNoRealExecutionPaths`
   monkeypatch-spies `executor_module.RealExecutor`, `JupiterClient`, and
   `SolanaWallet` and asserts zero invocations across a full order lifecycle
   (market buy, market sell, rejected limit).
5. **No sleeps in tests** — `paper_latency_ms=0` in `make_config` (line 75);
   the one latency test monkeypatches `time.sleep`.
6. **`test_real_executor_refuses_simulation_config`** proves defense-in-depth:
   `RealExecutor` raises `SecurityViolationError` when built with a PAPER config
   (executor.py:157-159).

---

## 5. Commands run

```bash
.venv/bin/python -m pytest tests/test_paper_trading_executor.py -q
# → 60 passed, 593 warnings in 0.47s

.venv/bin/ruff check tests/test_paper_trading_executor.py
# → All checks passed!
```

## 6. Changes made this session

- `tests/test_paper_trading_executor.py`: **+5 tests** (55 → 60) in new classes
  `TestDeferredExecution` (2), `TestPartialFills` (1), `TestRiskLimits` (2),
  documenting the deferred-execution, partial-fill, and risk-limit gaps.
- `docs/v5.1/PAPER_TRADING.md`: created (this report).
- No production code modified.
