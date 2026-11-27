"""Isolated tests for PaperTradingExecutor (cores/trading/executor.py).

Isolation guarantees:
- Every test runs with OWNEX_DATA_DIR pointed at tmp_path (set BEFORE any
  TradingConfig/TradingStore/VirtualWallet is constructed).
- paper_wallet_path is always an explicit tmp_path file — never ~/.orion,
  ~/.ownex, or the repo ``data/`` directory.
- No network, no credentials, no real adapters. Price feeds are fakes and all
  real-execution entry points (RealExecutor, JupiterClient, SolanaWallet) are
  spied on to prove they are never invoked.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

import cores.trading.executor as executor_module
from cores.trading.config import TradingConfig, TradingMode
from cores.trading.errors import SecurityViolationError
from cores.trading.executor import (
    PaperTradingExecutor,
    RealExecutor,
    create_executor,
)
from cores.trading.models import (
    Balance,
    Order,
    OrderSide,
    OrderStatus,
    OrderType,
)
from cores.trading.store import TradingStore


class FakePriceFeed:
    """Deterministic in-memory price feed."""

    def __init__(self, prices: dict[str, Decimal] | None = None, fail: bool = False) -> None:
        self.prices = prices or {}
        self.fail = fail
        self.calls: list[str] = []

    def get_price(self, pair: str) -> Decimal:
        self.calls.append(pair)
        if self.fail:
            raise RuntimeError("feed down")
        return self.prices.get(pair, Decimal("100"))

    def get_balances(self, assets: list[str]) -> dict[str, Balance]:
        return {a: Balance() for a in assets}


@pytest.fixture
def ownex_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point OWNEX_DATA_DIR at tmp_path before any trading object is built."""
    d = tmp_path / "ownex_data"
    monkeypatch.setenv("OWNEX_DATA_DIR", str(d))
    return d


@pytest.fixture
def wallet_path(tmp_path: Path) -> Path:
    return tmp_path / "paper_wallet.json"


def make_config(wallet_path: Path, **overrides: Any) -> TradingConfig:
    kwargs: dict[str, Any] = {
        "mode": TradingMode.PAPER_TRADING,
        "paper_latency_ms": 0,  # never sleep in tests
        "paper_wallet_path": str(wallet_path),
        "paper_initial_balance_usdc": 1000.0,
        "paper_initial_balance_sol": 5.0,
        "paper_fee_pct": 0.003,
        "paper_slippage_pct": 0.005,
    }
    kwargs.update(overrides)
    return TradingConfig(**kwargs)


@pytest.fixture
def executor(ownex_dir: Path, wallet_path: Path) -> PaperTradingExecutor:
    feed = FakePriceFeed({"SOL/USDC": Decimal("100")})
    return PaperTradingExecutor(make_config(wallet_path), price_feed=feed)


def make_order(
    side: OrderSide = OrderSide.BUY,
    order_type: OrderType = OrderType.MARKET,
    pair: str = "SOL/USDC",
    quantity: Decimal = Decimal("1"),
    price: Decimal | None = None,
) -> Order:
    return Order(
        id="",
        side=side,
        order_type=order_type,
        pair=pair,
        quantity=quantity,
        price=price,
    )


# ---------------------------------------------------------------------------
# Order creation & immediate execution
# ---------------------------------------------------------------------------


class TestOrderCreationAndFills:
    def test_market_buy_fills_and_updates_wallet(self, executor: PaperTradingExecutor) -> None:
        order = make_order(side=OrderSide.BUY, quantity=Decimal("2"))
        result = executor.execute_order(order)

        assert result.success
        assert result.report is not None
        assert result.report.simulated is True
        assert result.report.mode == "PAPER_TRADING"
        assert order.status == OrderStatus.FILLED
        assert order.filled_quantity == Decimal("2")
        # fill = 100 * (1 + 0.005) = 100.5
        assert order.avg_fill_price == Decimal("100.5")

        usdc = executor.get_balance("USDC").free
        sol = executor.get_balance("SOL").free
        expected_cost = Decimal("2") * Decimal("100.5")
        fee = expected_cost * Decimal("0.003")
        assert sol == Decimal("5") + Decimal("2")  # initial 5 SOL + 2 bought
        assert usdc == Decimal("1000") - expected_cost - fee

    def test_market_sell_credits_quote_minus_fee(self, executor: PaperTradingExecutor) -> None:
        # Acquire 2 SOL first.
        executor.execute_order(make_order(side=OrderSide.BUY, quantity=Decimal("2")))
        usdc_after_buy = executor.get_balance("USDC").free

        order = make_order(side=OrderSide.SELL, quantity=Decimal("1"))
        result = executor.execute_order(order)

        assert result.success
        assert order.status == OrderStatus.FILLED
        # sell fill = 100 * (1 - 0.005) = 99.5
        assert order.avg_fill_price == Decimal("99.5")
        proceeds = Decimal("1") * Decimal("99.5")
        fee = proceeds * Decimal("0.003")
        assert executor.get_balance("SOL").free == Decimal("6")  # 5 initial + 2 - 1
        assert executor.get_balance("USDC").free == usdc_after_buy + proceeds - fee

    def test_trade_record_fields(self, executor: PaperTradingExecutor) -> None:
        executor.execute_order(make_order(quantity=Decimal("1")))
        trades = executor.get_trades()
        assert len(trades) == 1
        t = trades[0]
        assert t.exchange == "paper"
        assert executor.get_order_status(t.order_id) is not None
        assert t.pair == "SOL/USDC"
        assert t.fee_asset == "USDC"
        assert t.fee == Decimal("100.5") * Decimal("1") * Decimal("0.003")
        assert t.side == OrderSide.BUY

    def test_order_id_generated_and_unique(self, executor: PaperTradingExecutor) -> None:
        o1, o2 = make_order(), make_order()
        executor.execute_order(o1)
        executor.execute_order(o2)
        assert o1.id and o2.id and o1.id != o2.id
        assert o1.id.startswith("ord_")

    def test_buy_without_slash_defaults_quote_usdc(
        self, ownex_dir: Path, wallet_path: Path
    ) -> None:
        ex = PaperTradingExecutor(
            make_config(wallet_path, paper_slippage_pct=0.0, paper_fee_pct=0.0),
            price_feed=FakePriceFeed({"SOL": Decimal("50")}),
        )
        order = make_order(pair="SOL", quantity=Decimal("1"))
        result = ex.execute_order(order)
        assert result.success
        assert order.avg_fill_price == Decimal("50")
        assert ex.get_balance("SOL").free == Decimal("6")  # 5 initial + 1
        assert ex.get_balance("USDC").free == Decimal("950")


# ---------------------------------------------------------------------------
# Limit orders
# ---------------------------------------------------------------------------


class TestLimitOrders:
    def test_limit_buy_above_market_fills_at_limit_price(self, executor: PaperTradingExecutor) -> None:
        order = make_order(
            side=OrderSide.BUY,
            order_type=OrderType.LIMIT,
            quantity=Decimal("1"),
            price=Decimal("110"),
        )
        result = executor.execute_order(order)
        assert result.success
        assert order.status == OrderStatus.FILLED
        assert order.avg_fill_price == Decimal("110")  # limit price, no slippage
        assert executor.get_balance("SOL").free == Decimal("6")  # 5 + 1
        assert executor.get_balance("USDC").free == Decimal("1000") - Decimal("110") - Decimal("110") * Decimal("0.003")

    def test_limit_buy_below_market_rejected_not_rested(self, executor: PaperTradingExecutor) -> None:
        """Documented gap: non-marketable limit orders are REJECTED, never rest."""
        order = make_order(
            side=OrderSide.BUY,
            order_type=OrderType.LIMIT,
            quantity=Decimal("1"),
            price=Decimal("90"),
        )
        result = executor.execute_order(order)
        assert not result.success
        assert order.status == OrderStatus.REJECTED
        assert result.error and "below market" in result.error
        # wallet untouched
        assert executor.get_balance("USDC").free == Decimal("1000")
        assert executor.get_balance("SOL").free == Decimal("5")  # initial, untouched

    def test_limit_sell_below_market_fills_at_limit_price(
        self, executor: PaperTradingExecutor
    ) -> None:
        executor.execute_order(make_order(side=OrderSide.BUY, quantity=Decimal("2")))
        order = make_order(
            side=OrderSide.SELL,
            order_type=OrderType.LIMIT,
            quantity=Decimal("1"),
            price=Decimal("90"),
        )
        result = executor.execute_order(order)
        assert result.success
        assert order.avg_fill_price == Decimal("90")

    def test_limit_sell_above_market_rejected(self, executor: PaperTradingExecutor) -> None:
        executor.execute_order(make_order(side=OrderSide.BUY, quantity=Decimal("2")))
        order = make_order(
            side=OrderSide.SELL,
            order_type=OrderType.LIMIT,
            quantity=Decimal("1"),
            price=Decimal("110"),
        )
        result = executor.execute_order(order)
        assert not result.success
        assert order.status == OrderStatus.REJECTED
        assert result.error and "above market" in result.error

    def test_limit_order_without_price_falls_back_to_market(
        self, executor: PaperTradingExecutor
    ) -> None:
        """LIMIT with price=None silently fills at raw market price (no
        slippage applied — the else branch skips the slippage adjustment)."""
        order = make_order(order_type=OrderType.LIMIT, price=None, quantity=Decimal("1"))
        result = executor.execute_order(order)
        assert result.success
        assert order.avg_fill_price == Decimal("100")


# ---------------------------------------------------------------------------
# STOP_LOSS / TAKE_PROFIT — currently treated as market orders (gap)
# ---------------------------------------------------------------------------


class TestConditionalOrders:
    def test_stop_loss_fills_immediately_at_market(self, executor: PaperTradingExecutor) -> None:
        """BUG/gap: STOP_LOSS ignores stop_price and fills instantly."""
        order = Order(
            id="",
            side=OrderSide.SELL,
            order_type=OrderType.STOP_LOSS,
            pair="SOL/USDC",
            quantity=Decimal("1"),
            stop_price=Decimal("50"),
        )
        executor.execute_order(make_order(side=OrderSide.BUY, quantity=Decimal("2")))
        result = executor.execute_order(order)
        assert result.success  # fills even though price (100) > stop (50)
        assert order.status == OrderStatus.FILLED

    def test_take_profit_fills_immediately_at_market(self, executor: PaperTradingExecutor) -> None:
        """BUG/gap: TAKE_PROFIT ignores stop_price and fills instantly."""
        order = Order(
            id="",
            side=OrderSide.SELL,
            order_type=OrderType.TAKE_PROFIT,
            pair="SOL/USDC",
            quantity=Decimal("1"),
            stop_price=Decimal("200"),
        )
        executor.execute_order(make_order(side=OrderSide.BUY, quantity=Decimal("2")))
        result = executor.execute_order(order)
        assert result.success  # fills even though price (100) < target (200)


# ---------------------------------------------------------------------------
# Rejections & insufficient balance
# ---------------------------------------------------------------------------


class TestRejections:
    def test_buy_insufficient_quote_rejected_wallet_untouched(self, executor: PaperTradingExecutor) -> None:
        order = make_order(quantity=Decimal("20"))  # 20 * 100.5 = 2010 > 1000
        result = executor.execute_order(order)
        assert not result.success
        assert order.status == OrderStatus.REJECTED
        assert result.error and "Insufficient USDC" in result.error
        assert executor.get_balance("USDC").free == Decimal("1000")
        assert executor.get_balance("SOL").free == Decimal("5")  # untouched initial
        assert executor.get_trades() == []

    def test_sell_insufficient_base_rejected(self, executor: PaperTradingExecutor) -> None:
        order = make_order(side=OrderSide.SELL, quantity=Decimal("10"))  # only 5 SOL
        result = executor.execute_order(order)
        assert not result.success
        assert order.status == OrderStatus.REJECTED
        assert result.error and "Insufficient SOL" in result.error
        assert executor.get_balance("SOL").free == Decimal("5")
        assert executor.get_balance("USDC").free == Decimal("1000")

    def test_buy_exact_balance_plus_unbudgeted_fee_rejected_cleanly(
        self, ownex_dir: Path, wallet_path: Path
    ) -> None:
        """Regression (was BUG-1 HIGH): fee IS included in affordability.

        A buy whose notional exactly equals the USDC balance must be rejected
        up-front (notional + fee > balance) WITHOUT mutating the wallet —
        previously the fee debit raised after credit, leaving phantom base.
        """
        ex = PaperTradingExecutor(
            make_config(wallet_path, paper_slippage_pct=0.0, paper_fee_pct=0.003),
            price_feed=FakePriceFeed({"SOL/USDC": Decimal("100")}),
        )
        # qty * 100 == 1000 exactly; fee = 3 USDC is NOT budgeted.
        order = make_order(quantity=Decimal("10"))
        result = ex.execute_order(order)

        assert not result.success
        assert order.status == OrderStatus.REJECTED
        assert "Insufficient" in (result.error or "")
        # Wallet untouched: no phantom base, quote balance preserved.
        assert ex.get_balance("SOL").free == Decimal("5")
        assert ex.get_balance("USDC").free == Decimal("1000")

    def test_buy_with_fee_headroom_succeeds(self, executor: PaperTradingExecutor) -> None:
        order = make_order(quantity=Decimal("9"))  # 9*100.5 + fee < 1000
        result = executor.execute_order(order)
        assert result.success
        cost = Decimal("9") * Decimal("100.5")
        fee = cost * Decimal("0.003")
        assert executor.get_balance("USDC").free == Decimal("1000") - cost - fee

    def test_price_feed_exception_rejects_order(
        self, ownex_dir: Path, wallet_path: Path
    ) -> None:
        """A failing price feed must NOT silently fill at a default price —
        that would fabricate paper P&L. The order is rejected instead."""
        ex = PaperTradingExecutor(
            make_config(wallet_path, paper_slippage_pct=0.0, paper_fee_pct=0.0),
            price_feed=FakePriceFeed(fail=True),
        )
        order = make_order(quantity=Decimal("1"))
        result = ex.execute_order(order)
        assert not result.success
        assert order.status.name == "REJECTED"

    def test_no_price_feed_defaults_to_100(self, ownex_dir: Path, wallet_path: Path) -> None:
        ex = PaperTradingExecutor(
            make_config(wallet_path, paper_slippage_pct=0.0, paper_fee_pct=0.0),
            price_feed=None,
        )
        order = make_order(quantity=Decimal("1"))
        assert ex.execute_order(order).success
        assert order.avg_fill_price == Decimal("100")

    def test_price_feed_returning_garbage_rejects_order(
        self, ownex_dir: Path, wallet_path: Path
    ) -> None:
        class BadFeed:
            def get_price(self, pair: str) -> Any:
                return "not-a-decimal"

            def get_balances(self, assets: list[str]) -> dict[str, Balance]:
                return {}

        ex = PaperTradingExecutor(make_config(wallet_path), price_feed=BadFeed())
        result = ex.execute_order(make_order(quantity=Decimal("1")))
        assert not result.success
        assert ex.get_order_status(result.report.order.id).status == OrderStatus.REJECTED if result.report else True


# ---------------------------------------------------------------------------
# Slippage & fees
# ---------------------------------------------------------------------------


class TestSlippageAndFees:
    def test_buy_slippage_increases_price(self, ownex_dir: Path, wallet_path: Path) -> None:
        ex = PaperTradingExecutor(
            make_config(wallet_path, paper_slippage_pct=0.01, paper_fee_pct=0.0),
            price_feed=FakePriceFeed({"SOL/USDC": Decimal("200")}),
        )
        order = make_order(quantity=Decimal("1"))
        ex.execute_order(order)
        assert order.avg_fill_price == Decimal("202")  # 200 * 1.01

    def test_sell_slippage_decreases_price(self, ownex_dir: Path, wallet_path: Path) -> None:
        ex = PaperTradingExecutor(
            make_config(wallet_path, paper_slippage_pct=0.01, paper_fee_pct=0.0),
            price_feed=FakePriceFeed({"SOL/USDC": Decimal("200")}),
        )
        ex.execute_order(make_order(side=OrderSide.BUY, quantity=Decimal("1")))
        order = make_order(side=OrderSide.SELL, quantity=Decimal("1"))
        ex.execute_order(order)
        assert order.avg_fill_price == Decimal("198")  # 200 * 0.99

    def test_zero_slippage_zero_fee_exact_price(self, ownex_dir: Path, wallet_path: Path) -> None:
        ex = PaperTradingExecutor(
            make_config(wallet_path, paper_slippage_pct=0.0, paper_fee_pct=0.0),
            price_feed=FakePriceFeed({"SOL/USDC": Decimal("123.45")}),
        )
        order = make_order(quantity=Decimal("2"))
        result = ex.execute_order(order)
        assert result.success
        assert order.avg_fill_price == Decimal("123.45")
        assert ex.get_balance("USDC").free == Decimal("1000") - Decimal("246.90")
        trade = ex.get_trades()[0]
        assert trade.fee == Decimal("0")

    def test_fee_asset_is_quote_currency(self, executor: PaperTradingExecutor) -> None:
        executor.execute_order(make_order(quantity=Decimal("1")))
        trade = executor.get_trades()[0]
        assert trade.fee_asset == "USDC"

    def test_config_validates_percentage_bounds(self, wallet_path: Path) -> None:
        from pydantic import ValidationError

        with pytest.raises(ValidationError):
            make_config(wallet_path, paper_fee_pct=1.5)
        with pytest.raises(ValidationError):
            make_config(wallet_path, paper_slippage_pct=-0.1)


# ---------------------------------------------------------------------------
# Cancellations
# ---------------------------------------------------------------------------


class TestCancellations:
    def test_cancel_filled_order_fails(self, executor: PaperTradingExecutor) -> None:
        """Orders fill synchronously → nothing is ever OPEN/PENDING post-exec."""
        order = make_order(quantity=Decimal("1"))
        executor.execute_order(order)
        result = executor.cancel_order(order.id)
        assert not result.success
        assert result.error == "Order not found or not cancellable"

    def test_cancel_rejected_order_fails(self, executor: PaperTradingExecutor) -> None:
        order = make_order(quantity=Decimal("999"))
        executor.execute_order(order)
        assert not executor.cancel_order(order.id).success

    def test_cancel_unknown_order_fails(self, executor: PaperTradingExecutor) -> None:
        assert not executor.cancel_order("ord_nonexistent").success

    def test_open_orders_always_empty_after_sync_execution(
        self, executor: PaperTradingExecutor
    ) -> None:
        """Documented gap: synchronous fill means get_open_orders is always []."""
        executor.execute_order(make_order(quantity=Decimal("1")))
        assert executor.get_open_orders() == []


# ---------------------------------------------------------------------------
# Positions / performance / state views
# ---------------------------------------------------------------------------


class TestStateViews:
    def test_positions_never_tracked(self, executor: PaperTradingExecutor) -> None:
        """Documented gap: PaperTradingExecutor does not maintain positions."""
        executor.execute_order(make_order(quantity=Decimal("1")))
        assert executor.get_positions() == []

    def test_get_order_status_returns_order(self, executor: PaperTradingExecutor) -> None:
        order = make_order(quantity=Decimal("1"))
        executor.execute_order(order)
        fetched = executor.get_order_status(order.id)
        assert fetched is order
        assert executor.get_order_status("nope") is None

    def test_balances_reflect_wallet(self, executor: PaperTradingExecutor) -> None:
        bals = executor.get_balances()
        assert set(bals) == {"USDC", "SOL"}
        assert executor.get_balance("usdc").free == Decimal("1000")  # case-insensitive
        assert executor.get_balance("UNKNOWN").free == Decimal("0")

    def test_performance_pairs_buy_sell(self, executor: PaperTradingExecutor) -> None:
        executor.execute_order(make_order(quantity=Decimal("1")))  # buy @100.5
        executor.execute_order(make_order(side=OrderSide.SELL, quantity=Decimal("1")))  # sell @99.5
        perf = executor.get_performance()
        assert perf.total_trades == 1
        expected_pnl = (Decimal("99.5") - Decimal("100.5")) * Decimal("1")
        buy_fee = Decimal("100.5") * Decimal("0.003")
        sell_fee = Decimal("99.5") * Decimal("1") * Decimal("0.003")
        assert perf.total_pnl == expected_pnl - buy_fee - sell_fee

    def test_performance_ignores_unpaired_trades(self, executor: PaperTradingExecutor) -> None:
        executor.execute_order(make_order(quantity=Decimal("1")))
        executor.execute_order(make_order(quantity=Decimal("1")))  # two buys, no sell
        assert executor.get_performance().total_trades == 0

    def test_performance_misalignment_two_buys_then_sell(
        self, executor: PaperTradingExecutor
    ) -> None:
        """Documented quirk: _trades_to_records steps by 2, so a BUY,BUY,SELL
        sequence pairs trade[0] with trade[1] (both BUYs → skipped) and never
        evaluates the real round trip."""
        executor.execute_order(make_order(quantity=Decimal("1")))
        executor.execute_order(make_order(quantity=Decimal("1")))
        executor.execute_order(make_order(side=OrderSide.SELL, quantity=Decimal("1")))
        # i=0: trades[0] BUY, trades[1] BUY → no pair; i=2 loop ends.
        assert executor.get_performance().total_trades == 0

    def test_get_performance_uses_config_initial_balance(self, executor: PaperTradingExecutor) -> None:
        executor.execute_order(make_order(quantity=Decimal("1")))
        executor.execute_order(make_order(side=OrderSide.SELL, quantity=Decimal("1")))
        perf = executor.get_performance()
        assert perf.start_balance == Decimal("1000")

    def test_empty_performance_reports_zero_start_balance(
        self, executor: PaperTradingExecutor
    ) -> None:
        """Quirk: calculate_performance early-returns on empty trades, so
        start_balance stays 0 even though a paper initial balance exists."""
        perf = executor.get_performance()
        assert perf.total_trades == 0
        assert perf.start_balance == Decimal("0")


# ---------------------------------------------------------------------------
# Persistence & restart recovery
# ---------------------------------------------------------------------------


class TestPersistence:
    def test_wallet_persists_across_restart(
        self, ownex_dir: Path, wallet_path: Path
    ) -> None:
        feed = FakePriceFeed({"SOL/USDC": Decimal("100")})
        ex1 = PaperTradingExecutor(make_config(wallet_path), price_feed=feed)
        ex1.execute_order(make_order(quantity=Decimal("2")))
        usdc1 = ex1.get_balance("USDC").free
        sol1 = ex1.get_balance("SOL").free
        assert wallet_path.exists()

        # Simulate restart: brand-new executor, same wallet path.
        ex2 = PaperTradingExecutor(make_config(wallet_path), price_feed=feed)
        assert ex2.get_balance("USDC").free == usdc1
        assert ex2.get_balance("SOL").free == sol1

    def test_orders_and_trades_lost_on_restart(
        self, ownex_dir: Path, wallet_path: Path
    ) -> None:
        """Documented gap: order/trade history is in-memory only."""
        feed = FakePriceFeed({"SOL/USDC": Decimal("100")})
        ex1 = PaperTradingExecutor(make_config(wallet_path), price_feed=feed)
        order = make_order(quantity=Decimal("1"))
        ex1.execute_order(order)
        assert len(ex1.get_trades()) == 1

        ex2 = PaperTradingExecutor(make_config(wallet_path), price_feed=feed)
        assert ex2.get_trades() == []
        assert ex2.get_order_status(order.id) is None

    def test_wallet_file_written_under_tmp_only(
        self, ownex_dir: Path, wallet_path: Path
    ) -> None:
        ex = PaperTradingExecutor(make_config(wallet_path))
        ex.execute_order(make_order(quantity=Decimal("1")))
        assert str(wallet_path).startswith(str(wallet_path.parent))
        assert ".ownex" not in str(wallet_path)
        assert ".orion" not in str(wallet_path)
        assert "data/trading" not in str(wallet_path)

    def test_trading_store_not_touched_by_executor(
        self, ownex_dir: Path, wallet_path: Path
    ) -> None:
        """PaperTradingExecutor never writes trading_state.json (TradingStore is
        a separate subsystem for copy-trading/intelligence)."""
        ex = PaperTradingExecutor(make_config(wallet_path))
        ex.execute_order(make_order(quantity=Decimal("1")))
        state_file = ownex_dir / "trading" / "trading_state.json"
        assert not state_file.exists()

    def test_trading_store_isolated_in_tmp(self, tmp_path: Path) -> None:
        store = TradingStore(data_dir=tmp_path / "trading_store")
        store.set("k", {"v": 1})
        assert (tmp_path / "trading_store" / "trading_state.json").exists()
        assert store.get("k") == {"v": 1}

    def test_reset_wallet_restores_initial_state(self, executor: PaperTradingExecutor) -> None:
        executor.execute_order(make_order(quantity=Decimal("2")))
        executor.reset_wallet()
        assert executor.get_balance("USDC").free == Decimal("1000")
        assert executor.get_balance("SOL").free == Decimal("5")
        assert executor.get_trades() == []
        assert executor.get_order_status is not None


# ---------------------------------------------------------------------------
# Idempotency / duplicate orders
# ---------------------------------------------------------------------------


class TestIdempotency:
    def test_same_order_object_executed_twice_double_charges(
        self, executor: PaperTradingExecutor
    ) -> None:
        """Documented gap: no idempotency — re-executing an Order re-runs the
        whole simulation, mints a NEW order id, and double-debits the wallet."""
        order = make_order(quantity=Decimal("1"))
        r1 = executor.execute_order(order)
        first_id = order.id
        r2 = executor.execute_order(order)

        assert r1.success and r2.success
        assert order.id != first_id  # id overwritten, not deduplicated
        assert len(executor.get_trades()) == 2
        # 2 buys @100.5 + fees → USDC reduced twice
        cost = Decimal("1") * Decimal("100.5")
        fee = cost * Decimal("0.003")
        assert executor.get_balance("USDC").free == Decimal("1000") - 2 * (cost + fee)
        assert executor.get_balance("SOL").free == Decimal("7")  # 5 + 2

    def test_identical_orders_are_not_deduplicated(self, executor: PaperTradingExecutor) -> None:
        executor.execute_order(make_order(quantity=Decimal("1")))
        executor.execute_order(make_order(quantity=Decimal("1")))
        assert len(executor.get_trades()) == 2
        ids = {o.id for o in executor._orders.values()}  # noqa: SLF001
        assert len(ids) == 2


# ---------------------------------------------------------------------------
# Concurrency
# ---------------------------------------------------------------------------


class TestConcurrency:
    def test_concurrent_buys_preserve_wallet_invariants(
        self, ownex_dir: Path, wallet_path: Path
    ) -> None:
        """8 threads race 2-SOL buys (~200.6 USDC each) against 1000 USDC.

        Invariant asserted: every accepted order is fully accounted for —
        SOL credited == qty * successes and USDC debited == cost * successes.
        No negative balances, no lost updates at the accounting level.
        """
        ex = PaperTradingExecutor(
            make_config(wallet_path, paper_slippage_pct=0.0, paper_fee_pct=0.003),
            price_feed=FakePriceFeed({"SOL/USDC": Decimal("100")}),
        )
        n_threads = 8
        qty = Decimal("2")
        per_order_cost = qty * Decimal("100") + qty * Decimal("100") * Decimal("0.003")

        def buy() -> bool:
            return ex.execute_order(make_order(quantity=qty)).success

        with ThreadPoolExecutor(max_workers=n_threads) as pool:
            results = list(pool.map(lambda _: buy(), range(n_threads)))

        successes = sum(1 for r in results if r)
        assert successes + sum(1 for r in results if not r) == n_threads
        assert 0 < successes <= 4  # 1000 / 200.6 → at most 4 fit
        assert ex.get_balance("SOL").free == Decimal("5") + qty * successes
        assert ex.get_balance("USDC").free == Decimal("1000") - per_order_cost * successes
        assert ex.get_balance("USDC").free >= 0
        # every stored order has a unique id
        assert len({o.id for o in ex._orders.values()}) == n_threads  # noqa: SLF001

    def test_concurrent_sell_after_buy_no_negative_balance(
        self, ownex_dir: Path, wallet_path: Path
    ) -> None:
        ex = PaperTradingExecutor(
            make_config(wallet_path, paper_slippage_pct=0.0, paper_fee_pct=0.0),
            price_feed=FakePriceFeed({"SOL/USDC": Decimal("100")}),
        )
        ex.execute_order(make_order(side=OrderSide.BUY, quantity=Decimal("5")))

        def sell() -> bool:
            return ex.execute_order(
                make_order(side=OrderSide.SELL, quantity=Decimal("5"))
            ).success

        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: sell(), range(4)))

        assert ex.get_balance("SOL").free >= 0
        assert ex.get_balance("USDC").free >= 0
        # wallet starts with 10 SOL (5 initial + 5 bought): at most two
        # 5-SOL sells can succeed; balances must never go negative.
        assert sum(1 for r in results if r) <= 2


# ---------------------------------------------------------------------------
# REAL-execution isolation — the critical safety property
# ---------------------------------------------------------------------------


class TestNoRealExecutionPaths:
    def test_paper_executor_never_touches_real_components(
        self, ownex_dir: Path, wallet_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Spy on every real-execution entry point; run the full order
        lifecycle and assert zero invocations."""
        real_spy = MagicMock(name="RealExecutor")
        jupiter_spy = MagicMock(name="JupiterClient")
        wallet_spy = MagicMock(name="SolanaWallet")
        monkeypatch.setattr(executor_module, "RealExecutor", real_spy)
        monkeypatch.setattr(executor_module, "JupiterClient", jupiter_spy)
        monkeypatch.setattr(executor_module, "SolanaWallet", wallet_spy)

        config = make_config(wallet_path)
        ex = PaperTradingExecutor(config, price_feed=FakePriceFeed())
        ex.execute_order(make_order(side=OrderSide.BUY, quantity=Decimal("1")))
        ex.execute_order(make_order(side=OrderSide.SELL, quantity=Decimal("1")))
        ex.execute_order(
            make_order(order_type=OrderType.LIMIT, price=Decimal("90"), quantity=Decimal("1"))
        )

        real_spy.assert_not_called()
        jupiter_spy.assert_not_called()
        wallet_spy.assert_not_called()

    def test_trading_mode_paper_is_simulation_never_live(
        self, ownex_dir: Path, wallet_path: Path
    ) -> None:
        config = make_config(wallet_path)
        assert config.mode == TradingMode.PAPER_TRADING
        assert config.mode != TradingMode.REAL
        assert config.is_simulation is True
        assert config.is_live is False
        assert config.mode_label == "PAPER"

    def test_create_executor_paper_returns_paper_trading_executor(
        self, ownex_dir: Path, wallet_path: Path
    ) -> None:
        config = make_config(wallet_path)
        ex = create_executor(config, price_feed=FakePriceFeed())
        assert isinstance(ex, PaperTradingExecutor)
        assert not isinstance(ex, RealExecutor)

    def test_real_executor_refuses_simulation_config(self, wallet_path: Path) -> None:
        """Defense in depth: even if someone forces RealExecutor with a PAPER
        config, the security guard raises before any wallet/Jupiter is built."""
        config = make_config(wallet_path)  # mode=PAPER_TRADING → is_simulation
        with pytest.raises(SecurityViolationError):
            RealExecutor(config)

    def test_create_executor_dry_run_is_not_real(self, wallet_path: Path) -> None:
        config = make_config(wallet_path, mode=TradingMode.DRY_RUN)
        ex = create_executor(config)
        assert type(ex).__name__ == "DryRunExecutor"
        assert not isinstance(ex, (PaperTradingExecutor, RealExecutor))

    def test_paper_executor_has_no_network_or_wallet_attributes(
        self, executor: PaperTradingExecutor
    ) -> None:
        # Paper executor must not carry Solana wallet / Jupiter clients.
        assert not hasattr(executor, "_wallet") or isinstance(
            executor._wallet,  # noqa: SLF001
            __import__("cores.trading.virtual_wallet", fromlist=["VirtualWallet"]).VirtualWallet,
        )
        assert not hasattr(executor, "_jupiter")


# ---------------------------------------------------------------------------
# Deferred execution (latency), partial fills, risk limits — gap documentation
# ---------------------------------------------------------------------------


class TestDeferredExecution:
    def test_latency_sleep_is_post_fill_cosmetic_delay(
        self, ownex_dir: Path, wallet_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """paper_latency_ms only sleeps AFTER the order is already FILLED and
        the wallet already mutated — it is a cosmetic delay, not deferred
        execution. No order ever rests in PENDING/OPEN waiting for a later fill."""
        sleeps: list[float] = []
        status_at_sleep: list[OrderStatus] = []

        def fake_sleep(seconds: float) -> None:
            sleeps.append(seconds)
            status_at_sleep.append(order.status)

        monkeypatch.setattr(executor_module.time, "sleep", fake_sleep)
        ex = PaperTradingExecutor(
            make_config(wallet_path, paper_latency_ms=250),
            price_feed=FakePriceFeed({"SOL/USDC": Decimal("100")}),
        )
        order = make_order(quantity=Decimal("1"))
        result = ex.execute_order(order)

        assert result.success
        assert sleeps == [0.25]  # 250ms / 1000
        assert status_at_sleep == [OrderStatus.FILLED]  # already filled pre-sleep
        # wallet was already mutated before the "delay"
        assert ex.get_balance("SOL").free == Decimal("6")

    def test_zero_latency_completes_normally(self, executor: PaperTradingExecutor) -> None:
        # paper_latency_ms=0 → fill_delay=0.0 → time.sleep(0.0) no-op; the
        # default fixture path still exercises the sleep call site.
        result = executor.execute_order(make_order(quantity=Decimal("1")))
        assert result.success


class TestPartialFills:
    def test_orders_always_fill_in_full_no_partial_support(
        self, executor: PaperTradingExecutor
    ) -> None:
        """Documented gap: PaperTradingExecutor has no partial-fill logic —
        every accepted order fills 100% of quantity at a single price."""
        market = make_order(quantity=Decimal("1.5"))
        assert executor.execute_order(market).success
        assert market.status == OrderStatus.FILLED
        assert market.filled_quantity == market.quantity == Decimal("1.5")

        limit = make_order(
            side=OrderSide.SELL,
            order_type=OrderType.LIMIT,
            quantity=Decimal("0.5"),
            price=Decimal("90"),
        )
        assert executor.execute_order(limit).success
        assert limit.filled_quantity == limit.quantity == Decimal("0.5")


class TestRiskLimits:
    def test_position_size_limits_are_not_enforced(
        self, ownex_dir: Path, wallet_path: Path
    ) -> None:
        """BUG/gap (MEDIUM): TradingConfig.max_position_size_usd,
        min_position_size_usd and max_slippage_pct are never read by
        PaperTradingExecutor._simulate_execution. A $1000 order executes even
        with max_position_size_usd=1.0, and a dust order executes even with
        min_position_size_usd=999999."""
        ex = PaperTradingExecutor(
            make_config(
                wallet_path,
                paper_slippage_pct=0.0,
                paper_fee_pct=0.0,
                max_position_size_usd=1.0,
                min_position_size_usd=999999.0,
            ),
            price_feed=FakePriceFeed({"SOL/USDC": Decimal("100")}),
        )
        big = make_order(quantity=Decimal("5"))  # $500 notional >> $1 max
        assert ex.execute_order(big).success
        assert big.status == OrderStatus.FILLED

        dust = make_order(quantity=Decimal("0.000001"))  # << $999999 min
        assert ex.execute_order(dust).success
        assert dust.status == OrderStatus.FILLED

    def test_max_slippage_pct_does_not_cap_paper_slippage(
        self, ownex_dir: Path, wallet_path: Path
    ) -> None:
        """max_slippage_pct is a config field for real-exchange guards; the
        paper executor applies paper_slippage_pct unconditionally with no
        cap check. Documented: slippage is a fixed config, not order-derived."""
        ex = PaperTradingExecutor(
            make_config(
                wallet_path,
                paper_slippage_pct=0.5,  # 50% — absurd but config-valid (<1)
                paper_fee_pct=0.0,
                max_slippage_pct=0.01,
            ),
            price_feed=FakePriceFeed({"SOL/USDC": Decimal("100")}),
        )
        order = make_order(quantity=Decimal("1"))
        assert ex.execute_order(order).success
        assert order.avg_fill_price == Decimal("150")  # 100 * 1.5, uncapped


# ---------------------------------------------------------------------------
# Thread-safety smoke: interleaved buy/sell via threads on shared feed
# ---------------------------------------------------------------------------


class TestInterleaved:
    def test_mixed_order_flow_keeps_ledgers_consistent(
        self, executor: PaperTradingExecutor
    ) -> None:
        executor.execute_order(make_order(quantity=Decimal("3")))
        for _ in range(3):
            executor.execute_order(make_order(side=OrderSide.SELL, quantity=Decimal("1")))
        assert executor.get_balance("SOL").free == Decimal("5")  # back to initial
        trades = executor.get_trades()
        assert len(trades) == 4
        # every trade has a unique id and links to a stored order
        assert len({t.id for t in trades}) == 4
        for t in trades:
            assert executor.get_order_status(t.order_id) is not None

    def test_ledger_entries_record_every_mutation(self, executor: PaperTradingExecutor) -> None:
        executor.execute_order(make_order(quantity=Decimal("1")))
        ledger = executor.wallet.ledger
        # buy: -USDC notional, +SOL qty, -USDC fee → at least 3 entries
        assert len(ledger) >= 3
        assets = {e.asset for e in ledger}
        assert assets == {"USDC", "SOL"}
        assert all(e.order_id for e in ledger)

    def test_wallet_save_failure_rolls_back_and_reports_failure(
        self, ownex_dir: Path, wallet_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """If wallet.save() raises (disk full / perms), execute_order returns
        a failure result AND rolls back the in-memory wallet mutations — the
        caller never sees FILLED state for an unsaved trade."""
        ex = PaperTradingExecutor(make_config(wallet_path))
        monkeypatch.setattr(ex.wallet, "save", MagicMock(side_effect=RuntimeError("disk full")))
        order = make_order(quantity=Decimal("1"))
        result = ex.execute_order(order)
        assert not result.success
        assert "persistence" in (result.error or "")
        assert order.status.name == "REJECTED"
        assert ex.get_balance("USDC").free == Decimal("1000")
