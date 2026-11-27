"""OWNEX V5.2 — Investment Engine paper vertical slice (FLOW B).

One reproducible end-to-end slice, entirely in paper/simulated mode:

    market data fixture → freshness check → portfolio state → strategy
    signal → backtest → paper order → fill → persistence → reload after
    simulated restart → metrics (PnL, drawdown) → risk check →
    recommendation/decision record.

Isolation guarantees (mirrors tests/test_paper_trading_executor.py):
- Every test runs with OWNEX_DATA_DIR pointed at tmp_path BEFORE any
  investment/trading object is constructed.
- ``paper_wallet_path`` is always an explicit tmp_path file — never
  ~/.orion, ~/.ownex, or the repo ``data/`` directory.
- Market data is a synthetic, timestamped, provenance-labeled fixture —
  NEVER the contaminated real ``trades.jsonl`` history (V5.1 forensics).
- No network, no credentials, no real adapters. ``RealExecutor``,
  ``JupiterClient`` and ``SolanaWallet`` are spied on to prove the paper
  path never reaches them, and ``LIVE_ORDER`` capability is asserted
  absent for every execution provider.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

import cores.trading.executor as executor_module
from core.investment import _paths as investment_paths
from core.investment.allocation import reset_allocation_controller
from core.investment.manager import (
    get_investment_manager,
    reset_investment_manager,
)
from core.investment.metrics import (
    get_investment_metrics,
    reset_investment_metrics,
)
from core.investment.risk_guardian import RiskGuardian
from cores.connections import permissions
from cores.trading.config import TradingConfig, TradingMode
from cores.trading.executor import PaperTradingExecutor, create_executor
from cores.trading.models import (
    Balance,
    Order,
    OrderSide,
    OrderStatus,
    OrderType,
)
from cores.trading.store import TradingStore

# ---------------------------------------------------------------------------
# Fixture constants — every synthetic datum carries these labels
# ---------------------------------------------------------------------------

FIXTURE_SOURCE = "test_fixture_v5_2_slice"
FIXTURE_PROVENANCE = "TEST_FIXTURE"
CAPITAL_CLASS_SIMULATED = "SIMULATED"
CAPITAL_CLASS_PAPER = "PAPER"
STRATEGY_ID = "global_arbitrage"  # MODERATE risk → deployable without API keys
PAIR = "SOL/USDC"


# ---------------------------------------------------------------------------
# Market data fixture — timestamped candles with explicit provenance
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MarketCandle:
    """One synthetic OHLCV candle. ``source``/``provenance`` are mandatory
    labels so no consumer can mistake fixture data for exchange data."""

    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    pair: str = PAIR
    source: str = FIXTURE_SOURCE
    provenance: str = FIXTURE_PROVENANCE


class StaleMarketDataError(RuntimeError):
    """Raised by the fixture feed when the newest candle is too old."""


class FixturePriceFeed:
    """Deterministic PriceFeed over synthetic candles.

    Implements the ``PriceFeed`` protocol used by ``PaperTradingExecutor``
    (``get_price`` / ``get_balances``). Freshness is enforced inside
    ``get_price``: a stale book raises ``StaleMarketDataError``, which the
    executor propagates → the order is REJECTED (V5.1 BUG-7 fix: feed
    failures never silently fall back to a fixed price).
    """

    def __init__(
        self,
        candles: list[MarketCandle],
        max_age: timedelta = timedelta(minutes=15),
        now: datetime | None = None,
    ) -> None:
        self.candles = sorted(candles, key=lambda c: c.timestamp)
        self.max_age = max_age
        self._now = now or datetime.now(UTC)
        self._price = Decimal(str(self.candles[-1].close))
        self.price_calls: list[str] = []

    @property
    def latest(self) -> MarketCandle:
        return self.candles[-1]

    def age(self, now: datetime | None = None) -> timedelta:
        ref = now or self._now
        return ref - self.latest.timestamp

    def check_fresh(self, now: datetime | None = None) -> None:
        age = self.age(now)
        if age > self.max_age:
            raise StaleMarketDataError(f"Stale market data for {PAIR}: latest candle is {age} old (max {self.max_age})")

    def set_price(self, price: Decimal | float | str) -> None:
        self._price = Decimal(str(price))

    # PriceFeed protocol -------------------------------------------------
    def get_price(self, pair: str) -> Decimal:
        self.check_fresh()  # stale data → raise → order rejected
        self.price_calls.append(pair)
        return self._price

    def get_balances(self, assets: list[str]) -> dict[str, Balance]:
        return {a: Balance() for a in assets}


def make_candles(now: datetime, closes: list[float] | None = None) -> list[MarketCandle]:
    """Build a deterministic, provenance-labeled synthetic candle series."""
    closes = closes if closes is not None else [100.0, 101.0, 102.0, 105.0, 108.0, 110.0]
    n = len(closes)
    return [
        MarketCandle(
            timestamp=now - timedelta(minutes=5 * (n - 1 - i)),
            open=c - 0.5,
            high=c + 1.0,
            low=c - 1.0,
            close=c,
            pair=PAIR,
        )
        for i, c in enumerate(closes)
    ]


def run_backtest(candles: list[MarketCandle], quantity: Decimal) -> dict[str, Any]:
    """Minimal momentum backtest over the fixture — SIMULATED, not alpha.

    Signal: BUY if the series closes net-up over the window, else HOLD.
    Entry at first close, exit at last close. No lookahead beyond closes.
    """
    closes = [Decimal(str(c.close)) for c in candles]
    net_move = closes[-1] - closes[0]
    signal = "BUY" if net_move > 0 else "HOLD"
    gross_pnl = float(net_move * quantity) if signal == "BUY" else 0.0
    return {
        "mode": "SIMULATED_BACKTEST",
        "capital_class": CAPITAL_CLASS_SIMULATED,
        "provenance": FIXTURE_PROVENANCE,
        "data_source": FIXTURE_SOURCE,
        "pair": PAIR,
        "signal": signal,
        "quantity": str(quantity),
        "entry_price": float(closes[0]),
        "exit_price": float(closes[-1]),
        "gross_pnl_usd": gross_pnl,
        "candles": len(candles),
    }


# ---------------------------------------------------------------------------
# Helpers mirroring tests/test_paper_trading_executor.py conventions
# ---------------------------------------------------------------------------


def reset_investment_singletons() -> None:
    reset_investment_metrics()
    reset_allocation_controller()
    reset_investment_manager()


@pytest.fixture
def ownex_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point OWNEX_DATA_DIR at tmp_path before any store is built."""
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


def make_order(
    side: OrderSide = OrderSide.BUY,
    order_type: OrderType = OrderType.MARKET,
    pair: str = PAIR,
    quantity: Decimal = Decimal("1"),
    price: Decimal | None = None,
) -> Order:
    return Order(id="", side=side, order_type=order_type, pair=pair, quantity=quantity, price=price)


# ---------------------------------------------------------------------------
# Stage 1 — market data fixture integrity
# ---------------------------------------------------------------------------


class TestMarketDataFixture:
    def test_fixture_candles_are_timestamped_and_provenance_labeled(self) -> None:
        now = datetime.now(UTC)
        candles = make_candles(now)
        assert len(candles) == 6
        assert all(isinstance(c.timestamp, datetime) for c in candles)
        # strictly increasing timestamps, all inside the freshness window
        ts = [c.timestamp for c in candles]
        assert ts == sorted(ts) and len(set(ts)) == len(ts)
        assert all(c.provenance == FIXTURE_PROVENANCE for c in candles)
        assert all(c.source == FIXTURE_SOURCE for c in candles)

    def test_freshness_check_accepts_recent_and_rejects_stale(self) -> None:
        now = datetime.now(UTC)
        fresh = FixturePriceFeed(make_candles(now), now=now)
        fresh.check_fresh()  # no raise

        stale_candles = make_candles(now - timedelta(hours=2))
        stale = FixturePriceFeed(stale_candles, max_age=timedelta(minutes=15), now=now)
        with pytest.raises(StaleMarketDataError):
            stale.check_fresh()


# ---------------------------------------------------------------------------
# Stage 2 — portfolio state (investment allocation layer)
# ---------------------------------------------------------------------------


class TestPortfolioState:
    def test_payout_allocation_and_snapshot(self, ownex_dir: Path) -> None:
        reset_investment_singletons()
        manager = get_investment_manager()
        manager.update_total_capital(1000.0)

        alloc = manager.allocate_payout(1000.0, source="TEST_PAPER_PAYOUT")
        assert alloc["allocated"] == pytest.approx(1000.0)
        # The controller-level breakdown is reachable via the allocation API.
        strat_alloc = manager.allocation.get_strategy_allocation(STRATEGY_ID)
        assert strat_alloc is not None and strat_alloc.available_usd > 0

        snap = manager.snapshot()
        assert snap.total_capital == 1000.0
        assert snap.deployed == 0.0
        assert snap.available > 0
        assert snap.timestamp  # ISO timestamp on every snapshot

        deploy = manager.deploy(STRATEGY_ID, 200.0)
        assert deploy["success"] is True

        snap2 = manager.snapshot()
        assert snap2.deployed == pytest.approx(200.0)
        assert snap2.available == pytest.approx(snap.available - 200.0)

    def test_can_deploy_blocks_unknown_and_oversized(self, ownex_dir: Path) -> None:
        reset_investment_singletons()
        manager = get_investment_manager()
        manager.update_total_capital(1000.0)
        manager.allocate_payout(1000.0, source="TEST_PAPER_PAYOUT")

        assert manager.can_deploy("nonexistent_strategy", 10.0)["allowed"] is False
        # Far beyond any strategy allocation → rejected before any deploy.
        assert manager.can_deploy(STRATEGY_ID, 999_999.0)["allowed"] is False


# ---------------------------------------------------------------------------
# FLOW B — the full paper vertical slice
# ---------------------------------------------------------------------------


class TestPaperVerticalSlice:
    """market data → freshness → portfolio → signal → backtest → paper
    order → fill → persistence → restart reload → metrics → risk →
    decision record. One test, every stage asserted."""

    def test_end_to_end_paper_slice(self, ownex_dir: Path, wallet_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        reset_investment_singletons()
        manager = get_investment_manager()

        # ── Stage 1: market data fixture ──────────────────────────────
        now = datetime.now(UTC)
        candles = make_candles(now)
        feed = FixturePriceFeed(candles, now=now)
        feed.check_fresh()
        assert feed.latest.provenance == FIXTURE_PROVENANCE
        assert feed.latest.source == FIXTURE_SOURCE

        # ── Stage 2: portfolio state ──────────────────────────────────
        manager.update_total_capital(1000.0)
        alloc = manager.allocate_payout(1000.0, source="TEST_PAPER_PAYOUT")
        assert alloc["allocated"] == pytest.approx(1000.0)
        assert STRATEGY_ID in manager.get_allocation()
        deploy = manager.deploy(STRATEGY_ID, 200.0)
        assert deploy["success"] is True
        portfolio_snap = manager.snapshot()  # persists daily snapshot too
        assert portfolio_snap.deployed == pytest.approx(200.0)

        # ── Stage 3: strategy signal + backtest over fixture ──────────
        bt = run_backtest(candles, quantity=Decimal("1"))
        assert bt["mode"] == "SIMULATED_BACKTEST"
        assert bt["capital_class"] == CAPITAL_CLASS_SIMULATED
        assert bt["provenance"] == FIXTURE_PROVENANCE
        assert bt["signal"] == "BUY"  # closes net-up 100 → 110
        assert bt["gross_pnl_usd"] == pytest.approx(10.0)

        # ── Stage 4: paper order + fill via PaperTradingExecutor ──────
        config = make_config(wallet_path)
        assert config.mode == TradingMode.PAPER_TRADING
        assert config.is_simulation is True and config.is_live is False
        assert config.mode_label == CAPITAL_CLASS_PAPER

        # Spy on every real-execution entry point for the whole slice.
        real_spy = MagicMock(name="RealExecutor")
        jupiter_spy = MagicMock(name="JupiterClient")
        wallet_spy = MagicMock(name="SolanaWallet")
        monkeypatch.setattr(executor_module, "RealExecutor", real_spy)
        monkeypatch.setattr(executor_module, "JupiterClient", jupiter_spy)
        monkeypatch.setattr(executor_module, "SolanaWallet", wallet_spy)

        executor = PaperTradingExecutor(config, price_feed=feed)
        assert isinstance(executor, PaperTradingExecutor)

        # BUY leg at fixture price 100 (market buy fills at 100 * 1.005)
        feed.set_price(Decimal("100"))
        buy = make_order(side=OrderSide.BUY, quantity=Decimal("1"))
        r_buy = executor.execute_order(buy)
        assert r_buy.success and r_buy.report is not None
        assert r_buy.report.simulated is True
        assert r_buy.report.mode == "PAPER_TRADING"
        assert buy.status == OrderStatus.FILLED
        assert buy.avg_fill_price == Decimal("100.5")

        # SELL leg at fixture price 110 → realized round trip
        feed.set_price(Decimal("110"))
        sell = make_order(side=OrderSide.SELL, quantity=Decimal("1"))
        r_sell = executor.execute_order(sell)
        assert r_sell.success and r_sell.report is not None
        assert r_sell.report.mode == "PAPER_TRADING"
        assert sell.status == OrderStatus.FILLED
        assert sell.avg_fill_price == Decimal("109.45")

        # Paper-only proof: zero invocations of real components.
        real_spy.assert_not_called()
        jupiter_spy.assert_not_called()
        wallet_spy.assert_not_called()

        # Trade records carry paper provenance.
        trades = executor.get_trades()
        assert len(trades) == 2
        assert all(t.exchange == "paper" for t in trades)
        assert all(t.order_id for t in trades)

        # ── Stage 5: realized PnL → investment metrics ────────────────
        buy_t, sell_t = trades[0], trades[1]
        pnl = float((sell_t.price - buy_t.price) * buy_t.quantity - buy_t.fee - sell_t.fee)
        entry = float(buy_t.price)
        exit_ = float(sell_t.price)
        pnl_pct = (exit_ - entry) / entry * 100.0
        assert pnl == pytest.approx(8.32015, abs=1e-4)
        assert pnl_pct > 0

        result = manager.record_trade_result(
            strategy_id=STRATEGY_ID,
            symbol=PAIR,
            side="round_trip",
            entry_price=entry,
            exit_price=exit_,
            quantity=1.0,
            pnl=pnl,
            pnl_pct=pnl_pct,
            fee=float(buy_t.fee + sell_t.fee),
            currency="USDC",
            net_pnl_completeness="COMPLETE",
            metadata={
                "provenance_level": "DERIVED",
                "capital_class": CAPITAL_CLASS_PAPER,
                "mode": "SIMULATED",
                "data_source": FIXTURE_SOURCE,
                "order_ids": [buy.id, sell.id],
            },
        )
        assert result["paused"] is False

        # ── Stage 6: persistence ──────────────────────────────────────
        inv_dir = investment_paths.data_dir()
        assert inv_dir == ownex_dir / "investment"
        trades_file = investment_paths.trades_path()
        assert trades_file.exists()
        persisted = [json.loads(line) for line in trades_file.read_text().strip().splitlines() if line.strip()]
        assert len(persisted) == 1
        assert persisted[0]["strategy_id"] == STRATEGY_ID
        assert persisted[0]["currency"] == "USDC"
        assert persisted[0]["net_pnl_completeness"] == "COMPLETE"
        assert persisted[0]["metadata"]["capital_class"] == CAPITAL_CLASS_PAPER
        assert persisted[0]["metadata"]["provenance_level"] == "DERIVED"
        assert (inv_dir / "daily_snapshots.jsonl").exists()
        assert (inv_dir / "allocation_state.json").exists()
        assert (inv_dir / "manager_state.json").exists()
        assert wallet_path.exists()  # VirtualWallet JSON persisted

        # Decision/recommendation record via TradingStore (paper decision).
        store = TradingStore(data_dir=ownex_dir / "trading")
        decision = {
            "id": "dec_paper_slice_001",
            "kind": "recommendation",
            "action": "BUY→SELL round trip",
            "pair": PAIR,
            "quantity": "1",
            "mode": "PAPER_TRADING",
            "capital_class": CAPITAL_CLASS_PAPER,
            "provenance": FIXTURE_PROVENANCE,
            "data_source": FIXTURE_SOURCE,
            "rationale": "Fixture momentum signal; simulated fill only.",
        }
        store.upsert_item("recommendations", decision, id_key="id")
        assert store.get("recommendations") == [decision]

        # ── Stage 7: reload after simulated restart ───────────────────
        reset_investment_singletons()
        metrics2 = get_investment_metrics()
        sm = metrics2.get_strategy_metrics(STRATEGY_ID)
        assert sm.total_trades == 1
        assert sm.winning_trades == 1
        assert sm.win_rate == pytest.approx(1.0)
        assert sm.max_drawdown_pct == 0.0  # single winning trade → no drawdown

        manager2 = get_investment_manager()
        listing = {s["id"]: s for s in manager2.list_strategies()}
        assert listing[STRATEGY_ID]["active"] is True
        assert listing[STRATEGY_ID]["total_deployed"] == pytest.approx(200.0)
        snap_reloaded = manager2.snapshot()
        assert snap_reloaded.deployed == pytest.approx(200.0)

        # Wallet reload: new executor on the same persist path.
        feed2 = FixturePriceFeed(make_candles(datetime.now(UTC)))
        executor2 = PaperTradingExecutor(make_config(wallet_path), price_feed=feed2)
        expected_usdc = Decimal("1000") - Decimal("100.5") - Decimal("0.3015") + Decimal("109.45") - Decimal("0.32835")
        assert executor2.get_balance("USDC").free == pytest.approx(expected_usdc)
        assert executor2.get_balance("SOL").free == Decimal("5")  # bought 1, sold 1
        # Honest gap: order/trade history is NOT persisted — only the wallet.
        assert executor2.get_trades() == []

        # Decision record survives the restart.
        store2 = TradingStore(data_dir=ownex_dir / "trading")
        assert store2.get("recommendations") == [decision]

        # ── Stage 8: metrics (PnL, drawdown) after restart ─────────────
        consolidated = metrics2.consolidated_metrics()
        assert consolidated["total_trades"] == 1
        assert consolidated["total_pnl"] == pytest.approx(pnl, abs=1e-2)
        assert consolidated["data_trust"] == "UNTRUSTED"  # raw trades.jsonl in tmp
        prov = metrics2.data_provenance()
        assert prov["level"] == "DERIVED"  # weakest declared level, never inflated
        assert prov["trades"] == 1

        # ── Stage 9: risk check ───────────────────────────────────────
        guardian = RiskGuardian()
        risk_report = guardian.get_risk_report()
        ours = next(s for s in risk_report["strategies"] if s["id"] == STRATEGY_ID)
        assert ours["status"] == "active"
        assert ours["total_trades"] == 1
        assert ours["in_drawdown"] is False

        check = guardian.check_all_strategies()
        assert check["checked"] > 0
        healthy_ids = {h["strategy_id"] for h in check["healthy"]}
        assert STRATEGY_ID in healthy_ids
        assert STRATEGY_ID not in {p["strategy_id"] for p in check["paused"]}
        assert manager2.risk_report()["global_paused"] is False


# ---------------------------------------------------------------------------
# Negative paths
# ---------------------------------------------------------------------------


class TestNegativePaths:
    def test_stale_market_data_rejects_order_and_preserves_wallet(self, ownex_dir: Path, wallet_path: Path) -> None:
        reset_investment_singletons()
        now = datetime.now(UTC)
        stale_candles = make_candles(now - timedelta(hours=2))
        feed = FixturePriceFeed(stale_candles, max_age=timedelta(minutes=15), now=now)

        config = make_config(wallet_path)
        executor = PaperTradingExecutor(config, price_feed=feed)
        usdc_before = executor.get_balance("USDC").free

        order = make_order(side=OrderSide.BUY, quantity=Decimal("1"))
        result = executor.execute_order(order)

        assert result.success is False
        assert order.status == OrderStatus.REJECTED
        assert "Stale market data" in (result.error or "")
        # Wallet untouched — no debit, no phantom balance.
        assert executor.get_balance("USDC").free == usdc_before
        assert executor.get_trades() == []
        # The stale price was never served: freshness raised inside
        # get_price before the call could be recorded/returned.
        assert feed.price_calls == []

    def test_fresh_feed_price_failure_also_rejects(self, ownex_dir: Path, wallet_path: Path) -> None:
        """A feed that raises inside get_price (not just staleness) must
        reject the order — V5.1 BUG-7: no silent $100 fallback."""

        class ExplodingFeed(FixturePriceFeed):
            def get_price(self, pair: str) -> Decimal:
                raise RuntimeError("feed exploded")

        feed = ExplodingFeed(make_candles(datetime.now(UTC)))
        executor = PaperTradingExecutor(make_config(wallet_path), price_feed=feed)
        order = make_order(quantity=Decimal("1"))
        result = executor.execute_order(order)
        assert result.success is False
        assert order.status == OrderStatus.REJECTED
        assert executor.get_balance("USDC").free == Decimal("1000")

    def test_insufficient_balance_rejected_cleanly(self, ownex_dir: Path, wallet_path: Path) -> None:
        now = datetime.now(UTC)
        feed = FixturePriceFeed(make_candles(now))
        feed.set_price(Decimal("100"))
        executor = PaperTradingExecutor(make_config(wallet_path), price_feed=feed)

        # 100 SOL @ ~100.5 + fee ≈ $10k >> $1000 USDC.
        order = make_order(side=OrderSide.BUY, quantity=Decimal("100"))
        result = executor.execute_order(order)

        assert result.success is False
        assert order.status == OrderStatus.REJECTED
        assert "Insufficient" in (result.error or "")
        # Zero mutation: balances and ledger untouched by the rejection.
        assert executor.get_balance("USDC").free == Decimal("1000")
        assert executor.get_balance("SOL").free == Decimal("5")
        assert executor.get_trades() == []

    def test_partial_fill_is_not_reachable_documented_gap(self, ownex_dir: Path, wallet_path: Path) -> None:
        """PaperTradingExecutor fills market orders fully or rejects them;
        OrderStatus.PARTIALLY_FILLED exists in the enum but is never
        emitted (documented gap — see docs/v5.1/PAPER_TRADING.md)."""
        now = datetime.now(UTC)
        feed = FixturePriceFeed(make_candles(now))
        feed.set_price(Decimal("100"))
        executor = PaperTradingExecutor(make_config(wallet_path), price_feed=feed)

        # Non-marketable limit buy (limit 50 < market 100) → REJECTED, not
        # parked and not partially filled.
        limit = make_order(order_type=OrderType.LIMIT, price=Decimal("50"), quantity=Decimal("1"))
        result = executor.execute_order(limit)
        assert result.success is False
        assert limit.status == OrderStatus.REJECTED

        filled = make_order(quantity=Decimal("1"))
        executor.execute_order(filled)
        statuses = {o.status for o in executor._orders.values()}  # noqa: SLF001
        assert OrderStatus.PARTIALLY_FILLED not in statuses
        assert filled.status == OrderStatus.FILLED
        assert filled.filled_quantity == filled.quantity  # all-or-nothing

    def test_live_order_capability_absent_real_path_unreachable(self, ownex_dir: Path, wallet_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """LIVE_ORDER is never granted below LIVE_TRADING_AUTHORIZED, and
        the paper slice never instantiates or calls real execution."""
        # Default mode is DISCONNECTED → no capabilities at all.
        assert permissions.get_mode("jupiter") == permissions.PermissionMode.DISCONNECTED
        assert permissions.allows("jupiter", permissions.Capability.LIVE_ORDER) is False
        with pytest.raises(permissions.PermissionDeniedError):
            permissions.require("jupiter", permissions.Capability.LIVE_ORDER)

        # Even at PAPER_TRADING permission mode, LIVE_ORDER stays absent.
        # The ladder only allows contiguous escalation — walk it rung by rung.
        for mode in (
            permissions.PermissionMode.READ_ONLY,
            permissions.PermissionMode.MONITORING,
            permissions.PermissionMode.PAPER_TRADING,
        ):
            permissions.set_mode("jupiter", mode, reason="v5.2 slice test")
        assert permissions.get_mode("jupiter") == permissions.PermissionMode.PAPER_TRADING
        assert permissions.allows("jupiter", permissions.Capability.PAPER_ORDER) is True
        assert permissions.allows("jupiter", permissions.Capability.LIVE_ORDER) is False
        permissions.revoke("jupiter", reason="v5.2 slice test cleanup")

        # Paper executor never touches RealExecutor/Jupiter/SolanaWallet.
        real_spy = MagicMock(name="RealExecutor")
        jupiter_spy = MagicMock(name="JupiterClient")
        wallet_spy = MagicMock(name="SolanaWallet")
        monkeypatch.setattr(executor_module, "RealExecutor", real_spy)
        monkeypatch.setattr(executor_module, "JupiterClient", jupiter_spy)
        monkeypatch.setattr(executor_module, "SolanaWallet", wallet_spy)

        now = datetime.now(UTC)
        feed = FixturePriceFeed(make_candles(now))
        feed.set_price(Decimal("100"))
        executor = PaperTradingExecutor(make_config(wallet_path), price_feed=feed)
        executor.execute_order(make_order(side=OrderSide.BUY, quantity=Decimal("1")))
        executor.execute_order(make_order(side=OrderSide.SELL, quantity=Decimal("1")))

        real_spy.assert_not_called()
        jupiter_spy.assert_not_called()
        wallet_spy.assert_not_called()

        # create_executor routes PAPER_TRADING → PaperTradingExecutor only.
        ex = create_executor(make_config(wallet_path / "second.json"), price_feed=feed)
        assert isinstance(ex, PaperTradingExecutor)

    def test_capital_classes_stay_separated(self, ownex_dir: Path, wallet_path: Path) -> None:
        """Real vs paper vs simulated capital must never be conflated."""
        reset_investment_singletons()
        now = datetime.now(UTC)
        feed = FixturePriceFeed(make_candles(now))
        feed.set_price(Decimal("100"))
        config = make_config(wallet_path)
        executor = PaperTradingExecutor(config, price_feed=feed)
        result = executor.execute_order(make_order(quantity=Decimal("1")))

        # Wallet is PAPER capital.
        assert config.mode_label == "PAPER"
        assert result.report is not None
        assert result.report.mode == "PAPER_TRADING"
        assert result.report.simulated is True
        assert executor.get_trades()[0].exchange == "paper"

        # Metrics layer labels derived/simulated figures honestly.
        trust = investment_paths.trades_data_trust()
        assert trust["data_trust"] in {"UNTRUSTED", "PAPER_ONLY_RECOVERED"}
        assert trust["data_trust"] != "EXCHANGE_VERIFIED"
        consolidated = get_investment_metrics().consolidated_metrics()
        assert consolidated["total_trades"] == 0  # no real history in tmp dir


# ---------------------------------------------------------------------------
# Metrics + provenance under a controlled (non-contaminated) history
# ---------------------------------------------------------------------------


class TestMetricsAndProvenance:
    def test_pnl_and_drawdown_metrics_with_labels(self, ownex_dir: Path) -> None:
        reset_investment_singletons()
        metrics = get_investment_metrics()

        # Two SIMULATED round trips: +8.32 then -3.00 → drawdown must show.
        metrics.record_trade(
            strategy_id=STRATEGY_ID,
            symbol=PAIR,
            side="round_trip",
            entry_price=100.5,
            exit_price=109.45,
            quantity=1.0,
            pnl=8.32,
            pnl_pct=8.9,
            fee=0.63,
            currency="USDC",
            net_pnl_completeness="COMPLETE",
            metadata={
                "provenance_level": "DERIVED",
                "capital_class": CAPITAL_CLASS_PAPER,
                "mode": "SIMULATED",
                "data_source": FIXTURE_SOURCE,
            },
        )
        metrics.record_trade(
            strategy_id=STRATEGY_ID,
            symbol=PAIR,
            side="round_trip",
            entry_price=110.0,
            exit_price=107.0,
            quantity=1.0,
            pnl=-3.0,
            pnl_pct=-2.7,
            fee=0.65,
            currency="USDC",
            net_pnl_completeness="COMPLETE",
            metadata={
                "provenance_level": "DERIVED",
                "capital_class": CAPITAL_CLASS_PAPER,
                "mode": "SIMULATED",
                "data_source": FIXTURE_SOURCE,
            },
        )

        rm = metrics.get_strategy_metrics(STRATEGY_ID)
        assert rm.total_trades == 2
        assert rm.winning_trades == 1
        assert rm.losing_trades == 1
        assert rm.max_drawdown_pct > 0.0
        assert rm.current_drawdown_pct > 0.0
        assert rm.win_rate == pytest.approx(0.5)

        # Provenance: weakest declared level is DERIVED — paper/simulated
        # figures are never presented as exchange-verified.
        prov = metrics.data_provenance()
        assert prov == {"level": "DERIVED", "trades": 2}
        consolidated = metrics.consolidated_metrics()
        assert consolidated["data_trust"] == "UNTRUSTED"
        assert consolidated["data_source"] == "trades.jsonl"

        # Persistence: a fresh instance reloads the same labeled history.
        metrics_fresh = type(metrics)()
        rm2 = metrics_fresh.get_strategy_metrics(STRATEGY_ID)
        assert rm2.total_trades == 2
        assert rm2.max_drawdown_pct == pytest.approx(rm.max_drawdown_pct)
