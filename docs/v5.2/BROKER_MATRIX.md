# BROKER / EXCHANGE ADAPTER CAPABILITY MATRIX — V5.2 (Agent 4)

**Scope:** every adapter under `core/investment/adapters/` + broker order paths
that live outside it (MT5 sidecar). Static audit + mocked tests only — nothing
was executed against a real venue.
**Machine-readable SSOT:** `core/investment/adapters/_capabilities.py`
(`CAPABILITIES`, `EXTERNAL_PATHS`, `MISSING_BROKERS`) — enforced by
`tests/test_broker_capability_matrix.py` (28 tests, all green).
**Baseline:** `docs/v5.1/LIVE_ORDER_SAFETY.md` — this doc verifies and extends it.

## Availability vocabulary

| Level | Meaning |
|---|---|
| IMPLEMENTED | Code path exists and is reachable; never exercised live in this audit |
| AUTHENTICATED | Credential plumbing exists; auth verified only against mocks |
| CONNECTED | `connect()` succeeds under mocks |
| VERIFIED | Proven end-to-end against the real venue — **nothing in this matrix is VERIFIED** |
| MISSING | No implementation exists |
| STUB | Method exists but cannot move money |

Gate vocabulary: `in_adapter` = `permissions.require(provider, LIVE_ORDER)`
inside the adapter before any SDK/network write · `router_only` = only the
HTTP router gates it · `env_gate` = `TRADING_MODE`+session, NOT the ladder ·
`none` = ungated (never acceptable) · `not_applicable` = cannot move money.

## 1. Capability matrix

| Adapter | Market data | Balance | Positions | Paper | Order write | Cancel | Availability | LIVE_ORDER gate | Credentials | Key gaps |
|---|---|---|---|---|---|---|---|---|---|---|
| **ccxt** (`CCXTAdapter`, `ccxt_adapter.py`) | ✅ ticker/OHLCV/book/info | ✅ `get_balance`:70 | ❌ **no `get_positions`** | ✅ testnet exempt | ✅ `create_market_order`:135, `create_limit_order`:158 | ✅ `cancel_order`:204 | IMPLEMENTED | **in_adapter** — `_order_blocked`:122-133 before every write (:138,:161,:207) | api_key+secret(+password)/exchange; `testnet` flag | No positions read; crypto venues only |
| **futures** (`FuturesAdapter`, `futures_adapter.py`) | ❌ | ✅ `get_balance`:187 | ✅ `get_positions`:156 | ❌ none — every open is live | ✅ `open_position`:86, `close_position`:119 | ❌ | IMPLEMENTED | **in_adapter** — `_order_permission`:74-84 at :87,:120. ⚠️ `set_leverage`:54-72 **ungated** (V5.1 GAP-low, still open) | `{exchange}_api_key/secret` | `set_leverage` mutates live venue w/o check; no paper mode; no cancel |
| **global_arbitrage** (`global_arbitrage_adapter.py`) | ✅ scan/measure books | ✅ `get_balance`:374 | ❌ | ❌ | ✅ `execute_trade`:332 (2-leg) | ❌ | IMPLEMENTED | **in_adapter** — requires LIVE_ORDER on **both** venues :334-342 before any ccxt client | per-venue keys | No unwind if leg-2 fails → naked exposure; crypto only |
| **forex** (`ForexAdapter`, `forex_adapter.py`) | ✅ `get_prices`:60 (OANDA) | ✅ `get_balance`:177 | ✅ `get_positions`:149 | ✅ `environment="practice"` → fxpractice host | ✅ `place_order`:91 → POST orders :125 | ❌ (FOK market) | IMPLEMENTED | **in_adapter** — `forex_adapter.py:92-99` when env≠practice | OANDA bearer + account_id | Docstring claims "MT5 fallback" — **no MT5 code exists**; no cancel |
| **alpaca** (`AlpacaAdapter`, `stocks_adapter.py:9`) | ✅ `get_market_data`:230, options chain :261, `get_order`:132 | ✅ `get_account`:65 | ✅ `get_positions`:97 | ✅ default `paper-api.alpaca.markets` | ✅ `place_order`:164 → POST `/v2/orders` :204 | ❌ | IMPLEMENTED | **router_only** — `investment.py:496` `_order_gate`; adapter :164-228 has **NO check** (V5.1 GAP-low). `base_url` user-settable → live endpoint reachable | api_key+secret_key; base_url | Ungated adapter; endpoint dead today (`_fresh_adapter` skips `connect()` → `not_connected`); **US markets only — no CEDEARs/BYMA/AR** |
| **ibkr** (`IBKRAdapter`, `stocks_adapter.py:283`) | ❌ none | ✅ `get_account`:327 | ✅ `get_positions`:347 | ⚠️ implicit — TWS paper port 7497/4002 vs live 7496/4001, **not enforced in code** | ✅ `place_order`:372 → `ib.placeOrder` :420 (STK/OPT/FUT) | ❌ | IMPLEMENTED | **router_only** — `investment.py:549` `_order_gate`; adapter :372-431 has **NO check** | ib_insync + TWS/Gateway host:port (ib_insync **not installed** → connect() dry-run fallback sets `_connected=True` with no IB!) | Ungated adapter; paper/live decided only by port; no market data; no cancel |
| **polymarket** (`PolymarketAdapter`, `polymarket_adapter.py`) | ✅ gamma markets :58, CLOB prices :99 | ❌ | ❌ stub :186 | ❌ | ❌ `place_order`:154 = **STUB** returns `success:False`, zero HTTP | ❌ | STUB | not_applicable | api_key+secret (unused) | Cannot trade — EIP-712 signing unimplemented |
| **polymarket_clob** (`PolymarketCLOBAdapter`, `polymarket_clob_adapter.py`) | ✅ order book :80, prices :96, market info :174 | ❌ | ✅ `get_user_positions`:154 | ❌ | ✅ `place_order`:117 → `client.create_order` :141 | ❌ | IMPLEMENTED | **in_adapter** — :127-133 before `OrderArgs`/SDK | py-clob-client (install unverified) | No cancel; geo-restricted venue |
| **sports_betting** (`SportsBettingAdapter`, `sports_betting_adapter.py`) | ✅ `list_markets`:61 (Betfair) | ✅ `get_balance`:129 | ❌ | ❌ | ✅ `place_bet`:85 → POST placeOrders :97 | ❌ | IMPLEMENTED | **in_adapter** — :86-92 `sports_betting` ∈ EXECUTION_PROVIDERS (V5.1 fix) | Betfair user+pass+app_key | No bet cancel/lapse mgmt; geo-restricted |
| **freqtrade** (`FreqtradeAdapter`, `freqtrade_adapter.py`) | ❌ (delegated to CLI) | ❌ | ❌ | ✅ `dry_run=True` → `--dry-run` :345 | ✅ `start_bot(dry_run=False)`:325 spawns `freqtrade trade` | ❌ | IMPLEMENTED | **in_adapter** — :326-333 only when `dry_run=False` | freqtrade CLI + `freqtrade_user/config.json` env keys | Subprocess inherits live creds; no balance/positions API |
| **hummingbot** (`HummingbotAdapter`, `hummingbot_adapter.py`) | ❌ | ❌ | ❌ | ❌ none — every run is treated as live | ✅ `run_strategy`:195 spawns `hummingbot start` | ❌ (`stop_all` kills procs only) | IMPLEMENTED | **in_adapter** — :196-202 before `Popen` | `hummingbot_user/conf/*.yml` connector YAMLs | No paper mode (conservative); arbitrary YAML creds accepted |
| **memecoin** (`MemecoinAdapter`, `memecoin_adapter.py`) | ✅ token scan :54, rugcheck :134 | ❌ | ❌ | ❌ | ❌ `buy`:78/`sell`:108 = **unsigned Jupiter swap only** (`swap_built_unsigned`) | ❌ | STUB | not_applicable — cannot sign/broadcast | private_key+rpc (unused for signing) | No signing path exists; unofficial scan APIs |
| **aave / morpho / pendle / lido** (`defi_adapter.py`) | ✅ APY/market reads | ❌ | ❌ | n/a | ❌ read-only (GraphQL/JSON-RPC queries) | ❌ | IMPLEMENTED | not_applicable | none (public RPCs) | Read-only yield analytics; no supply/borrow execution |
| **memecoin_scanner** | ✅ new pairs/holders | ❌ | ❌ | n/a | ❌ discovery only | ❌ | IMPLEMENTED | not_applicable | none | Read-only |
| **onchain_analytics** | ✅ wallet/whale/protocol | ❌ | ❌ | n/a | ❌ analytics only | ❌ | IMPLEMENTED | not_applicable | optional Covalent/Alchemy keys | Read-only |
| **sentiment** | ✅ news/social/F&G | ❌ | ❌ | n/a | ❌ | ❌ | IMPLEMENTED | not_applicable | optional API keys | Read-only |
| **vectorbt / backtrader** (`quant_research_adapter.py`) | ✅ local backtests | ❌ | ❌ | n/a (local sim) | ❌ no venue writes | ❌ | IMPLEMENTED | not_applicable | none | Local research only |
| **agent_factory** | ❌ | ❌ | ❌ | n/a | ❌ LLM tool orchestration, no broker writes | ❌ | IMPLEMENTED | not_applicable | LLM API key | Re-audit if trading tools ever registered |
| **mt5_bridge** (NOT an adapter — `api/routers/trading_mt5.py` + `cores/trading/mt5/`) | ✅ status/positions/pnl via sidecar | ❌ | ✅ `/positions` :94 | ✅ router 404s when `TRADING_MODE=real` (:31-37) | ✅ `POST /order` :116 → `bridge_client.send_order` :86 → Windows sidecar | ❌ | IMPLEMENTED | **env_gate** — `TRADING_MODE` + ArmSession + risk; **`permissions.LIVE_ORDER` NEVER consulted; `mt5` ∉ EXECUTION_PROVIDERS** | bridge creds on Windows host only | **BROKEN today**: `mt5_risk.lot_ok`/`symbol_ok` don't exist → AttributeError→500 (accidental fail-closed). If helpers get added without ladder → ungated real orders |

## 2. V5.1 gate-coverage verification

Claim verified: **every in-repo order-write path reachable today is either
gated by `permissions.require(..., LIVE_ORDER)` before the write, gated at the
router, or cannot move money.** Details:

- **In-adapter gates confirmed before writes:** ccxt (`_order_blocked` helper,
  verified by AST-ordering test), futures `open/close_position`,
  global_arbitrage (both venues), forex (live env only), polymarket_clob,
  sports_betting, freqtrade (live only), hummingbot, plus out-of-scope-but-
  verified `RealExecutor`/`revenue_crypto`/`_live_execute` per
  `test_execution_gate_coverage.py` (39 tests green).
- **`EXECUTION_PROVIDERS`** (`cores/connections/permissions.py:128-142`) covers
  alpaca, ibkr, ccxt, binance, iol, ppi, revenue_crypto, forex, polymarket,
  jupiter, freqtrade, hummingbot, sports_betting. **`mt5`, `global_arbitrage`,
  `polymarket_clob`, `memecoin` are NOT listed** — arb/clob resolve per-venue
  or to `"ccxt"`/`"polymarket"` fallbacks; mt5 has no ladder path at all.
- **Open gaps (unchanged from V5.1, re-confirmed):**
  1. `AlpacaAdapter.place_order` / `IBKRAdapter.place_order` — ungated
     in-adapter (router-only). `base_url` spoofable to live Alpaca.
  2. `FuturesAdapter.set_leverage` — live venue mutation, no check.
  3. MT5 `/order` — env+session gate, not the ladder; currently 500s on
     missing `lot_ok`/`symbol_ok` (fail-closed by accident).
  4. `permissions.json` trust boundary (hand-edited LIVE grant) — accepted risk.
  5. Dormant `cores/polymarket/btc_latency_arb` — unimportable today; becomes
     HIGH if imports are fixed without a gate.

## 3. MT5 / Alpaca / IBKR deep audit

- **MT5:** no adapter exists under `core/investment/adapters/`. The only path
  is the Windows-sidecar bridge (`cores/trading/mt5/bridge_client.py` +
  `api/routers/trading_mt5.py`). Order flow: `_check_mode()` (404 if
  `TRADING_MODE=real`) → armed `ArmSession` → `mt5_risk.lot_ok`/
  `symbol_ok` (**both missing → AttributeError → HTTP 500**) →
  `send_order` POST to sidecar. Minimal safe implementation requires:
  (a) implement or remove the missing risk helpers, (b) integrate
  `permissions.require("mt5", LIVE_ORDER)` or formally accept the
  env-gate as the design and register `mt5` in EXECUTION_PROVIDERS docs,
  (c) sidecar-side auth review (separate trust domain).
- **Alpaca:** full v2 REST impl — account/positions/orders/market-data/
  options-chain. Paper by default; live reachable via `base_url` config.
  Router gate at `investment.py:451-466` (`_order_gate`: pause→409,
  `require(LIVE_ORDER)`→403). Endpoint additionally dead today because
  `_fresh_adapter` never calls `connect()`. **Blocked for live:** yes
  (router). **Paper:** functional once connect() is wired.
- **IBKR:** TWS/Gateway via `ib_insync` (not installed → `connect()` logs
  warning, sets `_connected=True` anyway — a "connected" adapter with no IB
  object; `place_order` then returns `{"error": "IB not initialized"}`,
  fail-safe). STK/OPT/FUT orders; no cancel, no market data. Router gate
  same as Alpaca.

## 4. Argentina-relevant gaps — BLOCKED, not paper-blocked

| Need | Status |
|---|---|
| CEDEARs (BYMA via brokers) | **MISSING** — no adapter; Alpaca/IBKR don't offer AR CEDEARs |
| BYMA / Mercado Argentino direct | **MISSING** — no protocol/API integration exists |
| Local AR brokers | **MISSING as order path** — `core/brokers/{binance,cex,iol,ppi}_client.py` are read-only sync clients (V5.1 entry #18); IOL/PPI have balances/holdings reads only, zero order endpoints |
| AR fiat on/off-ramp | Partial — `core/offramp_executor.py` builds manual P2P URLs only (no programmatic transfer, by design) |
| Crypto on/off ramp for AR | Jupiter/Solana paths exist but gated (`jupiter` LIVE_ORDER in RealExecutor) |

Consequence: **no Argentina equity/CEDEAR/bond order capability exists at
any permission level.** Paper-trading those markets is equally impossible —
there is no simulator for them either. Any AR-local strategy is
analysis-only today.

## 5. Paper vs blocked summary

- **Paper-capable today:** ccxt testnet, forex practice env, alpaca paper URL,
  ibkr TWS paper port (implicit), freqtrade `dry_run=True`, revenue_crypto
  PAPER/DRY_RUN modes.
- **Blocked without LIVE_ORDER ladder grant:** all `in_adapter` live paths,
  both-venue arbitrage, sports bets, hummingbot runs, live freqtrade.
- **Blocked structurally (no impl):** polymarket stub orders, memecoin
  unsigned-only, MT5 (env gate + broken), all DeFi writes, all AR-local.

## 6. Recommendations (for coordinator — NOT applied)

1. Add in-adapter LIVE_ORDER checks to `AlpacaAdapter.place_order` /
   `IBKRAdapter.place_order` (exempt paper base_url / paper TWS port) —
   closes the last `router_only` gaps. Note: `test_execution_gate_coverage.py`
   currently asserts the OLD ungated behavior and must be updated in the
   same commit.
2. Gate `FuturesAdapter.set_leverage` behind the venue's LIVE_ORDER.
3. Fix or remove `mt5_risk.lot_ok`/`symbol_ok`; decide env-gate vs ladder
   for MT5 and register `mt5` accordingly.
4. IBKR `connect()` ImportError fallback sets `_connected=True` with no IB —
   return False instead (fail-closed).
5. If AR market access becomes strategic: spec a BYMA/CEDEAR adapter +
   local broker (IOL/PPI) order path behind the same permission ladder.
