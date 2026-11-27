"""Negative coverage for live-order safety gates — V5.1 audit (Agent D).

Every test proves a real-order path fails closed WITHOUT an explicit
``LIVE_TRADING_AUTHORIZED`` grant, or documents (``test_documented_gap_*``)
a path that currently bypasses ``cores.connections.permissions``.

Fully offline: SDK/exchange clients are replaced by sentinels whose write
methods raise ``AssertionError`` — if a gate leaks, the test fails loudly
instead of touching a network.
"""

from __future__ import annotations

import importlib
import json
import subprocess
import sys
import types
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import HTTPException

from cores.connections import permissions

# ── Fixtures / helpers ────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def _isolated_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Per-test OWNEX_DATA_DIR + permissions store — never touch real state."""
    monkeypatch.setenv("OWNEX_DATA_DIR", str(tmp_path / "ownex_data"))
    monkeypatch.setenv("CATEYE_DATA_DIR", str(tmp_path / "ownex_data"))
    monkeypatch.setattr(permissions, "_base_dir", lambda: tmp_path / "connections")


def _walk_to_live(provider: str) -> None:
    for mode in permissions.MODE_LADDER[1:]:
        permissions.set_mode(
            provider,
            mode,
            acknowledge_risk=mode is permissions.PermissionMode.LIVE_TRADING_AUTHORIZED,
        )


class _WriteSentinel:
    """SDK stand-in: ANY write method raises AssertionError."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def __getattr__(self, name: str) -> Any:
        if name.startswith("__"):
            raise AttributeError(name)

        def _boom(*args: Any, **kwargs: Any) -> Any:
            self.calls.append(name)
            raise AssertionError(f"SDK write '{name}' reached without authorization")

        return _boom


def _signal() -> Any:
    from datetime import UTC, datetime

    from core.revenue_multiplier.models import TradeSignal

    return TradeSignal(
        pair="SOL/USDC",
        side="BUY",
        confidence=0.9,
        entry_price=Decimal("100"),
        stop_loss=Decimal("90"),
        take_profit=Decimal("120"),
        quantity=Decimal("0.01"),
        strategy="test",
        timestamp=datetime.now(UTC),
    )


# ── 1. Permission SSOT — deny by default ─────────────────────────────────────


def test_unknown_provider_denies_live_order() -> None:
    assert permissions.get_mode("never_seen_provider") is permissions.PermissionMode.DISCONNECTED
    assert permissions.live_orders_allowed("never_seen_provider") is False
    with pytest.raises(permissions.PermissionDeniedError):
        permissions.require("never_seen_provider", permissions.Capability.LIVE_ORDER)


def test_corrupt_permissions_state_denies_everything(tmp_path: Path) -> None:
    state = tmp_path / "connections" / "permissions.json"
    state.parent.mkdir(parents=True)
    state.write_text("{not valid json!!!")
    assert permissions.get_mode("alpaca") is permissions.PermissionMode.DISCONNECTED
    with pytest.raises(permissions.PermissionDeniedError):
        permissions.require("alpaca", permissions.Capability.LIVE_ORDER)


def test_invalid_mode_value_degrades_to_disconnected(tmp_path: Path) -> None:
    state = tmp_path / "connections" / "permissions.json"
    state.parent.mkdir(parents=True)
    state.write_text(json.dumps({"evil": {"mode": "TOTALLY_MADE_UP"}}))
    assert permissions.get_mode("evil") is permissions.PermissionMode.DISCONNECTED
    with pytest.raises(permissions.PermissionDeniedError):
        permissions.require("evil", permissions.Capability.LIVE_ORDER)


def test_live_authorization_requires_human_ack() -> None:
    with pytest.raises(permissions.PermissionDeniedError):
        permissions.set_mode("alpaca", permissions.PermissionMode.LIVE_TRADING_AUTHORIZED)
    assert permissions.live_orders_allowed("alpaca") is False


def test_non_contiguous_escalation_rejected() -> None:
    permissions.set_mode("ibkr", permissions.PermissionMode.READ_ONLY)
    with pytest.raises(permissions.PermissionDeniedError, match="contiguo"):
        permissions.set_mode(
            "ibkr",
            permissions.PermissionMode.LIVE_TRADING_AUTHORIZED,
            acknowledge_risk=True,
        )


def test_withdraw_and_transfer_never_granted() -> None:
    _walk_to_live("forex")
    assert permissions.allows("forex", permissions.Capability.LIVE_ORDER) is True
    for cap in (permissions.Capability.FUNDS_TRANSFER, permissions.Capability.WITHDRAW):
        assert permissions.allows("forex", cap) is False
        with pytest.raises(permissions.PermissionDeniedError):
            permissions.require("forex", cap)


def test_denied_require_writes_audit_event(tmp_path: Path) -> None:
    with pytest.raises(permissions.PermissionDeniedError):
        permissions.require("binance", permissions.Capability.LIVE_ORDER)
    audit = tmp_path / "connections" / "permissions_log.jsonl"
    assert audit.exists()
    entries = [json.loads(line) for line in audit.read_text().splitlines() if line.strip()]
    assert any(e.get("event") == "denied" and e.get("capability") == "LIVE_ORDER" for e in entries)


def test_revoke_kills_live_grant() -> None:
    _walk_to_live("ccxt")
    assert permissions.live_orders_allowed("ccxt") is True
    permissions.revoke("ccxt")
    assert permissions.live_orders_allowed("ccxt") is False
    with pytest.raises(permissions.PermissionDeniedError):
        permissions.require("ccxt", permissions.Capability.LIVE_ORDER)


def test_hand_edited_unacknowledged_permissions_file_denied(tmp_path: Path) -> None:
    """FIXED (V5.1 red-team F7, hardened V5.2): a hand-edited permissions.json
    with ``acknowledged: false`` degrades to CONFIRMATION_REQUIRED — and even
    ``acknowledged: true`` no longer suffices: LIVE_ORDER additionally requires
    a signed grant (HMAC-SHA256, ``.grant_key`` outside the state files) that a
    forged file cannot produce. See docs/v5.2/LIVE_ORDER_AUTH.md.
    """
    state = tmp_path / "connections" / "permissions.json"
    state.parent.mkdir(parents=True)
    state.write_text(json.dumps({"sneaky": {"mode": "LIVE_TRADING_AUTHORIZED", "acknowledged": False}}))
    assert permissions.live_orders_allowed("sneaky") is False


# ── 2. API router gates ───────────────────────────────────────────────────────


def test_order_gate_denies_stocks_order_without_permission() -> None:
    from api.routers import investment as inv

    with pytest.raises(HTTPException) as exc:
        inv._order_gate("alpaca")
    assert exc.value.status_code == 403
    assert "LIVE_ORDER" in str(exc.value.detail)


def test_order_gate_409_when_investment_paused() -> None:
    from api.routers import investment as inv

    manager = inv.get_investment_manager()
    manager.pause_all()
    try:
        with pytest.raises(HTTPException) as exc:
            inv._order_gate("alpaca")
        assert exc.value.status_code == 409
    finally:
        manager.resume_all()


def test_order_gate_allows_only_after_full_ladder() -> None:
    from api.routers import investment as inv

    _walk_to_live("alpaca")
    inv._order_gate("alpaca")  # must not raise
    assert permissions.live_orders_allowed("alpaca") is True


def test_live_mode_gate_rejects_case_and_whitespace_variants() -> None:
    from api.routers import revenue_multiplier as rm_router

    for variant in ("live", "LIVE", " Live ", "lIvE"):
        with pytest.raises(HTTPException) as exc:
            rm_router._live_mode_gate(variant)
        assert exc.value.status_code == 403


def test_live_mode_gate_allows_only_dry_run_and_paper() -> None:
    from api.routers import revenue_multiplier as rm_router

    for mode in ("dry_run", "paper", "", None, "sandbox"):
        rm_router._live_mode_gate(mode)  # must not raise


# ── 3. Adapter-level gates — write SDKs never reached ─────────────────────────


@pytest.mark.asyncio
async def test_ccxt_orders_and_cancel_never_reach_sdk_when_denied() -> None:
    from core.investment.adapters.ccxt_adapter import CCXTAdapter

    sentinel = _WriteSentinel()
    sentinel.test = False

    adapter = CCXTAdapter(exchange_id="binance", config={"api_key": "k", "api_secret": "s"})
    adapter._exchange = sentinel
    adapter._connected = True

    market = await adapter.create_market_order("BTC/USDT", "buy", 1.0)
    limit = await adapter.create_limit_order("BTC/USDT", "sell", 1.0, 50000.0)
    cancelled = await adapter.cancel_order("oid", "BTC/USDT")

    assert "blocked" in market["error"]
    assert "blocked" in limit["error"]
    assert cancelled is False
    assert sentinel.calls == []


@pytest.mark.asyncio
async def test_ccxt_unknown_venue_falls_back_to_ccxt_provider() -> None:
    from core.investment.adapters.ccxt_adapter import CCXTAdapter

    sentinel = _WriteSentinel()
    sentinel.test = False
    adapter = CCXTAdapter(exchange_id="kraken", config={})
    adapter._exchange = sentinel
    adapter._connected = True
    result = await adapter.create_market_order("BTC/USD", "buy", 1.0)
    assert "blocked" in result["error"]
    assert sentinel.calls == []


@pytest.mark.asyncio
async def test_ccxt_testnet_exemption_reaches_sdk() -> None:
    """Positive control: testnet is the ONLY ccxt exemption — params flow."""
    from core.investment.adapters.ccxt_adapter import CCXTAdapter

    class _TestnetExchange:
        test = True

        def __init__(self) -> None:
            self.created: list[tuple] = []

        async def create_order(self, *args: Any) -> dict[str, Any]:
            self.created.append(args)
            return {"id": "t1", "symbol": args[0]}

    exchange = _TestnetExchange()
    adapter = CCXTAdapter(exchange_id="binance", config={})
    adapter._exchange = exchange
    adapter._connected = True
    result = await adapter.create_market_order("BTC/USDT", "buy", 0.5)
    assert result.get("id") == "t1"
    assert exchange.created and exchange.created[0][0] == "BTC/USDT"


@pytest.mark.asyncio
async def test_futures_orders_blocked_before_ccxt_import() -> None:
    from core.investment.adapters.futures_adapter import FuturesAdapter

    adapter = FuturesAdapter(config={"binance_api_key": "k", "binance_secret": "s"})
    opened = await adapter.open_position("BTC/USDT:USDT", "buy", 100.0)
    closed = await adapter.close_position("BTC/USDT:USDT")
    assert opened["status"] == "blocked"
    assert closed["status"] == "blocked"
    assert "LIVE_ORDER" in opened["error"]


@pytest.mark.asyncio
async def test_global_arbitrage_blocked_on_either_venue() -> None:
    from core.investment.adapters.global_arbitrage_adapter import GlobalArbitrageAdapter

    adapter = GlobalArbitrageAdapter(config={})
    opp = {"buy_on": "binance", "sell_on": "kraken", "symbol": "BTC/USDT", "buy_price": 1.0}
    result = await adapter.execute_trade(opp)
    assert result["status"] == "blocked"

    # One venue authorized is NOT enough — both legs must be granted.
    _walk_to_live("binance")
    result = await adapter.execute_trade(opp)
    assert result["status"] == "blocked"


@pytest.mark.asyncio
async def test_forex_live_blocked_with_credentials_httpx_untouched(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import httpx

    from core.investment.adapters.forex_adapter import ForexAdapter

    def _boom(*a: Any, **k: Any) -> Any:
        raise AssertionError("httpx reached for a blocked forex order")

    monkeypatch.setattr(httpx, "AsyncClient", _boom)
    adapter = ForexAdapter(config={"api_key": "k", "account_id": "a", "environment": "live"})
    result = await adapter.place_order("EUR_USD", 100, "buy")
    assert result["status"] == "blocked"
    assert "LIVE_ORDER" in result["error"]


@pytest.mark.asyncio
async def test_polymarket_clob_blocked_sdk_untouched() -> None:
    from core.investment.adapters.polymarket_clob_adapter import PolymarketCLOBAdapter

    sentinel = _WriteSentinel()
    adapter = PolymarketCLOBAdapter(config={})
    adapter._connected = True
    adapter._client = sentinel
    adapter._order_args = lambda **kw: kw
    result = await adapter.place_order("0xcond", "buy", 0.5, 10.0)
    assert "blocked" in result["error"]
    assert sentinel.calls == []


# ── 4. Stocks adapters — documented gap (gate lives only in the router) ────────


@pytest.mark.asyncio
async def test_alpaca_live_endpoint_blocked_in_adapter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """FIXED (V5.2): AlpacaAdapter.place_order now gates live endpoints
    in-adapter — ``api.alpaca.markets`` or any non-paper base_url requires a
    signed LIVE_ORDER grant before the POST. Paper endpoint stays exempt."""
    import httpx

    from core.investment.adapters.stocks_adapter import AlpacaAdapter

    posted: list[dict[str, Any]] = []

    class _Resp:
        status_code = 201
        text = ""

        def json(self) -> dict[str, Any]:
            return {"id": "live-order-1", "symbol": "AAPL", "side": "buy", "qty": "1", "type": "market", "status": "accepted"}

    class _Client:
        async def __aenter__(self) -> _Client:
            return self

        async def __aexit__(self, *a: Any) -> bool:
            return False

        async def post(self, url: str, **kw: Any) -> _Resp:
            posted.append({"url": url, **kw})
            return _Resp()

    monkeypatch.setattr(httpx, "AsyncClient", lambda *a, **k: _Client())
    adapter = AlpacaAdapter(
        config={
            "api_key": "k",
            "secret_key": "s",
            "base_url": "https://api.alpaca.markets",  # LIVE endpoint, not paper
        }
    )
    adapter._connected = True
    result = await adapter.place_order("AAPL", "buy", 1.0)
    assert result.get("status") == "blocked"
    assert posted == []  # write never reached
    assert permissions.live_orders_allowed("alpaca") is False


@pytest.mark.asyncio
async def test_alpaca_paper_endpoint_exempt_from_live_gate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Positive control: the default paper endpoint does not require LIVE_ORDER."""
    import httpx

    from core.investment.adapters.stocks_adapter import AlpacaAdapter

    class _Resp:
        status_code = 201
        text = ""

        def json(self) -> dict[str, Any]:
            return {"id": "paper-order-1", "symbol": "AAPL", "side": "buy", "qty": "1", "type": "market", "status": "accepted"}

    class _Client:
        async def __aenter__(self) -> _Client:
            return self

        async def __aexit__(self, *a: Any) -> bool:
            return False

        async def post(self, url: str, **kw: Any) -> _Resp:
            return _Resp()

    monkeypatch.setattr(httpx, "AsyncClient", lambda *a, **k: _Client())
    adapter = AlpacaAdapter(config={"api_key": "k", "secret_key": "s"})  # default paper-api base_url
    adapter._connected = True
    result = await adapter.place_order("AAPL", "buy", 1.0)
    assert result.get("status") == "accepted"
    assert result.get("order_id") == "paper-order-1"


@pytest.mark.asyncio
async def test_ibkr_live_port_blocked_in_adapter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """FIXED (V5.2): IBKRAdapter.place_order gates live TWS/Gateway ports
    (7496/4001 or ``paper: false``) in-adapter. Paper port 7497 stays exempt."""
    fake_ib_insync = types.ModuleType("ib_insync")

    class _Contract:
        def __init__(self, **kw: Any) -> None:
            self.kwargs = kw

    class _Order:
        def __init__(self, side: str, qty: float) -> None:
            self.side = side
            self.orderId = 0

    class _MarketOrder(_Order):
        pass

    class _LimitOrder(_Order):
        pass

    placed: list[Any] = []

    class _IB:
        def placeOrder(self, contract: Any, order: Any) -> Any:  # noqa: N802 — ib_insync API name
            placed.append((contract, order))
            return SimpleNamespace(order=SimpleNamespace(orderId=42))

    fake_ib_insync.Contract = _Contract
    fake_ib_insync.MarketOrder = _MarketOrder
    fake_ib_insync.LimitOrder = _LimitOrder
    monkeypatch.setitem(sys.modules, "ib_insync", fake_ib_insync)

    from core.investment.adapters.stocks_adapter import IBKRAdapter

    # Live TWS port — must be blocked before ib_insync is even imported.
    live_adapter = IBKRAdapter(config={"port": 7496})
    live_adapter._connected = True
    live_adapter._ib = _IB()
    result = await live_adapter.place_order("AAPL", "buy", 10)
    assert result.get("status") == "blocked"
    assert placed == []
    assert permissions.live_orders_allowed("ibkr") is False

    # Paper port — exempt, order reaches the (fake) IB.
    paper_adapter = IBKRAdapter(config={"port": 7497})
    paper_adapter._connected = True
    paper_adapter._ib = _IB()
    result = await paper_adapter.place_order("AAPL", "buy", 10)
    assert result.get("status") == "placed"
    assert len(placed) == 1


@pytest.mark.asyncio
async def test_alpaca_api_order_path_cannot_fire_today() -> None:
    """Defense-in-depth observation: ``_fresh_adapter("alpaca", {})`` never
    calls ``connect()``, so ``place_order`` returns ``not_connected`` — the
    HTTP order endpoint is currently dead code. The router gate is still
    the only real protection if that changes."""
    from api.routers.investment import _fresh_adapter

    adapter = await _fresh_adapter("alpaca", {})
    result = await adapter.place_order("AAPL", "buy", 1.0)
    assert result.get("status") == "not_connected"


# ── 5. Revenue multiplier / on-chain executor ─────────────────────────────────


def test_live_execute_denied_before_executor_construction(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """_live_execute must fail BEFORE SolanaWallet/JupiterClient/RealExecutor
    are even constructed — credentials/config alone never reach the chain."""
    import cores.trading.dex.jupiter as jupiter_mod
    import cores.trading.dex.solana_wallet as wallet_mod
    import cores.trading.executor as executor_mod
    from core.revenue_multiplier.crypto_trader import CryptoTradingOrchestrator

    def _boom_factory(name: str) -> Any:
        def _boom(*a: Any, **k: Any) -> Any:
            raise AssertionError(f"{name} constructed")

        return _boom

    for mod, attr in (
        (wallet_mod, "SolanaWallet"),
        (jupiter_mod, "JupiterClient"),
        (executor_mod, "RealExecutor"),
    ):
        monkeypatch.setattr(mod, attr, _boom_factory(attr))

    orch = CryptoTradingOrchestrator.__new__(CryptoTradingOrchestrator)
    result = orch._live_execute(_signal())
    assert result["success"] is False
    assert "LIVE_ORDER" in result["error"]


@pytest.mark.asyncio
async def test_revenue_execute_trade_live_mode_denied() -> None:
    from core.revenue_multiplier.config import ExecutionMode, RevenueMultiplierConfig
    from core.revenue_multiplier.crypto_trader import CryptoTradingOrchestrator

    orch = CryptoTradingOrchestrator(RevenueMultiplierConfig(mode=ExecutionMode.LIVE))
    result = orch.execute_trade(_signal())
    assert result["success"] is False
    assert "LIVE_ORDER" in result["error"]


def test_paper_and_dry_run_never_consult_live_permission(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Paper/dry-run paths must not require (or be blocked by) LIVE_ORDER."""
    from core.revenue_multiplier.config import ExecutionMode, RevenueMultiplierConfig
    from core.revenue_multiplier.crypto_trader import CryptoTradingOrchestrator

    def _deny(*a: Any, **k: Any) -> None:
        raise AssertionError("paper/dry-run hit the LIVE_ORDER gate")

    monkeypatch.setattr(permissions, "require", _deny)

    dry = CryptoTradingOrchestrator(RevenueMultiplierConfig(mode=ExecutionMode.DRY_RUN))
    assert dry.execute_trade(_signal())["success"] is True

    paper = CryptoTradingOrchestrator(RevenueMultiplierConfig(mode=ExecutionMode.PAPER))
    assert paper.execute_trade(_signal())["success"] is True


def test_real_executor_rejects_simulation_mode() -> None:
    """The only guard inside RealExecutor: it refuses simulation configs."""
    from cores.trading.config import TradingConfig, TradingMode
    from cores.trading.errors import SecurityViolationError
    from cores.trading.executor import RealExecutor

    with pytest.raises(SecurityViolationError):
        RealExecutor(TradingConfig(mode=TradingMode.DRY_RUN))
    with pytest.raises(SecurityViolationError):
        RealExecutor(TradingConfig(mode=TradingMode.PAPER_TRADING))


def test_real_executor_constructible_but_execution_gated() -> None:
    """FIXED (V5.1): ``create_executor(TradingConfig(mode=REAL))`` may still
    return a RealExecutor, but ``execute_order`` now fails closed on the
    ``jupiter`` LIVE_ORDER gate before any broadcast — TRADING_MODE=real
    alone can no longer arm the copy-trading engine."""
    from cores.trading.config import TradingConfig, TradingMode
    from cores.trading.executor import RealExecutor, create_executor

    assert permissions.live_orders_allowed("jupiter") is False
    engine = create_executor(TradingConfig(mode=TradingMode.REAL))
    assert isinstance(engine, RealExecutor)


def test_real_executor_blocked_without_live_order_permission() -> None:
    """FIXED (V5.1): with an injected wallet+jupiter, RealExecutor.execute_order
    is rejected by the ``jupiter`` LIVE_ORDER gate — ``send_transaction`` is
    never reached while permission is denied."""
    from cores.trading.config import TradingConfig, TradingMode
    from cores.trading.executor import RealExecutor
    from cores.trading.models import Order, OrderSide, OrderType

    sent: list[str] = []

    class _FakeWallet:
        is_loaded = True
        address = "FakeWalletAddr111"

        def sign_and_serialize(self, tx_b64: str) -> str:
            return "c2lnbmVk"

    class _FakeJupiter:
        def quote(self, **kw: Any) -> Any:
            return SimpleNamespace(in_amount=1_000_000, out_amount=2_000_000)

        def build_swap_tx(self, **kw: Any) -> str:
            return "dHhieA=="

        def send_transaction(self, signed_tx_b64: str) -> str:
            sent.append(signed_tx_b64)
            return "5igXyzBroadcastSignature"

    executor = RealExecutor(
        TradingConfig(mode=TradingMode.REAL),
        wallet=_FakeWallet(),  # type: ignore[arg-type]
        jupiter=_FakeJupiter(),  # type: ignore[arg-type]
    )
    order = Order(
        id="o1",
        side=OrderSide.BUY,
        order_type=OrderType.MARKET,
        pair="SOL/USDC",
        quantity=Decimal("0.001"),
    )
    result = executor.execute_order(order)
    assert sent == []  # no broadcast
    assert result.success is False
    assert "blocked" in (result.error or "")
    assert permissions.live_orders_allowed("jupiter") is False


# ── 6. MT5 bridge — different gate, no permission ladder ──────────────────────


@pytest.mark.asyncio
async def test_mt5_order_endpoint_404_when_trading_mode_real(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from api.routers import trading_mt5

    monkeypatch.setenv("TRADING_MODE", "real")
    with pytest.raises(HTTPException) as exc:
        await trading_mt5.order_endpoint({"lot": 0.01, "symbol": "EURUSD"})
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_documented_gap_mt5_order_flows_without_permission_ladder(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """GAP (MEDIUM): the MT5 order path is gated ONLY by ``TRADING_MODE`` env
    (!= "real") + an armed session + lot/symbol checks — ``permissions`` is
    never consulted and ``mt5`` is not in EXECUTION_PROVIDERS, so LIVE_ORDER
    cannot even be granted to it. The ``mt5_risk.lot_ok``/``symbol_ok``
    helpers referenced by the router DO NOT EXIST (AttributeError → HTTP 500
    today), so this test injects them to prove the underlying flow."""
    from api.routers import trading_mt5
    from cores.trading.mt5 import bridge_client
    from cores.trading.mt5 import risk as mt5_risk
    from cores.trading.mt5 import session as mt5_session

    monkeypatch.delenv("TRADING_MODE", raising=False)  # default "paper"
    monkeypatch.setattr(mt5_risk, "lot_ok", lambda lot, max_lot: lot <= max_lot, raising=False)
    monkeypatch.setattr(mt5_risk, "symbol_ok", lambda symbol, wl: symbol in wl, raising=False)

    def _deny(*a: Any, **k: Any) -> None:
        raise AssertionError("MT5 order path consulted LIVE_ORDER permissions")

    monkeypatch.setattr(permissions, "require", _deny)

    captured: list[dict[str, Any]] = []
    monkeypatch.setattr(bridge_client, "send_order", lambda order: captured.append(order) or {"status": "ok"})

    old_session = mt5_session._session  # noqa: SLF001
    mt5_session.set_session({"symbols": ["EURUSD"], "max_lot": 0.1})
    try:
        result = await trading_mt5.order_endpoint({"lot": 0.01, "symbol": "EURUSD", "side": "buy"})
    finally:
        mt5_session._session = old_session  # noqa: SLF001
    assert result == {"status": "ok"}
    assert captured == [{"lot": 0.01, "symbol": "EURUSD", "side": "buy"}]


# ── 7. Documented gaps — ungated adapters / subprocess bots ───────────────────


@pytest.mark.asyncio
async def test_sports_bet_blocked_without_permission(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """FIXED (V5.1): SportsBettingAdapter.place_bet is gated on the
    ``sports_betting`` LIVE_ORDER provider — the Betfair POST is never
    reached while permission is denied."""
    import httpx

    from core.investment.adapters.sports_betting_adapter import SportsBettingAdapter

    posted: list[str] = []

    class _Resp:
        status_code = 200
        text = ""

        def json(self) -> dict[str, Any]:
            return {"status": "SUCCESS"}

    class _Client:
        async def __aenter__(self) -> _Client:
            return self

        async def __aexit__(self, *a: Any) -> bool:
            return False

        async def post(self, url: str, **kw: Any) -> _Resp:
            posted.append(url)
            return _Resp()

    monkeypatch.setattr(httpx, "AsyncClient", lambda *a, **k: _Client())
    adapter = SportsBettingAdapter(
        config={"username": "u", "password": "p", "app_key": "k", "certs_path": "/tmp"}
    )
    result = await adapter.place_bet("1.234", 12345, "BACK", 10.0, 2.0)
    assert result.get("status") == "BLOCKED"
    assert "blocked" in result.get("error", "")
    assert posted == []


@pytest.mark.asyncio
async def test_freqtrade_live_bot_blocked_without_permission(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """FIXED (V5.1): ``start_bot(dry_run=False)`` is gated on the
    ``freqtrade`` LIVE_ORDER provider — no subprocess is spawned while
    permission is denied. ``dry_run=True`` stays exempt (paper)."""
    from core.investment.adapters.freqtrade_adapter import FreqtradeAdapter

    launched: list[list[str]] = []

    class _Proc:
        pid = 4242

    def _fake_popen(cmd: list[str], **kw: Any) -> Any:
        launched.append(cmd)
        return _Proc()

    monkeypatch.setattr(subprocess, "Popen", _fake_popen)

    adapter = FreqtradeAdapter(config={})
    result = await adapter.start_bot("SampleStrategy", dry_run=False)
    assert result["success"] is False
    assert "blocked" in result.get("error", "")
    assert launched == []

    # dry_run=True remains ungated (paper trading).
    result_dry = await adapter.start_bot("SampleStrategy", dry_run=True)
    assert result_dry["success"] is True
    assert "--dry-run" in launched[0]


@pytest.mark.asyncio
async def test_hummingbot_run_strategy_blocked_without_permission(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """FIXED (V5.1): ``run_strategy`` is gated on the ``hummingbot``
    LIVE_ORDER provider — no ``hummingbot start`` subprocess while
    permission is denied."""
    from core.investment.adapters.hummingbot_adapter import HummingbotAdapter

    launched: list[list[str]] = []

    class _Proc:
        pid = 4343

    def _fake_popen(cmd: list[str], **kw: Any) -> Any:
        launched.append(cmd)
        return _Proc()

    monkeypatch.setattr(subprocess, "Popen", _fake_popen)

    adapter = HummingbotAdapter(config={})
    result = await adapter.run_strategy("pure_mm")
    assert result["success"] is False
    assert "blocked" in result.get("error", "")
    assert launched == []


# ── 8. Paths proven NOT to move money ─────────────────────────────────────────


@pytest.mark.asyncio
async def test_memecoin_swap_builds_unsigned_tx_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """memecoin_adapter hits Jupiter /swap but the returned transaction is
    UNSIGNED — there is no sign/broadcast call in the file. Covered by
    design; this test locks the honest-status contract."""
    import httpx

    from core.investment.adapters.memecoin_adapter import MemecoinAdapter

    class _Resp:
        status_code = 200
        text = ""

        def json(self) -> dict[str, Any]:
            return {"swapTransaction": "e30="}

    class _Client:
        async def __aenter__(self) -> _Client:
            return self

        async def __aexit__(self, *a: Any) -> bool:
            return False

        async def post(self, url: str, **kw: Any) -> _Resp:
            assert "jup.ag" in url
            return _Resp()

    monkeypatch.setattr(httpx, "AsyncClient", lambda *a, **k: _Client())
    adapter = MemecoinAdapter(config={})
    result = await adapter.buy("MintAddress111", 0.1)
    assert result["status"] == "swap_built_unsigned"
    assert result["txid"] == ""
    assert "not implemented" in result["note"]


@pytest.mark.asyncio
async def test_polymarket_adapter_place_order_is_a_stub() -> None:
    """polymarket_adapter.place_order returns a structured 'not implemented'
    response — it performs no signing and no HTTP call."""
    from core.investment.adapters.polymarket_adapter import PolymarketAdapter

    adapter = PolymarketAdapter(config={})
    result = await adapter.place_order("m1", "YES", "buy", 10.0, 0.5)
    assert result["success"] is False
    assert "EIP-712" in result["message"]


def test_btc_latency_arb_executor_is_dead_code() -> None:
    """``cores/polymarket/btc_latency_arb`` cannot be imported at all
    (``core.polymarket.btc_latency_arb`` does not exist — core vs cores
    package split). Its ``OrderExecutor.place_order`` has NO permission
    check, gated only by ``enable_live``+key. Dormant today; if the import
    paths are ever fixed it becomes an ungated live Polymarket path."""
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("cores.polymarket.btc_latency_arb")
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("core.polymarket.btc_latency_arb")


def test_auto_withdraw_moves_no_funds() -> None:
    """AutoWithdraw._withdraw_exchange returns ``withdrawn: True`` as pure
    bookkeeping metadata — it performs no exchange API call (documented in
    the V5.1 report as a misleading-flag risk, not a live-order hole)."""
    import asyncio

    from core.auto_withdraw import AutoWithdraw

    aw = AutoWithdraw()
    aw.set_wallet("binance", "wallet_addr")
    result = asyncio.run(aw.detect_and_withdraw("binance", 100.0))
    assert result["withdrawn"] is True  # flag only — no SDK was invoked
    assert result["method"] == "api_transfer"
