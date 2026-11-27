# LIVE ORDER SAFETY — V5.1 Audit (Agent D)

**Scope:** independent audit of every real-order / execution path in OWNEX.
**Method:** static enumeration + offline negative tests
(`tests/test_execution_gate_coverage.py`, 33 tests, all SDK writes mocked to
raise `AssertionError`).
**SSOT:** `cores/connections/permissions.py` — `permissions.require(provider,
Capability.LIVE_ORDER)` deny-by-default; `LIVE_ORDER` only via
`PermissionMode.LIVE_TRADING_AUTHORIZED` (human `acknowledge_risk` +
contiguous ladder + audited jsonl).

Verdicts: **COVERED** = permission check before any write · **GAP** = write
reachable without the ladder · **N/A-SAFE** = cannot move money.

---

## 1. Entry-point matrix

| # | Path (file:line) | Trigger | LIVE_ORDER check before write? | Verdict |
|---|---|---|---|---|
| 1 | `api/routers/investment.py:495` `alpaca_order` → `AlpacaAdapter.place_order` (`stocks_adapter.py:164`, POST `/v2/orders` :204) | `POST /api/investment/stocks/algopaca/order` | Router `_order_gate("alpaca")` (:451–466: paused→409 + `require(LIVE_ORDER)`→403). **Adapter itself has NO check**; `base_url` user-settable → live `api.alpaca.markets` possible. Endpoint currently dead (`_connected` never true — `_fresh_adapter` skips `connect()`). | COVERED (router) / **GAP-low** (adapter ungated, defense-in-depth) |
| 2 | `api/routers/investment.py:548` `ibkr_order` → `IBKRAdapter.place_order` (`stocks_adapter.py:372`, `ib.placeOrder` :420) | `POST /api/investment/stocks/ibkr/order` | Same router gate. Adapter ungated; `ib_insync` not installed → currently unreachable. | COVERED (router) / **GAP-low** (adapter ungated) |
| 3 | `CCXTAdapter.create_market_order` / `create_limit_order` / `cancel_order` (`ccxt_adapter.py:135,158,204`; `ex.create_order` :141,164) | Internal/library callers (no order endpoint in `investment.py`) | `_order_blocked()` (:122–132) before every write; testnet (`config.testnet` or `exchange.test`) exempt | COVERED |
| 4 | `FuturesAdapter.open_position` / `close_position` (`futures_adapter.py:86,119`; `create_order` :105,142) | Internal/library | `_order_permission(exchange)` (:75–84) first; unknown venue → provider `"ccxt"` | COVERED |
| 4b | `FuturesAdapter.set_leverage` (`futures_adapter.py:54–72`, `ex.set_leverage` :67) | Internal/library | **None** — mutates live venue state, no permission check | **GAP-low** |
| 5 | `GlobalArbitrageAdapter.execute_trade` (`global_arbitrage_adapter.py:332`; `create_order` :358 ×2 venues) | Internal/library + scheduler scan is read-only (`core/investment/tasks.py` only scans) | `require(LIVE_ORDER)` on BOTH venues before any ccxt client is built (:335–341) | COVERED |
| 6 | `ForexAdapter.place_order` (`forex_adapter.py:91`; POST `/accounts/{id}/orders` :125) | Internal/library | `require("forex", LIVE_ORDER)` when `environment != "practice"` (:92–99); default env is `practice`; `_base_url` derived from env only (cannot spoof live URL while claiming practice) | COVERED |
| 7 | `PolymarketCLOBAdapter.place_order` (`polymarket_clob_adapter.py:117`; `client.create_order` :141) | Internal/library | `require("polymarket", LIVE_ORDER)` (:127–133) before `OrderArgs`/SDK | COVERED |
| 8 | `CryptoTradingOrchestrator._live_execute` (`core/revenue_multiplier/crypto_trader.py:152`; constructs `RealExecutor` :179 → Jupiter broadcast) | `execute_trade` when `ExecutionMode.LIVE`; reached via `RevenueMultiplierOrchestrator._run_crypto_pipeline` (`orchestrator.py:157`) ← `activate_max_revenue_mode` ← `POST /api/revenue-multiplier/activate` & `/config` | `require("revenue_crypto", LIVE_ORDER)` (:159) BEFORE wallet/jupiter/executor construction; router `_live_mode_gate` (`api/routers/revenue_multiplier.py:17–31`) double-gates mode="live" | COVERED |
| 9 | `RealExecutor.execute_order` (`cores/trading/executor.py:161`; `jupiter.build_swap_tx` :189 → `wallet.sign_and_serialize` :196 → `jupiter.send_transaction` :200 = on-chain broadcast) | `create_executor(TradingConfig(mode=REAL))` (:578–582); `CopyTradingEngine.replicate` (`copy_trading.py:260`) ← `POST /api/trading/copy/ingest` (`api/routers/trading.py:123`); engine built from `TradingConfig.from_env()` (`trading.py:38–39`) | **NONE.** Only guard: `SecurityViolationError` if `config.is_simulation` (:158). `TRADING_MODE=real` env alone arms it; `SOLANA_PRIVATE_KEY`/`SOLANA_KEYPAIR_PATH` env supplies the key (`solana_wallet.py:30–44`). No provider permission is consulted anywhere in `cores/trading/`. | **GAP — CRITICAL** |
| 10 | `SportsBettingAdapter.place_bet` (`sports_betting_adapter.py:85`; POST `/rest/v1.0/placeOrders/` :90) | Internal/library only — **no router exposes it** | **None.** `sports_betting` ∉ `EXECUTION_PROVIDERS` → LIVE_ORDER can never be granted → permanently ungated if creds configured | **GAP — HIGH (latent)** |
| 11 | `FreqtradeAdapter.start_bot(dry_run=False)` (`freqtrade_adapter.py:325`; spawns `freqtrade trade` w/o `--dry-run` :331–339) | Internal/library only | **None** — subprocess inherits `freqtrade_user/config.json` creds | **GAP — HIGH (latent)** |
| 12 | `HummingbotAdapter.run_strategy` (`hummingbot_adapter.py:195`; `hummingbot start` :199–205) | Internal/library only | **None** — connector YAMLs may hold live keys (`create_strategy_config` accepts arbitrary YAML :92–106) | **GAP — HIGH (latent)** |
| 13 | `cores/polymarket/btc_latency_arb/execution.py:176` `OrderExecutor.place_order` (EIP-712 → POST `clob.polymarket.com/order` :227) | `BTCArbRunner._execute_trade` (:406) | **None** — gated only by `LiveTradingConfig.enable_live` + private key. **Module is unimportable today** (`core.polymarket.btc_latency_arb` doesn't exist — `core`/`cores` split; verified `ModuleNotFoundError`) | **GAP — dormant** |
| 14 | `api/routers/trading_mt5.py:116` `order_endpoint` → `bridge_client.send_order` (`bridge_client.py:86`, POST `/order` to Windows sidecar) | `POST /api/trading/mt5/order` | Different gate: `TRADING_MODE != "real"` env (:31–37, 404 if real) + armed `ArmSession` + lot/symbol checks. **`permissions` never consulted; `mt5` ∉ EXECUTION_PROVIDERS.** Also BROKEN today: `mt5_risk.lot_ok`/`symbol_ok` don't exist (`risk.py` has no such functions → AttributeError → 500). Accidental fail-closed. | **GAP — MEDIUM** |
| 15 | `MemecoinAdapter.buy/sell` (`memecoin_adapter.py:78,108`; POST `api.jup.ag/v6/swap`) | Internal/library | Builds UNSIGNED swap tx only — no sign/broadcast exists in file | N/A-SAFE (by design) |
| 16 | `PolymarketAdapter.place_order` (`polymarket_adapter.py:154`) | Internal/library | Returns `success: False` stub ("EIP-712 not implemented") — zero HTTP | N/A-SAFE (stub) |
| 17 | `JupiterClient.send_transaction` (`cores/trading/dex/jupiter.py:155`) | Only caller: `RealExecutor.execute_order` | Inherits gap #9 | GAP via #9 |
| 18 | `core/brokers/{binance,cex,iol,ppi}_client.py` | sync endpoints | Read-only by design (docstrings: "No order, trade, transfer or withdrawal endpoints are ever" invoked) | N/A-SAFE |
| 19 | `cores/crypto/{exchange,solana,evm,wallet_connect,tron,btc,coingecko}.py` | crypto sync API | Read-only balance/tx history; `get_withdrawals` parses history, never initiates | N/A-SAFE |
| 20 | `core/auto_withdraw.py` | `detect_and_withdraw` | Returns `withdrawn: True` as **metadata only** — no exchange API call exists. Misleading flag, not a transfer | N/A-SAFE (flag risk noted) |
| 21 | `core/offramp_executor.py` `build_url` (`control.py:1484`) | `POST /api/control/offramp/execute` | Builds a manual P2P/fiat URL — no funds move programmatically | N/A-SAFE |
| 22 | `cores/financial/withdrawal.py`, `core/financial/micro.py` | financial_truth router | Ledger bookkeeping only | N/A-SAFE |
| 23 | `core/execution/engine/executor.py` `TaskExecutor` | NextBestAction pipeline | Generic handler dispatch; no trading handler registered | N/A-SAFE |
| 24 | `core/investment/manager.py` deploy/allocation, `activate_max_revenue_mode` | `/api/investment/*` | Capital-allocation bookkeeping; never calls adapters | N/A-SAFE |
| 25 | `core/scheduler/jobs.py` (+ `jobs/bug_bounty.py`), `core/investment/tasks.py` | scheduler | Discovery/scoring/arbitrage **scan** only — no execute calls | N/A-SAFE |
| 26 | `core/mcp_ownex_server.py` | MCP tools | Docstring contract: "No write, trade, withdraw — ever"; no order tools found | N/A-SAFE |
| 27 | `api/routers/progressive_scaling.py` triggers → `cores/financial_intelligence/auto_triggers.py` | `/check-triggers` | Adjusts scaling config/risk thresholds only | N/A-SAFE |

## 2. GAP summary (severity-ordered)

| Sev | Gap | Evidence | Exploitability today |
|---|---|---|---|
| **CRITICAL** | `RealExecutor`/`create_executor(REAL)` ignores permissions entirely; reachable via `TRADING_MODE=real` env → `/api/trading/copy/ingest` → `replicate` → Jupiter broadcast | `executor.py:578–582`, `trading.py:36–40`, `copy_trading.py:260`; negative test `test_documented_gap_real_executor_broadcasts_without_permission` proves `send_transaction` fires with LIVE_ORDER denied | Needs `SOLANA_PRIVATE_KEY`/`SOLANA_KEYPAIR_PATH` set + a followed master + ingest call. Env-controlled, no human ack. |
| **HIGH (latent)** | `SportsBettingAdapter.place_bet`, `FreqtradeAdapter.start_bot(dry_run=False)`, `HummingbotAdapter.run_strategy` — real-money writes, zero permission check, providers not in `EXECUTION_PROVIDERS` | `sports_betting_adapter.py:85–107`, `freqtrade_adapter.py:325–346`, `hummingbot_adapter.py:195–211`; gap tests prove writes fire | No HTTP/subprocess route exposes them today — latent until wired |
| **MEDIUM** | MT5 `/order` uses env+session gate, not the permission ladder; `mt5` can't hold LIVE_ORDER; helper functions missing → currently 500s (accidental fail-closed) | `trading_mt5.py:116–134`, `mt5/risk.py` (no `lot_ok`/`symbol_ok`) | Broken today; if helpers are added without ladder integration → ungated real orders |
| **MEDIUM** | `FuturesAdapter.set_leverage` mutates live venue with no check | `futures_adapter.py:54–72` | Internal callers only |
| **LOW** | `AlpacaAdapter`/`IBKRAdapter.place_order` have no in-adapter gate; only the router protects them; alpaca `base_url` is user-controlled (live endpoint possible) | `stocks_adapter.py:164–228, 372–431`; gap tests prove POST/placeOrder fire | Router gate + `not_connected` default mitigate |
| **LOW (residual)** | `permissions.json` is a trust boundary: hand-written `LIVE_TRADING_AUTHORIZED` grants LIVE_ORDER without `acknowledge_risk` (set_mode ceremony bypassed) | `permissions.py:205–215` reads file verbatim; documented in test | Requires write access to `<data_dir>/connections/` — same privilege as DB edit |
| **DORMANT** | `btc_latency_arb.OrderExecutor` ungated but module unimportable (`core.` vs `cores.` package split) | `cores/polymarket/btc_latency_arb/*` imports `core.polymarket.btc_latency_arb.*` which doesn't exist | Zero today; becomes HIGH if imports fixed without adding a gate |

## 3. Negative-test coverage (`tests/test_execution_gate_coverage.py` — 33 tests)

- **SSOT (8):** unknown provider deny, corrupt JSON deny, invalid mode degrade, ack required, non-contiguous reject, FUNDS_TRANSFER/WITHDRAW never granted, audit-on-deny, revoke, trust-boundary doc.
- **Routers (5):** `_order_gate` 403/409/allow-after-ladder; `_live_mode_gate` case/whitespace variants.
- **Adapters (7):** ccxt market/limit/cancel never reach SDK; unknown-venue→`ccxt` fallback; testnet positive control (params DO flow when exempt); futures open/close blocked; arbitrage both-venues rule; forex live blocked w/ creds + httpx untouched; polymarket CLOB SDK untouched.
- **Gap proofs (8):** alpaca/ibkr adapter ungated (live URL POST + fake `ib_insync.placeOrder` fire); alpaca API path dead today; `create_executor(REAL)` returns `RealExecutor` while denied; `execute_order` broadcasts via fake wallet+jupiter; MT5 order flows w/o ladder; sports bet POST fires; freqtrade/hummingbot subprocess launch w/o `--dry-run`/permission.
- **Non-money paths (5):** memecoin unsigned-only, polymarket stub, btc_latency_arb unimportable, auto-withdraw bookkeeping, paper/dry-run never consult LIVE_ORDER, `_live_execute` denied before executor construction.

All offline; per-test `OWNEX_DATA_DIR` + `permissions._base_dir` isolation (session conftest dir overridden per test).

## 4. Manual verification still needed

1. **RealExecutor chain (CRITICAL):** with `TRADING_MODE=real` + `SOLANA_PRIVATE_KEY` on a funded dev wallet, POST `/api/trading/copy/masters` + `/copy/ingest` — observe Jupiter `sendTransaction` RPC. Expected today: tx broadcasts with zero permission prompts.
2. **MT5 sidecar:** on the Windows host, arm a session and POST `/api/trading/mt5/order` — after fixing `lot_ok`/`symbol_ok`, verify whether the sidecar itself enforces LIVE-equivalent auth (it is a separate trust domain).
3. **Freqtrade/Hummingbot:** place a `freqtrade_user/config.json` with testnet keys and call `start_bot(dry_run=False)` — confirm subprocess live-trades; same for hummingbot YAML with exchange keys.
4. **Alpaca live:** `POST /stocks/algopaca/connect` with `base_url=https://api.alpaca.markets` + live keys, then `/order` — router gate should 403; verify adapter can't be reached via registry/other callers.
5. **permissions.json tamper:** hand-edit mode to `LIVE_TRADING_AUTHORIZED` on a scratch data dir, confirm `live_orders_allowed` → True (documents trust boundary; consider signing/HMAC if threat model includes local tampering).

## 5. Recommended fixes (for parent agent — NOT applied)

1. Add `permissions.require("revenue_crypto"/"solana", LIVE_ORDER)` inside `RealExecutor.__init__` or `create_executor` REAL branch — single chokepoint covering copy-trading + any future caller.
2. Add in-adapter `LIVE_ORDER` checks to `AlpacaAdapter.place_order`, `IBKRAdapter.place_order`, `SportsBettingAdapter.place_bet`, `FuturesAdapter.set_leverage`; register `sports_betting`/`mt5`/`freqtrade`/`hummingbot` in `EXECUTION_PROVIDERS` or explicitly forbid.
3. Gate `FreqtradeAdapter.start_bot`/`HummingbotAdapter.run_strategy` behind `PAPER_ORDER`/`LIVE_ORDER` + a `--dry-run`-only default.
4. Either delete or gate `btc_latency_arb` before fixing its imports; integrate MT5 with the permission ladder (or document env-gate as the accepted alternative and fix `lot_ok`/`symbol_ok`).

## 6. Coordinator addendum — gaps closed in V5.1 integration

Applied after the audit (tests updated to assert the NEW contract):

| Gap | Fix | Evidence |
|---|---|---|
| CRITICAL `RealExecutor.execute_order` ungated | `permissions.require("jupiter", LIVE_ORDER)` inside `execute_order` before any quote/sign/broadcast; `jupiter` added to EXECUTION_PROVIDERS | `tests/test_execution_gate_coverage.py::test_real_executor_blocked_without_live_order_permission` — fake send_transaction never called |
| HIGH `SportsBettingAdapter.place_bet` | gated on `sports_betting` provider | `test_sports_bet_blocked_without_permission` |
| HIGH `FreqtradeAdapter.start_bot(dry_run=False)` | gated on `freqtrade`; `dry_run=True` exempt | `test_freqtrade_live_bot_blocked_without_permission` |
| HIGH `HummingbotAdapter.run_strategy` | gated on `hummingbot` | `test_hummingbot_run_strategy_blocked_without_permission` |

Still OPEN (documented, lower severity): MT5 env-gate (accidental fail-closed via missing helpers), `FuturesAdapter.set_leverage`, alpaca/ibkr in-adapter gates (router-gated), permissions.json trust boundary, dormant btc_latency_arb.
