"""Machine-readable capability matrix for OWNEX investment adapters (V5.2).

Single source of truth for what each adapter under
``core/investment/adapters/`` can actually do, consumed by
``tests/test_broker_capability_matrix.py`` and rendered in
``docs/v5.2/BROKER_MATRIX.md``.

Vocabulary (honest, per V5.1 LIVE_ORDER_SAFETY conventions):

- ``availability``:
  - ``IMPLEMENTED``  — code path exists and is reachable; never exercised
    against the real venue in this audit.
  - ``AUTHENTICATED``— credential plumbing exists; real auth verified only
    against mocks.
  - ``CONNECTED``    — ``connect()`` succeeds in tests/mocks.
  - ``VERIFIED``     — proven end-to-end against the real venue. NOTHING in
    this matrix is VERIFIED for live money.
  - ``MISSING``      — no adapter/implementation exists.
  - ``STUB``         — method exists but cannot move money (returns a
    refusal/unsigned payload).
- ``live_order_gate``:
  - ``in_adapter``   — ``permissions.require(<provider>, LIVE_ORDER)`` runs
    inside the adapter before any SDK/network write.
  - ``router_only``  — only the HTTP router gates the write; the adapter
    itself is ungated (documented V5.1 gap).
  - ``env_gate``     — gated by ``TRADING_MODE`` env + session, NOT the
    permission ladder (MT5 sidecar path).
  - ``none``         — write path reachable with zero permission check
    (documented gap; must stay empty unless a gap is reintroduced).
  - ``not_applicable``— path cannot move real money (paper/testnet exempt,
    unsigned tx, read-only, or stub).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

Availability = Literal["IMPLEMENTED", "AUTHENTICATED", "CONNECTED", "VERIFIED", "MISSING", "STUB"]
GateKind = Literal["in_adapter", "router_only", "env_gate", "none", "not_applicable"]


@dataclass(frozen=True)
class AdapterCapabilities:
    """Declared capabilities for one adapter (or one broker path)."""

    name: str
    module: str
    class_name: str
    market_data: bool = False
    balance: bool = False
    positions: bool = False
    paper_trading: bool = False
    order_write: bool = False  # can place real orders / move money
    cancel: bool = False
    availability: Availability = "IMPLEMENTED"
    live_order_gate: GateKind = "not_applicable"
    gate_evidence: str = ""
    credentials: str = "none"
    gaps: tuple[str, ...] = field(default_factory=tuple)


CAPABILITIES: dict[str, AdapterCapabilities] = {
    # ── Crypto / multi-venue ──────────────────────────────────────────────
    "ccxt": AdapterCapabilities(
        name="ccxt",
        module="core.investment.adapters.ccxt_adapter",
        class_name="CCXTAdapter",
        market_data=True,  # get_ticker :84, get_ohlcv :103, get_order_book :112, get_exchange_info :239
        balance=True,  # get_balance :70
        positions=False,  # NO get_positions — known gap
        paper_trading=True,  # testnet config / exchange.test exempt from gate
        order_write=True,  # create_market_order :135, create_limit_order :158
        cancel=True,  # cancel_order :204
        availability="IMPLEMENTED",
        live_order_gate="in_adapter",
        gate_evidence="ccxt_adapter.py:122-133 (_order_blocked) before writes at :138,:161,:207",
        credentials="api_key+api_secret(+password) per exchange; testnet flag",
        gaps=("no positions read method", "no Argentina/CEDEAR access — crypto venues only"),
    ),
    "futures": AdapterCapabilities(
        name="futures",
        module="core.investment.adapters.futures_adapter",
        class_name="FuturesAdapter",
        market_data=False,  # no ticker/OHLCV read methods
        balance=True,  # get_balance :187
        positions=True,  # get_positions :156
        paper_trading=False,  # no dry-run mode — every open_position hits live venue
        order_write=True,  # open_position :86, close_position :119
        cancel=False,
        availability="IMPLEMENTED",
        live_order_gate="in_adapter",
        gate_evidence="futures_adapter.py _order_permission (:78) on open_position/close_position (intent-bound require_live_order) and set_leverage (:56, capability check) before ccxt",
        credentials="{exchange}_api_key/{exchange}_secret per venue",
        gaps=("no paper/dry-run path — blocked orders are the only safe mode",),
    ),
    "global_arbitrage": AdapterCapabilities(
        name="global_arbitrage",
        module="core.investment.adapters.global_arbitrage_adapter",
        class_name="GlobalArbitrageAdapter",
        market_data=True,  # scan_opportunities :125, measure_slippage :238 (order books)
        balance=True,  # get_balance :374 (aggregates per-venue ccxt balances)
        positions=False,
        paper_trading=False,
        order_write=True,  # execute_trade :332 — two-leg market orders
        cancel=False,
        availability="IMPLEMENTED",
        live_order_gate="in_adapter",
        gate_evidence="global_arbitrage_adapter.py:334-342 requires LIVE_ORDER on BOTH venues before any ccxt client",
        credentials="{exchange}_api_key/{exchange}_secret for each venue",
        gaps=("no cancel/hedge unwind path — failed second leg leaves naked exposure", "crypto venues only"),
    ),
    # ── Fiat / traditional brokers ───────────────────────────────────────
    "forex": AdapterCapabilities(
        name="forex",
        module="core.investment.adapters.forex_adapter",
        class_name="ForexAdapter",
        market_data=True,  # get_prices :60 (OANDA pricing)
        balance=True,  # get_balance :177 (account summary)
        positions=True,  # get_positions :149
        paper_trading=True,  # environment="practice" → api-fxpractice host, exempt from gate
        order_write=True,  # place_order :91 (OANDA market order POST)
        cancel=False,  # no cancel_order — orders are FOK market fills
        availability="IMPLEMENTED",
        live_order_gate="in_adapter",
        gate_evidence="forex_adapter.py:92-99 requires LIVE_ORDER when environment != 'practice'",
        credentials="OANDA api_key (bearer) + account_id; environment practice|live",
        gaps=("MT5 mentioned in docstring as 'fallback' but NO MT5 code path exists in this adapter", "no cancel/modify order"),
    ),
    "alpaca": AdapterCapabilities(
        name="alpaca",
        module="core.investment.adapters.stocks_adapter",
        class_name="AlpacaAdapter",
        market_data=True,  # get_market_data :230, get_option_chain :261, get_order :132
        balance=True,  # get_account :65
        positions=True,  # get_positions :97
        paper_trading=True,  # default base_url is paper-api.alpaca.markets
        order_write=True,  # place_order :164 → POST /v2/orders :204
        cancel=False,  # no cancel_order method
        availability="IMPLEMENTED",
        live_order_gate="in_adapter",
        gate_evidence="stocks_adapter.py AlpacaAdapter.place_order :188-195 require_live_order('alpaca') when base_url is not paper-api.alpaca.markets; router _order_gate :496 also applies",
        credentials="api_key + secret_key; base_url user-settable (paper vs live)",
        gaps=(
            "live detection is host-string based — a proxied/renamed live endpoint would be gated (fail-closed) but a paper host serving real fills would not",
            "order endpoint currently dead: _fresh_adapter never calls connect() → not_connected",
            "US equities/options/crypto only — NO CEDEARs, NO BYMA, NO Argentina market access",
            "no cancel_order",
        ),
    ),
    "ibkr": AdapterCapabilities(
        name="ibkr",
        module="core.investment.adapters.stocks_adapter",
        class_name="IBKRAdapter",
        market_data=False,  # no market data read methods (account/positions only)
        balance=True,  # get_account :327 (accountSummary)
        positions=True,  # get_positions :347
        paper_trading=True,  # TWS paper = port 7497/4002 (default 7497); live = 7496/4001 — enforced via _is_live_port
        order_write=True,  # place_order → ib.placeOrder (STK/OPT/FUT)
        cancel=False,  # no cancel_order method
        availability="IMPLEMENTED",
        live_order_gate="in_adapter",
        gate_evidence="stocks_adapter.py IBKRAdapter.place_order :414-420 require_live_order('ibkr') when _is_live_port() (non-paper port or paper:false); router _order_gate :549 also applies",
        credentials="ib_insync + TWS/Gateway host:port+client_id (NOT installed in this env)",
        gaps=(
            "ib_insync not installed → connect() falls back to dry-run mode (_connected=True with no IB!)",
            "paper/live decided by port or paper flag — custom paper ports must set paper:true explicitly",
            "no cancel_order; no market data reads",
        ),
    ),
    # ── Prediction markets ────────────────────────────────────────────────
    "polymarket": AdapterCapabilities(
        name="polymarket",
        module="core.investment.adapters.polymarket_adapter",
        class_name="PolymarketAdapter",
        market_data=True,  # get_markets :58 (gamma), get_market_prices :99 (CLOB prices)
        balance=False,
        positions=False,  # get_positions :186 returns [] — not implemented
        paper_trading=False,
        order_write=False,  # place_order :154 is a STUB — returns success:False, zero HTTP
        cancel=False,
        availability="STUB",
        live_order_gate="not_applicable",
        gate_evidence="polymarket_adapter.py:154-184 returns refusal stub; no order path exists",
        credentials="api_key+secret configured but unused by stub",
        gaps=("place_order cannot execute — EIP-712 signing not implemented", "positions/balance reads unimplemented"),
    ),
    "polymarket_clob": AdapterCapabilities(
        name="polymarket_clob",
        module="core.investment.adapters.polymarket_clob_adapter",
        class_name="PolymarketCLOBAdapter",
        market_data=True,  # get_order_book :80, get_market_prices :96, get_market_info :174
        balance=False,
        positions=True,  # get_user_positions :154 (by address)
        paper_trading=False,
        order_write=True,  # place_order :117 → client.create_order :141
        cancel=False,
        availability="IMPLEMENTED",
        live_order_gate="in_adapter",
        gate_evidence="polymarket_clob_adapter.py:127-133 requires LIVE_ORDER before OrderArgs/create_order",
        credentials="py-clob-client; host configurable (default clob.polymarket.com)",
        gaps=("no cancel_order", "requires py-clob-client (not verified installed)", "US-restricted geo — irrelevant for AR but noted"),
    ),
    # ── Sports betting ────────────────────────────────────────────────────
    "sports_betting": AdapterCapabilities(
        name="sports_betting",
        module="core.investment.adapters.sports_betting_adapter",
        class_name="SportsBettingAdapter",
        market_data=True,  # list_markets :61 (Betfair listMarketCatalogue)
        balance=True,  # get_balance :129 (getAccountFunds)
        positions=False,
        paper_trading=False,
        order_write=True,  # place_bet :85 → POST placeOrders :97
        cancel=False,
        availability="IMPLEMENTED",
        live_order_gate="in_adapter",
        gate_evidence="sports_betting_adapter.py:86-92 requires LIVE_ORDER (provider registered in EXECUTION_PROVIDERS since V5.1 fix)",
        credentials="Betfair username+password+app_key(+certs_path unused)",
        gaps=("no cancel/lapse-management of placed bets", "UK/EU-facing Betfair — geo-restricted, not reachable from AR retail typically"),
    ),
    # ── Bot frameworks (subprocess) ───────────────────────────────────────
    "freqtrade": AdapterCapabilities(
        name="freqtrade",
        module="core.investment.adapters.freqtrade_adapter",
        class_name="FreqtradeAdapter",
        market_data=False,  # delegates data to freqtrade CLI download-data
        balance=False,  # no direct balance read — freqtrade show-performance only
        positions=False,
        paper_trading=True,  # dry_run=True default → --dry-run flag :345-346
        order_write=True,  # start_bot(dry_run=False) :325 spawns live `freqtrade trade`
        cancel=False,
        availability="IMPLEMENTED",
        live_order_gate="in_adapter",
        gate_evidence="freqtrade_adapter.py:326-333 requires LIVE_ORDER only when dry_run=False",
        credentials="freqtrade CLI + freqtrade_user/config.json (env-substituted exchange keys)",
        gaps=("subprocess inherits config.json creds — gate is in Python only", "no positions/balance read API"),
    ),
    "hummingbot": AdapterCapabilities(
        name="hummingbot",
        module="core.investment.adapters.hummingbot_adapter",
        class_name="HummingbotAdapter",
        market_data=False,
        balance=False,
        positions=False,
        paper_trading=False,  # run_strategy always launches `hummingbot start` — no dry-run flag
        order_write=True,  # run_strategy :195 spawns hummingbot with connector creds
        cancel=False,  # stop_all :235 kills processes, not orders
        availability="IMPLEMENTED",
        live_order_gate="in_adapter",
        gate_evidence="hummingbot_adapter.py:196-202 requires LIVE_ORDER before subprocess.Popen",
        credentials="hummingbot_user/conf/*.yml connector YAMLs (api_key/secret)",
        gaps=("no paper mode — every run_strategy is treated as live (conservative)", "create_strategy_config accepts arbitrary YAML incl. live keys"),
    ),
    # ── Solana memecoins ──────────────────────────────────────────────────
    "memecoin": AdapterCapabilities(
        name="memecoin",
        module="core.investment.adapters.memecoin_adapter",
        class_name="MemecoinAdapter",
        market_data=True,  # scan_new_tokens :54, get_token_metrics :134 (rugcheck)
        balance=False,
        positions=False,
        paper_trading=False,
        order_write=False,  # buy :78 / sell :108 build UNSIGNED Jupiter swap tx only
        cancel=False,
        availability="STUB",
        live_order_gate="not_applicable",
        gate_evidence="memecoin_adapter.py:96-103,124-130 — 'swap_built_unsigned'; no sign/broadcast exists",
        credentials="private_key + rpc_url configured but never used for signing",
        gaps=("no signing/broadcast — cannot move funds by design", "scan endpoints (pumpfun.io/raydium.io) are speculative/unofficial"),
    ),
    # ── Read-only / research adapters (no order path) ─────────────────────
    "aave": AdapterCapabilities(
        name="aave",
        module="core.investment.adapters.defi_adapter",
        class_name="AaveAdapter",
        market_data=True,
        availability="IMPLEMENTED",
        live_order_gate="not_applicable",
        gate_evidence="defi_adapter.py — read-only APY/asset queries (GraphQL/JSON-RPC); no order methods",
        gaps=("read-only — no supply/borrow execution",),
    ),
    "morpho": AdapterCapabilities(
        name="morpho",
        module="core.investment.adapters.defi_adapter",
        class_name="MorphoAdapter",
        market_data=True,
        availability="IMPLEMENTED",
        live_order_gate="not_applicable",
        gate_evidence="defi_adapter.py — read-only market APY queries; no order methods",
        gaps=("read-only",),
    ),
    "pendle": AdapterCapabilities(
        name="pendle",
        module="core.investment.adapters.defi_adapter",
        class_name="PendleAdapter",
        market_data=True,
        availability="IMPLEMENTED",
        live_order_gate="not_applicable",
        gate_evidence="defi_adapter.py — read-only yield opportunity queries; no order methods",
        gaps=("read-only",),
    ),
    "lido": AdapterCapabilities(
        name="lido",
        module="core.investment.adapters.defi_adapter",
        class_name="LidoAdapter",
        market_data=True,
        availability="IMPLEMENTED",
        live_order_gate="not_applicable",
        gate_evidence="defi_adapter.py — read-only staking APY/metrics; no order methods",
        gaps=("read-only",),
    ),
    "memecoin_scanner": AdapterCapabilities(
        name="memecoin_scanner",
        module="core.investment.adapters.memecoin_scanner_adapter",
        class_name="MemecoinScannerAdapter",
        market_data=True,
        availability="IMPLEMENTED",
        live_order_gate="not_applicable",
        gate_evidence="memecoin_scanner_adapter.py — discovery/analyze only; no order methods",
    ),
    "onchain_analytics": AdapterCapabilities(
        name="onchain_analytics",
        module="core.investment.adapters.onchain_analytics_adapter",
        class_name="OnChainAnalyticsAdapter",
        market_data=True,
        availability="IMPLEMENTED",
        live_order_gate="not_applicable",
        gate_evidence="onchain_analytics_adapter.py — wallet/whale/protocol analytics; no order methods",
    ),
    "sentiment": AdapterCapabilities(
        name="sentiment",
        module="core.investment.adapters.sentiment_adapter",
        class_name="SentimentAnalyzerAdapter",
        market_data=True,
        availability="IMPLEMENTED",
        live_order_gate="not_applicable",
        gate_evidence="sentiment_adapter.py — news/social/fear-greed reads; no order methods",
    ),
    "vectorbt": AdapterCapabilities(
        name="vectorbt",
        module="core.investment.adapters.quant_research_adapter",
        class_name="VectorBTAdapter",
        market_data=True,
        availability="IMPLEMENTED",
        live_order_gate="not_applicable",
        gate_evidence="quant_research_adapter.py — local backtests only; no venue writes",
    ),
    "backtrader": AdapterCapabilities(
        name="backtrader",
        module="core.investment.adapters.quant_research_adapter",
        class_name="BacktraderAdapter",
        market_data=True,
        availability="IMPLEMENTED",
        live_order_gate="not_applicable",
        gate_evidence="quant_research_adapter.py — local backtests only; no venue writes",
    ),
    "agent_factory": AdapterCapabilities(
        name="agent_factory",
        module="core.investment.adapters.agent_factory_adapter",
        class_name="AgentFactory",
        market_data=False,
        availability="IMPLEMENTED",
        live_order_gate="not_applicable",
        gate_evidence="agent_factory_adapter.py — LLM agent orchestration; executes tool calls, no broker writes",
        gaps=("agent tool surface should be re-audited if trading tools are ever registered",),
    ),
}

# ── Broker paths that are NOT adapters under this directory ────────────────
# MT5 lives in cores/trading/mt5/ + api/routers/trading_mt5.py (Windows
# sidecar bridge), reachable only via /api/trading/mt5/* — documented here so
# the matrix covers every order path, adapter or not.
EXTERNAL_PATHS: dict[str, AdapterCapabilities] = {
    "mt5_bridge": AdapterCapabilities(
        name="mt5_bridge",
        module="api.routers.trading_mt5 + cores.trading.mt5.bridge_client",
        class_name="(router/sidecar, not an adapter)",
        market_data=True,  # GET /status, /positions, /pnl via sidecar
        balance=False,
        positions=True,  # GET /api/trading/mt5/positions
        paper_trading=True,  # router 404s when TRADING_MODE=real
        order_write=True,  # POST /api/trading/mt5/order → bridge_client.send_order :86
        cancel=False,
        availability="IMPLEMENTED",
        live_order_gate="env_gate",
        gate_evidence="api/routers/trading_mt5.py:31-37 (TRADING_MODE!=real → 404), :119-131 arm session + risk; permissions.LIVE_ORDER NEVER consulted; mt5 ∉ EXECUTION_PROVIDERS",
        credentials="bridge creds on Windows sidecar host only",
        gaps=(
            "BROKEN today: mt5_risk.lot_ok/symbol_ok do not exist (cores/trading/mt5/risk.py) → AttributeError → 500 (accidental fail-closed)",
            "if helpers are added without ladder integration → ungated real orders",
            "no cancel endpoint",
        ),
    ),
}

ALL_CAPABILITIES: dict[str, AdapterCapabilities] = {**CAPABILITIES, **EXTERNAL_PATHS}

# Adapters present in V5.1 scope that have NO implementation anywhere.
MISSING_BROKERS: dict[str, str] = {
    "byma_argentina": "No BYMA/Mercado Argentino adapter — CEDEARs, cauciones, letras unreachable",
    "local_ar_broker": "No local Argentine broker adapter (IOL/PPI read-only sync clients exist under core/brokers but have NO order path)",
    "mt5_adapter": "No MT5 adapter under core/investment/adapters — only the env-gated sidecar router above",
}
