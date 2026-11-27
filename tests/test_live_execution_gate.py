"""Fail-closed gates for real execution paths (V4.1 ETAPA 0 / V5).

Credentials or a session token alone must NEVER enable real orders:
- revenue_multiplier live mode requires LIVE_TRADING_AUTHORIZED via the
  audited permission ladder (cores.connections.permissions).
- Trading router honors TRADING_MODE env (from_env) instead of hard-coded dry run.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest
from fastapi import HTTPException

from api.routers import revenue_multiplier as rm_router
from cores.connections import permissions


@pytest.fixture(autouse=True)
def _isolated_permissions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(permissions, "_base_dir", lambda: tmp_path / "connections")


def _walk_to_live(provider: str) -> None:
    for mode in permissions.MODE_LADDER[1:]:
        permissions.set_mode(
            provider,
            mode,
            acknowledge_risk=mode is permissions.PermissionMode.LIVE_TRADING_AUTHORIZED,
        )


def test_live_execute_denied_without_permission() -> None:
    """_live_execute must fail closed when LIVE_ORDER is not granted."""
    from datetime import UTC, datetime

    from core.revenue_multiplier.crypto_trader import CryptoTradingOrchestrator
    from core.revenue_multiplier.models import TradeSignal

    orch = CryptoTradingOrchestrator.__new__(CryptoTradingOrchestrator)
    orch._config = type("Cfg", (), {"mode": None})()  # mode irrelevant: gate runs first
    signal = TradeSignal(
        pair="SOL/USDC",
        side="buy",
        confidence=0.9,
        entry_price=Decimal("100"),
        stop_loss=Decimal("90"),
        take_profit=Decimal("120"),
        quantity=Decimal("1"),
        strategy="test",
        timestamp=datetime.now(UTC),
    )
    result = orch._live_execute(signal)
    assert result["success"] is False
    assert "LIVE_ORDER" in result["error"]


def test_live_mode_gate_denies_live_without_permission() -> None:
    with pytest.raises(HTTPException) as exc:
        rm_router._live_mode_gate("live")
    assert exc.value.status_code == 403


def test_live_mode_gate_allows_dry_run_and_paper() -> None:
    rm_router._live_mode_gate("dry_run")
    rm_router._live_mode_gate("paper")
    rm_router._live_mode_gate(None)


def test_live_mode_gate_allows_live_after_ladder() -> None:
    _walk_to_live("revenue_crypto")
    rm_router._live_mode_gate("live")  # must not raise
    assert permissions.live_orders_allowed("revenue_crypto") is True


def test_revenue_crypto_is_registered_execution_provider() -> None:
    assert "revenue_crypto" in permissions.EXECUTION_PROVIDERS


# ── Adapter-level fail-closed gates (V5) ─────────────────────────────────────


def test_ccxt_live_order_blocked_without_permission() -> None:
    from core.investment.adapters.ccxt_adapter import CCXTAdapter

    adapter = CCXTAdapter(exchange_id="binance", config={})
    adapter._exchange_id = "binance"
    adapter._exchange = type("Ex", (), {"test": False})()
    adapter._connected = True
    assert adapter._order_blocked() is not None


@pytest.mark.asyncio
async def test_ccxt_market_order_returns_blocked() -> None:
    from core.investment.adapters.ccxt_adapter import CCXTAdapter

    adapter = CCXTAdapter(exchange_id="binance", config={})
    adapter._exchange_id = "binance"
    adapter._exchange = type("Ex", (), {"test": False})()
    adapter._connected = True
    result = await adapter.create_market_order("BTC/USDT", "buy", 1.0)
    assert "blocked" in result["error"]


def test_ccxt_testnet_exempt() -> None:
    from core.investment.adapters.ccxt_adapter import CCXTAdapter

    adapter = CCXTAdapter(exchange_id="binance", config={"testnet": True})
    adapter._exchange_id = "binance"
    adapter._exchange = type("Ex", (), {"test": False})()
    assert adapter._order_blocked() is None


def test_futures_order_permission_blocked() -> None:
    from core.investment.adapters.futures_adapter import FuturesAdapter

    assert FuturesAdapter._order_permission("binance") is not None
    assert FuturesAdapter._order_permission("unknown_venue") is not None


@pytest.mark.asyncio
async def test_futures_open_position_blocked() -> None:
    from core.investment.adapters.futures_adapter import FuturesAdapter

    adapter = FuturesAdapter(config={})
    result = await adapter.open_position("BTC/USDT:USDT", "buy", 100.0)
    assert result["status"] == "blocked"


@pytest.mark.asyncio
async def test_global_arbitrage_execute_blocked() -> None:
    from core.investment.adapters.global_arbitrage_adapter import GlobalArbitrageAdapter

    adapter = GlobalArbitrageAdapter(config={})
    result = await adapter.execute_trade(
        {"buy_on": "binance", "sell_on": "kraken", "symbol": "BTC/USDT", "buy_price": 1.0}
    )
    assert result["status"] == "blocked"


@pytest.mark.asyncio
async def test_forex_live_order_blocked_practice_exempt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import httpx

    from core.investment.adapters.forex_adapter import ForexAdapter

    live = ForexAdapter(config={"environment": "live"})
    result = await live.place_order("EUR_USD", 100, "buy")
    assert result["status"] == "blocked"

    # Practice must NOT hit the permission ladder.
    def _deny(*a, **k):  # pragma: no cover - must never be called
        raise AssertionError("practice order hit LIVE_ORDER gate")

    monkeypatch.setattr(permissions, "require", _deny)

    practice = ForexAdapter(config={"environment": "practice"})
    monkeypatch.setattr(practice, "_get_current_price", lambda pair: _coro(1.1))

    class _Resp:
        status_code = 201
        text = ""

        def json(self):
            return {"orderFillTransaction": {"id": "t1", "price": "1.1"}}

    class _Client:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, *a, **k):
            return _Resp()

    monkeypatch.setattr(httpx, "AsyncClient", lambda *a, **k: _Client())
    result = await practice.place_order("EUR_USD", 100, "buy")
    assert result["status"] == "filled"


async def _coro(value):
    return value


@pytest.mark.asyncio
async def test_polymarket_order_blocked_without_permission() -> None:
    from core.investment.adapters.polymarket_clob_adapter import PolymarketCLOBAdapter

    adapter = PolymarketCLOBAdapter(config={})
    adapter._connected = True
    result = await adapter.place_order("0xcondition", "buy", 0.5, 10.0)
    assert "blocked" in result["error"]
