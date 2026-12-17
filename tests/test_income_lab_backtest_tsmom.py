"""F2 TSMOM backtest tests: offline synthetic candles plus an opt-in real-data run."""

from __future__ import annotations

import json
import os
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from core.quant.backtest_tsmom import (
    PROVISIONAL_COST_MODEL_ID,
    STRATEGY_ID,
    BacktestError,
    CostModel,
    backtest_from_data_lab,
    run_tsmom_backtest,
    write_backtest_report,
)
from core.quant.data_lab import Candle, DatasetManifest, write_dataset
from core.quant.data_lab import default_data_dir as data_lab_default_dir

STEP = 86_400_000
# 2026-01-29T00:00:00Z; candles run 01-29, 01-30, 01-31, 02-01, 02-02, 02-03.
START = 1_769_644_800_000


def _candle(index: int, open_price: str, close_price: str, start_ms: int = START) -> Candle:
    open_ms = start_ms + index * STEP
    high = max(Decimal(open_price), Decimal(close_price))
    low = min(Decimal(open_price), Decimal(close_price))
    return Candle(
        open_time_ms=open_ms,
        close_time_ms=open_ms + STEP - 1,
        open=Decimal(open_price),
        high=high,
        low=low,
        close=Decimal(close_price),
        volume=Decimal("1"),
        quote_volume=Decimal("1"),
    )


def _up_market() -> tuple[Candle, ...]:
    # closes: 100, 100, 110 (signal +10%), then a rising fill window.
    prices = [
        ("100", "100"),
        ("100", "100"),
        ("100", "110"),
        ("120", "126"),
        ("126", "132.6"),
        ("132.6", "140"),
    ]
    return tuple(_candle(index, open_price, close_price) for index, (open_price, close_price) in enumerate(prices))


def _down_market() -> tuple[Candle, ...]:
    prices = [
        ("100", "100"),
        ("100", "100"),
        ("100", "90"),
        ("90", "95"),
        ("95", "100"),
        ("100", "105"),
    ]
    return tuple(_candle(index, open_price, close_price) for index, (open_price, close_price) in enumerate(prices))


def test_signal_fills_next_open_and_charges_entry_and_exit_cost() -> None:
    result = run_tsmom_backtest({"BTCUSDT": _up_market()}, lookback_days=1)
    assert len(result.rebalances) == 1
    rebalance = result.rebalances[0]
    assert rebalance["fill_day_ms"] == START + 3 * STEP
    assert rebalance["weights"] == {"BTCUSDT": 1.0}
    assert len(result.trades) == 1
    trade = result.trades[0]
    assert trade.timestamp == (START + 3 * STEP) / 1000.0
    # 15 bps one way on entry and on the final close-out.
    assert trade.cost == pytest.approx(0.003, abs=1e-12)
    # Entry fills at the open of 02-01 (120) and the series closes at 140.
    expected_gross = 140 / 120 - 1.0
    assert trade.gross_return == pytest.approx(expected_gross, abs=1e-12)

    expected_net = (1 + (126 / 120 - 1) - 0.0015) * (1 + (132.6 / 126 - 1)) * (1 + (140 / 132.6 - 1) - 0.0015) - 1.0
    assert result.metrics["total_return_net"] == pytest.approx(expected_net, abs=1e-9)
    assert result.metrics["costs_total"] == pytest.approx(0.003, abs=1e-12)
    assert result.metrics["trade_count"] == 1
    assert result.parameters["strategy_id"] == STRATEGY_ID
    assert result.parameters["cost_model"]["status"] == "PROVISIONAL_NOT_APPROVED"


def test_negative_signal_stays_flat_without_trades_or_costs() -> None:
    result = run_tsmom_backtest({"BTCUSDT": _down_market()}, lookback_days=1)
    assert result.rebalances[0]["weights"] == {}
    assert result.trades == ()
    assert result.metrics["total_return_net"] == 0.0
    assert result.metrics["costs_total"] == 0.0
    assert result.metrics["trade_count"] == 0


def test_equal_weight_across_positive_signals_only() -> None:
    result = run_tsmom_backtest({"BTCUSDT": _up_market(), "ETHUSDT": _up_market()}, lookback_days=1)
    assert result.rebalances[0]["weights"] == {"BTCUSDT": 0.5, "ETHUSDT": 0.5}
    result = run_tsmom_backtest({"BTCUSDT": _up_market(), "ETHUSDT": _down_market()}, lookback_days=1)
    assert result.rebalances[0]["weights"] == {"BTCUSDT": 1.0}


def test_future_prices_do_not_change_the_month_end_decision() -> None:
    base = _up_market()
    altered = (*base[:3], _candle(3, "999", "1"), _candle(4, "1", "999"), _candle(5, "999", "1"))
    first = run_tsmom_backtest({"BTCUSDT": base}, lookback_days=1)
    second = run_tsmom_backtest({"BTCUSDT": altered}, lookback_days=1)
    assert first.rebalances[0]["signals"] == second.rebalances[0]["signals"]
    assert first.rebalances[0]["weights"] == second.rebalances[0]["weights"]
    assert first.trades[0].timestamp == second.trades[0].timestamp


def test_misaligned_short_or_invalid_inputs_are_rejected() -> None:
    with pytest.raises(BacktestError, match="at least one dataset"):
        run_tsmom_backtest({})
    with pytest.raises(BacktestError, match="has 4 candles"):
        run_tsmom_backtest({"BTCUSDT": _up_market(), "ETHUSDT": _up_market()[:4]}, lookback_days=1)
    shifted = tuple(_candle(index, "100", "100", start_ms=START + STEP) for index in range(6))
    with pytest.raises(BacktestError, match="aligned"):
        run_tsmom_backtest({"BTCUSDT": _up_market(), "ETHUSDT": shifted}, lookback_days=1)
    with pytest.raises(BacktestError, match="lookback_days \\+ 2"):
        run_tsmom_backtest({"BTCUSDT": _up_market()}, lookback_days=10)
    with pytest.raises(BacktestError, match="lookback_days"):
        run_tsmom_backtest({"BTCUSDT": _up_market()}, lookback_days=0)
    bad_cost = CostModel(cost_model_id="bad", fee_bps=-1.0, slippage_bps=0.0)
    with pytest.raises(BacktestError, match="cost model"):
        run_tsmom_backtest({"BTCUSDT": _up_market()}, lookback_days=1, cost_model=bad_cost)


def test_no_rebalance_signal_after_lookback_is_rejected() -> None:
    # All candles inside one UTC month (2026-02-01..06): no month-end candle before the last day.
    february_start = START + 3 * STEP
    candles = tuple(_candle(index, "100", "110", start_ms=february_start) for index in range(6))
    with pytest.raises(BacktestError, match="no UTC month-end"):
        run_tsmom_backtest({"BTCUSDT": candles}, lookback_days=1)


def test_report_hash_is_reproducible_and_cost_sensitive() -> None:
    first = run_tsmom_backtest({"BTCUSDT": _up_market()}, lookback_days=1)
    second = run_tsmom_backtest({"BTCUSDT": _up_market()}, lookback_days=1)
    assert first.report_hash == second.report_hash
    assert first.report_hash.startswith("sha256:")
    assert first.report["report_hash"] == first.report_hash
    pricier = CostModel(cost_model_id="test:pricier", fee_bps=50.0, slippage_bps=10.0)
    third = run_tsmom_backtest({"BTCUSDT": _up_market()}, lookback_days=1, cost_model=pricier)
    assert third.report_hash != first.report_hash
    assert third.parameters["cost_model"]["cost_model_id"] == "test:pricier"


def test_write_report_is_atomic_and_never_overwritten(tmp_path: Path) -> None:
    result = run_tsmom_backtest({"BTCUSDT": _up_market()}, lookback_days=1)
    report_dir = tmp_path / "reports"
    target = write_backtest_report(result, report_dir)
    assert target.is_file()
    assert target.name == f"backtest-{result.report_hash.split(':', 1)[1][:12]}.json"
    assert not [path for path in report_dir.iterdir() if path.name.endswith(".tmp")]
    assert write_backtest_report(result, report_dir) == target

    original = target.read_text(encoding="utf-8")
    target.write_text(original + " ", encoding="utf-8")
    with pytest.raises(BacktestError, match="different content"):
        write_backtest_report(result, report_dir)


def _persist_dataset(data_dir: Path, symbol: str, candles: tuple[Candle, ...]) -> DatasetManifest:
    return write_dataset(
        candles,
        symbol=symbol,
        interval="1d",
        fetched_at_utc="2026-12-16T12:00:00+00:00",
        raw_sha256="sha256:" + "0" * 64,
        data_dir=data_dir,
    )


def test_backtest_from_data_lab_records_dataset_identity_and_detects_tampering(tmp_path: Path) -> None:
    data_dir = tmp_path / "income_lab"
    btc = _persist_dataset(data_dir, "BTCUSDT", _up_market())
    eth = _persist_dataset(data_dir, "ETHUSDT", _down_market())
    result = backtest_from_data_lab([eth.dataset_id, btc.dataset_id], data_dir=data_dir, lookback_days=1)
    assert result.parameters["dataset_ids"] == {"BTCUSDT": btc.dataset_id, "ETHUSDT": eth.dataset_id}
    assert result.parameters["dataset_hashes"] == {"BTCUSDT": btc.dataset_hash, "ETHUSDT": eth.dataset_hash}
    assert result.metrics["trade_count"] == 1

    candles_path = data_dir / "datasets" / btc.dataset_id / "candles.jsonl"
    candles_path.write_bytes(candles_path.read_bytes() + b"{}\n")
    with pytest.raises(ValueError, match="hash mismatch"):
        backtest_from_data_lab([btc.dataset_id], data_dir=data_dir, lookback_days=1)


def test_data_lab_default_dir_is_used_when_not_overridden(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("OWNEX_INCOME_LAB_DATA_DIR", str(tmp_path))
    assert data_lab_default_dir() == tmp_path
    assert PROVISIONAL_COST_MODEL_ID.startswith("provisional:")


# ── Real-data run over downloaded Data Lab datasets (no network, opt-in) ───

LIVE_TEST_ENABLED = os.environ.get("OWNEX_INCOME_LAB_LIVE_TEST") == "1"
LIVE_SYMBOLS = ("BTCUSDT", "ETHUSDT")


def _live_data_dir() -> Path:
    return Path(os.environ.get("OWNEX_INCOME_LAB_LIVE_DIR", "/tmp/ownex-income-lab-live"))


def _live_dataset_ids(data_dir: Path) -> list[str]:
    ids: dict[str, str] = {}
    for manifest_path in sorted((data_dir / "datasets").glob("*/manifest.json")):
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("symbol") in LIVE_SYMBOLS and manifest.get("interval") == "1d":
            ids[str(manifest["symbol"])] = str(manifest["dataset_id"])
    return [ids[symbol] for symbol in sorted(ids)]


@pytest.mark.skipif(not LIVE_TEST_ENABLED, reason="set OWNEX_INCOME_LAB_LIVE_TEST=1 to run the real-data backtest")
def test_live_tsmom_backtest_on_real_datasets_is_reproducible(tmp_path: Path) -> None:
    data_dir = _live_data_dir()
    dataset_ids = _live_dataset_ids(data_dir)
    if len(dataset_ids) != len(LIVE_SYMBOLS):
        pytest.skip(f"missing real datasets for {LIVE_SYMBOLS} in {data_dir}")

    first = backtest_from_data_lab(dataset_ids, data_dir=data_dir)
    second = backtest_from_data_lab(dataset_ids, data_dir=data_dir)
    assert first.report_hash == second.report_hash
    assert first.metrics["trade_count"] >= 1
    assert first.metrics["sharpe_net"] is not None
    assert first.metrics["max_drawdown_pct"] >= 0.0
    assert first.parameters["dataset_hashes"]["BTCUSDT"].startswith("sha256:")
    assert first.parameters["dataset_hashes"]["ETHUSDT"].startswith("sha256:")
    assert first.metrics["costs_total"] > 0.0
    assert first.metrics["backtest_start_ms"] > first.rebalances[0]["signal_day_ms"] - 1

    report_dir = Path(os.environ.get("OWNEX_INCOME_LAB_REPORT_DIR", str(tmp_path)))
    report_path = write_backtest_report(first, report_dir)
    saved = json.loads(report_path.read_text(encoding="utf-8"))
    assert saved["report_hash"] == first.report_hash
    assert saved["parameters"]["cost_model"]["status"] == "PROVISIONAL_NOT_APPROVED"
    assert write_backtest_report(first, report_dir) == report_path


def test_backtest_result_is_plain_data(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("OWNEX_INCOME_LAB_REPORT_DIR", str(tmp_path))
    result = run_tsmom_backtest({"BTCUSDT": _up_market()}, lookback_days=1)
    payload: dict[str, Any] = json.loads(json.dumps(result.report, sort_keys=True))
    assert payload["metrics"]["trade_count"] == result.metrics["trade_count"]
