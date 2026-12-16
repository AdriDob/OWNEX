from __future__ import annotations

import pytest

from core.polymarket.manager import PolymarketManager, list_strategies
from core.polymarket.strategies import (
    BTCArbitrageStrategy,
    CompleteSetArbitrage,
    PolymarketLPMarketMaker,
    SmartMoneyCopier,
    WeatherMarketStrategy,
)


def test_list_strategies():
    s = list_strategies()
    assert isinstance(s, dict)
    assert "btc_arb" in s
    assert "smart_money" in s
    assert "complete_arb" in s
    assert "weather" in s
    assert "lp_mm" in s
    assert len(s) == 5


def test_manager_list():
    mgr = PolymarketManager()
    assert mgr is not None


class TestBTCArbitrage:
    def test_init(self):
        s = BTCArbitrageStrategy()
        assert s.name == "polymarket_btc_arb"

    def test_check_setup_no_binance(self):
        s = BTCArbitrageStrategy()
        assert s.name == "polymarket_btc_arb"

    @pytest.mark.asyncio
    async def test_check_setup(self):
        s = BTCArbitrageStrategy({"btc_move_threshold": 50})
        result = await s.check_setup()
        assert isinstance(result, dict)
        # binance might not be reachable in CI
        assert "binance" in result
        assert "ready" in result

    @pytest.mark.asyncio
    async def test_scan_opportunity(self):
        s = BTCArbitrageStrategy()
        result = await s.scan_opportunity()
        assert isinstance(result, dict)
        assert "signal" in result
        assert "btc_move" in result

    def test_make_plan_no_signal(self):
        s = BTCArbitrageStrategy()
        plan = s.make_plan({"signal": False, "reason": "test"})
        assert plan.get("execute") is False

    def test_make_plan_with_signal(self):
        s = BTCArbitrageStrategy()
        plan = s.make_plan({"signal": True, "direction": "up", "btc_move": 100, "btc_price": 65000})
        assert plan.get("execute") is True
        assert plan.get("side") == "BUY"
        assert plan.get("outcome") == "YES"
        assert plan.get("size_usd") == 1.0


class TestSmartMoneyCopier:
    def test_init(self):
        s = SmartMoneyCopier()
        assert s.name == "polymarket_smart_money"

    @pytest.mark.asyncio
    async def test_scan_top_traders(self):
        s = SmartMoneyCopier()
        traders = await s.scan_top_traders(limit=3)
        assert isinstance(traders, list)

    @pytest.mark.asyncio
    async def test_generate_copy_signals(self):
        s = SmartMoneyCopier()
        signals = await s.generate_copy_signals()
        assert isinstance(signals, list)

    def test_empty_target_user(self):
        s = SmartMoneyCopier()
        assert s._target_user == ""


class TestCompleteSetArbitrage:
    def test_init(self):
        s = CompleteSetArbitrage()
        assert s.name == "polymarket_complete_arb"

    @pytest.mark.asyncio
    async def test_scan_opportunities(self):
        s = CompleteSetArbitrage({"min_spread": 0.5})
        opps = await s.scan_opportunities(limit=5)
        assert isinstance(opps, list)

    def test_config_min_spread(self):
        s = CompleteSetArbitrage({"min_spread": 0.1})
        assert s._min_spread == 0.1


class TestWeatherMarketStrategy:
    def test_init(self):
        s = WeatherMarketStrategy()
        assert s.name == "polymarket_weather"

    @pytest.mark.asyncio
    async def test_fetch_temperature(self):
        s = WeatherMarketStrategy()
        data = await s.fetch_temperature()
        assert isinstance(data, dict)

    def test_predict_settlement(self):
        s = WeatherMarketStrategy()
        result = s.predict_settlement({"current_temp": 35, "today_max": 38}, threshold=30)
        assert result.get("predictable") is True
        assert result.get("prediction") == "above"
        assert isinstance(result.get("confidence"), float)

    def test_predict_below(self):
        s = WeatherMarketStrategy()
        result = s.predict_settlement({"current_temp": 15, "today_max": 20}, threshold=30)
        assert result.get("predictable") is True
        assert result.get("prediction") == "below"

    def test_predict_no_data(self):
        s = WeatherMarketStrategy()
        result = s.predict_settlement({}, threshold=30)
        assert result.get("predictable") is False


class TestPolymarketLPMarketMaker:
    def test_init(self):
        s = PolymarketLPMarketMaker()
        assert s.name == "polymarket_lp"

    @pytest.mark.asyncio
    async def test_get_open_orders(self):
        s = PolymarketLPMarketMaker()
        orders = await s.get_open_orders()
        assert isinstance(orders, list)

    @pytest.mark.asyncio
    async def test_price_orders(self):
        s = PolymarketLPMarketMaker()
        orders = await s.price_orders("market-123", {"YES": 0.65, "NO": 0.35})
        assert isinstance(orders, list)
        assert len(orders) == 2

    @pytest.mark.asyncio
    async def test_summary(self):
        s = PolymarketLPMarketMaker()
        summary = await s.summary()
        assert isinstance(summary, dict)
        assert "active_orders" in summary


# ── Read-only connection adapter (public address only, no signer) ─────────


class TestReadOnlyAdapter:
    def test_address_validation_rejects_non_evm(self) -> None:
        from cores.connections import polymarket as adapter

        assert adapter.is_valid_address("0x" + "a" * 40) is True
        assert adapter.is_valid_address("0x123") is False
        assert adapter.is_valid_address("metamask.eth") is False

    def test_sync_rejects_invalid_address_without_network(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from cores.connections import polymarket as adapter

        def boom(*_a, **_k):  # pragma: no cover - must not run
            raise AssertionError("network must not be touched for an invalid address")

        monkeypatch.setattr(adapter, "_get_json", boom)
        with pytest.raises(adapter.PolymarketAddressError):
            adapter.sync_polymarket("not-an-address")

    def test_sync_returns_generic_snapshot_shape(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from cores.connections import polymarket as adapter

        address = "0x" + "b" * 40

        def fake_get_json(url: str, params=None, timeout: float = 15.0):
            params = params or {}
            if url.endswith("/positions"):
                return [
                    {
                        "slug": "will-it-rain",
                        "title": "Will it rain?",
                        "size": 10.0,
                        "avgPrice": 0.4,
                        "curPrice": 0.5,
                        "currentValue": 5.0,
                        "percentPnl": 25.0,
                        "outcome": "Yes",
                        "conditionId": "0xcond",
                    }
                ]
            if url.endswith("/value"):
                return [{"user": address, "value": 5.0}]
            if url.endswith("/activity"):
                return [
                    {
                        "side": "BUY",
                        "slug": "will-it-rain",
                        "size": 10.0,
                        "price": 0.4,
                        "usdcSize": 4.0,
                        "timestamp": 1767225600,
                        "outcome": "Yes",
                        "title": "Will it rain?",
                    }
                ]
            if url.endswith("/markets"):
                return [{"conditionId": "0xcond", "question": "Will it rain?", "slug": "will-it-rain", "outcomePrices": ["0.5", "0.5"], "volume": 1234.0, "endDate": "2026-12-31"}]
            raise AssertionError(f"unexpected url {url}")

        monkeypatch.setattr(adapter, "_get_json", fake_get_json)
        snap = adapter.sync_polymarket(address)

        assert snap["wallet_mode"] == "public_address_only"
        assert snap["signer"] == "none"
        assert snap["positions"][0]["asset_type"] == "prediction_market"
        assert snap["positions"][0]["currency"] == "USDC"
        assert snap["balances"] == [{"currency": "USDC", "amount": 5.0, "source": adapter.ENDPOINTS["value"]}]
        assert snap["records"][0]["type"] == "buy"
        assert snap["markets"][0]["market_id"] == "0xcond"
        # No signing surface exists on the payload.
        assert not {"private_key", "seed_phrase", "signer_key"} & set(snap)

    def test_sync_propagates_unavailable(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from cores.connections import polymarket as adapter

        def failing(*_a, **_k):
            raise adapter.PolymarketUnavailableError("down")

        monkeypatch.setattr(adapter, "_get_json", failing)
        with pytest.raises(adapter.PolymarketUnavailableError):
            adapter.sync_polymarket("0x" + "c" * 40)
