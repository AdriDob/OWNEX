# INVESTMENT SLICE — OWNEX V5.2 paper vertical slice

One reproducible, fully-simulated vertical slice of the Investment Engine:

```
market data fixture → freshness check → portfolio state → strategy signal
→ backtest → paper order → fill → persistence → reload after simulated
restart → metrics (PnL, drawdown) → risk check → recommendation record
```

**Test file:** `tests/test_e2e_investment_paper.py` — 12 tests, all green
(`pytest tests/test_e2e_investment_paper.py -x -q` → `12 passed`).

Nothing in this slice touches real money, real adapters, real market data,
or the contaminated production `trades.jsonl` history.

## Data provenance

| Datum | Source | Label |
|---|---|---|
| OHLCV candles | `make_candles()` / `MarketCandle` in the test file — deterministic synthetic series | `source="test_fixture_v5_2_slice"`, `provenance="TEST_FIXTURE"` |
| Price feed | `FixturePriceFeed` (test-local `PriceFeed` protocol impl, `tests/test_e2e_investment_paper.py:95`) | fixture; freshness enforced inside `get_price` |
| Backtest | `run_backtest()` (test-local momentum signal, `:160`) | `mode="SIMULATED_BACKTEST"`, `capital_class="SIMULATED"` |
| Order/fill | `PaperTradingExecutor` | `report.mode="PAPER_TRADING"`, `report.simulated=True`, `trade.exchange="paper"` |
| Wallet | `VirtualWallet` at `tmp_path/paper_wallet.json` | PAPER capital only |
| Trade metrics record | `InvestmentManager.record_trade_result` with explicit `metadata` | `provenance_level="DERIVED"`, `capital_class="PAPER"`, `mode="SIMULATED"`, `net_pnl_completeness="COMPLETE"`, `currency="USDC"` |
| Decision record | `TradingStore.upsert_item("recommendations", …)` | `mode="PAPER_TRADING"`, `capital_class="PAPER"` |
| Trade-history file trust | `core/investment/_paths.py:trades_data_trust()` | `UNTRUSTED` (raw `trades.jsonl` in tmp — no verified file); `PAPER_ONLY_RECOVERED` when Agent 2's `trades_verified.jsonl` exists |

The slice **deliberately does not read** the real trade history: `OWNEX_DATA_DIR`
is monkeypatched to `tmp_path` per test, and every persisted artifact
(`trades.jsonl`, `daily_snapshots.jsonl`, `allocation_state.json`,
`manager_state.json`, `paper_wallet.json`, `trading_state.json`) lands under
tmp. The session-wide conftest HOME/`OWNEX_DATA_DIR` isolation is untouched.

## Stage-by-stage evidence

| # | Stage | Test | API used (file:line) | Asserted |
|---|---|---|---|---|
| 1 | Market data fixture | `TestMarketDataFixture::test_fixture_candles_are_timestamped_and_provenance_labeled` (`:239`), `test_freshness_check_accepts_recent_and_rejects_stale` (`:250`) | `MarketCandle`, `FixturePriceFeed.check_fresh` (`:125`) | timestamps strictly increasing; `provenance`/`source` labels on every candle; fresh accepted, 2 h-old rejected with `StaleMarketDataError` |
| 2 | Portfolio state | `TestPortfolioState::test_payout_allocation_and_snapshot` (`:267`), `test_can_deploy_blocks_unknown_and_oversized` (`:291`) | `InvestmentManager.update_total_capital` (`core/investment/manager.py:446`), `allocate_payout` (`:441`), `deploy` (`:131`), `snapshot` (`:218`); `RevenueAllocationController.allocate_payout`/`snapshot`/`deploy_capital` (`core/investment/allocation.py:57,165,181`) | $1000 capital, payout allocated, $200 deployed to `global_arbitrage` (MODERATE risk, no API keys), snapshot deployed/available reconcile; unknown strategy and oversized amount rejected by `can_deploy` (`manager.py:103`) |
| 3 | Strategy signal | inside `test_end_to_end_paper_slice` (`:312`) | test-local `run_backtest` (`:160`) over fixture candles | signal `BUY` (closes net-up 100→110), `gross_pnl_usd≈10`, all outputs labeled `SIMULATED_BACKTEST`/`TEST_FIXTURE` |
| 4 | Paper order → fill | `test_end_to_end_paper_slice` (`:312`) | `PaperTradingExecutor.execute_order` (`cores/trading/executor.py:422`), `_simulate_execution` (`:453`), `_resolve_price` (`:536`); `Order`/`OrderStatus` (`cores/trading/models.py:38,22`) | BUY 1 SOL @ market 100 → fill `100.5` (slippage 0.5%); SELL @ 110 → fill `109.45`; both `FILLED`, `simulated=True`, `mode="PAPER_TRADING"`, `trade.exchange=="paper"`; `RealExecutor`/`JupiterClient`/`SolanaWallet` MagicMock spies `assert_not_called()` |
| 5 | Persistence | `test_end_to_end_paper_slice` | `VirtualWallet._save` (`cores/trading/virtual_wallet.py:174`), `InvestmentMetrics._persist_trade` (`core/investment/metrics.py:348` → `_paths.trades_path()` `:23`), `_persist_snapshot` (`metrics.py:356`), `RevenueAllocationController._save_state` (`allocation.py:240`), `InvestmentManager._save_state` (`manager.py:341`), `TradingStore.upsert_item` (`cores/trading/store.py:114`) | `trades.jsonl` has exactly 1 labeled record; `daily_snapshots.jsonl`, `allocation_state.json`, `manager_state.json`, `paper_wallet.json` all exist under tmp |
| 6 | Restart reload | `test_end_to_end_paper_slice` | `reset_investment_metrics`/`get_investment_metrics` (`metrics.py:387,394`), `InvestmentMetrics._load_history` (`metrics.py:364`), `VirtualWallet._load` (`virtual_wallet.py:189`), `TradingStore` re-open | fresh `InvestmentMetrics` reloads the trade (total_trades=1, win_rate=1.0); fresh `InvestmentManager` reloads `active_strategies`/`deployed=200`; new `PaperTradingExecutor` on same wallet path restores USDC `≈1008.32015`, SOL `5`; decision record survives |
| 7 | Metrics (PnL, drawdown) | `test_end_to_end_paper_slice`, `TestMetricsAndProvenance::test_pnl_and_drawdown_metrics_with_labels` (`:670`) | `InvestmentMetrics.get_strategy_metrics` (`metrics.py:130`), `_compute_metrics` (`:217`), `consolidated_metrics` (`:298`), `data_provenance` (`:198`) | realized net PnL `+8.32` (fees `0.63` subtracted); drawdown fields present; two-trade fixture shows `max_drawdown_pct>0`, `win_rate=0.5`; provenance reports weakest level `DERIVED`, `data_trust="UNTRUSTED"` — never inflated to EXCHANGE/API |
| 8 | Risk check | `test_end_to_end_paper_slice` | `RiskGuardian.get_risk_report` (`core/investment/risk_guardian.py:166`), `check_all_strategies` (`:34`) | strategy `active`, `total_trades=1`, `in_drawdown=False`, in `healthy` set, not paused; `global_paused=False` |
| 9 | Recommendation/decision | `test_end_to_end_paper_slice` | `TradingStore.upsert_item`/`get` (`cores/trading/store.py:114,101`) | paper decision record persisted and reloaded verbatim |

## Negative paths proven

| Test (`tests/test_e2e_investment_paper.py`) | Behavior asserted |
|---|---|
| `test_stale_market_data_rejects_order_and_preserves_wallet` (`:514`) | candle 2 h old vs 15 min max → `StaleMarketDataError` inside `get_price` → order `REJECTED`, error contains "Stale market data", wallet byte-identical, `price_calls==[]` (stale price never served) |
| `test_fresh_feed_price_failure_also_rejects` (`:537`) | feed raising inside `get_price` → `REJECTED`, USDC untouched — V5.1 BUG-7 regression: no silent $100 fallback |
| `test_insufficient_balance_rejected_cleanly` (`:553`) | BUY 100 SOL (~$10k) vs $1000 → `REJECTED` "Insufficient USDC", zero wallet mutation, no trades |
| `test_partial_fill_is_not_reachable_documented_gap` (`:571`) | non-marketable LIMIT → `REJECTED`; market order fills all-or-nothing; `OrderStatus.PARTIALLY_FILLED` never emitted |
| `test_live_order_capability_absent_real_path_unreachable` (`:594`) | `permissions.get_mode("jupiter")==DISCONNECTED`; `allows(LIVE_ORDER)==False`; `require` raises `PermissionDeniedError`; even after walking the ladder to `PAPER_TRADING`, `PAPER_ORDER` granted but `LIVE_ORDER` still absent; executor spies never called; `create_executor` returns `PaperTradingExecutor` only |
| `test_capital_classes_stay_separated` (`:639`) | `mode_label=="PAPER"`, `simulated=True`, `trade.exchange=="paper"`; `trades_data_trust()` ∈ {`UNTRUSTED`,`PAPER_ONLY_RECOVERED`}, never `EXCHANGE_VERIFIED`; empty tmp history → `total_trades==0` |

## Verified vs fixture

**Verified (real code paths exercised):** permission ladder + `LIVE_ORDER`
denial, `PaperTradingExecutor` fill math (slippage, fee, affordability incl.
fee — BUG-1 fix), wallet persistence/rollback, investment allocation →
deploy → metrics → risk-guardian chain, JSONL trade persistence + reload,
atomic `TradingStore` writes, provenance labeling end-to-end.

**Fixture (synthetic, labeled):** all market prices/candles, the momentum
signal/backtest, the "payout" source string, and every recorded trade —
explicitly `TEST_FIXTURE`/`SIMULATED`/`PAPER`/`DERIVED`. No fixture datum is
presented as real or exchange-verified.

## Known gaps (carried from docs/v5.1/PAPER_TRADING.md)

- **BUG-2** (executor.py:464-473): STOP_LOSS/TAKE_PROFIT ignore `stop_price`, fill immediately at market — not exercised here; slice uses MARKET orders only.
- **BUG-3** (executor.py + config.py): `max_position_size_usd`, `min_position_size_usd`, `max_slippage_pct` config fields exist but are never enforced by `_simulate_execution` — the slice's oversized-buy rejection comes from *wallet balance*, not risk limits.
- **BUG-4** (executor.py else-branch): LIMIT order with `price=None` silently fills at raw market price without slippage.
- **BUG-5** (executor.py `_trades_to_records`): performance pairs trades by index step-2, not round-trip — BUY,BUY,SELL sequences mis-pair (asserted indirectly: `executor.get_trades()==[]` after restart because order/trade history is **not persisted at all** — only the wallet is).
- Partial fills: `OrderStatus.PARTIALLY_FILLED` exists but is unreachable; fills are all-or-nothing.
- `InvestmentStrategist.analyze_and_propose` is a skeleton (hardcoded BTC proposal, `core/investment/strategist.py:50-62`) — the slice uses a test-local signal instead of pretending it is real strategy alpha.

## Blockers for a real-market pilot

1. **No live market data adapter wired into the slice** — `FixturePriceFeed` must be replaced by a real feed with the same freshness contract before any pilot.
2. **LIVE_ORDER capability** requires `LIVE_TRADING_AUTHORIZED` mode + human `acknowledge_risk` (`cores/connections/permissions.py:107,273-275`) and a real adapter audit (Agent: broker audit, in flight).
3. **Trade history trust** — production reads now prefer `trades_verified.jsonl` (`_paths.trades_path`, V5.2 Agent 2, merged); figures derived from it are `PAPER_ONLY_RECOVERED`, never real performance.
4. **Order/trade history not persisted** by `PaperTradingExecutor` — restart loses fills (wallet survives); needs an order journal before pilot.
5. **Risk limits unenforced** (BUG-3) and conditional orders broken (BUG-2) — must be fixed before real capital.
6. **No position tracking** — `get_positions()` always returns `[]` (`executor.py:573-574`); portfolio stage is allocation-level only.

## Conflicts / API drift observed

- `core/investment/metrics.py` was modified **during** this session by the
  parallel trades-recovery agent (`_trades_path()`/`_trades_data_trust()`
  plumbing + `data_trust` keys in `consolidated_metrics`). The slice was
  written against the merged state and asserts the new labels — no conflict.
- `cores/connections/permissions.py` also grew (`allows`/`require` moved to
  ~`:388`/`:399`, new `require_live_order` at `:448`) — test uses only the
  stable public API and still passes.
- No existing source file was modified; only the two owned files were
  created.
