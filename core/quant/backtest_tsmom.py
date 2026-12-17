"""Deterministic TSMOM long/flat backtest over Income Lab datasets (F2).

Implements the ``tsmom-binance-spot-long-flat`` StrategySpec draft over
immutable Data Lab datasets (``core/quant/data_lab.py``):

* signal: ``close[t] / close[t - lookback] - 1`` on closed daily UTC candles;
* long when the signal is > 0, flat otherwise;
* equal weight across assets with a positive signal, gross exposure <= 1;
* rebalance at UTC month-end close, fill at the next candle open;
* costs: explicit provisional Binance Spot taker fee + slippage per traded
  notional, charged on entry and on exit.

Simulation only: no orders, no exchange access, no credentials, no LIVE
permission. Costs are provisional research assumptions, not an approved
cost model. A backtest is never income evidence.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from core.quant.contracts import TradeOutcome
from core.quant.data_lab import Candle, DataLabError, default_data_dir, load_dataset
from core.quant.evaluation import max_drawdown, sharpe_ratio, total_return

DEFAULT_LOOKBACK_DAYS = 365
DEFAULT_PERIODS_PER_YEAR = 365
PROVISIONAL_COST_MODEL_ID = "provisional:binance-spot-taker-v0"
PROVISIONAL_FEE_BPS = 10.0
PROVISIONAL_SLIPPAGE_BPS = 5.0
REPORT_SCHEMA_VERSION = "income-lab-backtest-report-v1.0.0"
STRATEGY_ID = "tsmom-binance-spot-long-flat"
STRATEGY_VERSION = "0.1.0"
DEFAULT_REPORT_DIR = Path("/tmp/ownex-income-lab-reports")
_HASH_ROUND = 12


class BacktestError(DataLabError):
    """The TSMOM backtest cannot run with the given inputs."""


@dataclass(frozen=True)
class CostModel:
    """Provisional one-way cost per traded notional, in basis points."""

    cost_model_id: str
    fee_bps: float
    slippage_bps: float

    @property
    def one_way_rate(self) -> float:
        return (self.fee_bps + self.slippage_bps) / 10_000.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "cost_model_id": self.cost_model_id,
            "fee_bps": self.fee_bps,
            "slippage_bps": self.slippage_bps,
            "one_way_rate": self.one_way_rate,
            "status": "PROVISIONAL_NOT_APPROVED",
        }


DEFAULT_COST_MODEL = CostModel(
    cost_model_id=PROVISIONAL_COST_MODEL_ID,
    fee_bps=PROVISIONAL_FEE_BPS,
    slippage_bps=PROVISIONAL_SLIPPAGE_BPS,
)


@dataclass(frozen=True)
class TsmomBacktestResult:
    """One reproducible backtest run: inputs, metrics, trades and report hash."""

    parameters: Mapping[str, Any]
    metrics: Mapping[str, Any]
    trades: tuple[TradeOutcome, ...]
    rebalances: tuple[Mapping[str, Any], ...]
    report: Mapping[str, Any]
    report_hash: str


def _month(ms: int) -> int:
    return datetime.fromtimestamp(ms / 1000, tz=UTC).month


def _aligned_series(datasets: Mapping[str, Sequence[Candle]]) -> tuple[tuple[int, ...], list[tuple[Decimal, Decimal, Decimal]]]:
    """Validate alignment across symbols and return times plus per-day (open, close) rows.

    Returns ``(open_times_ms, rows)`` where ``rows[i]`` is a tuple of
    ``(open, close)`` pairs, one per symbol in the sorted symbol order.
    """
    if not datasets:
        raise BacktestError("at least one dataset is required")
    symbols = sorted(datasets)
    first = tuple(datasets[symbols[0]])
    if not first:
        raise BacktestError("datasets must not be empty")
    times = tuple(candle.open_time_ms for candle in first)
    for symbol in symbols[1:]:
        series = tuple(datasets[symbol])
        if len(series) != len(first):
            raise BacktestError(f"dataset for {symbol} has {len(series)} candles; expected {len(first)}")
        if any(candle.open_time_ms != expected for candle, expected in zip(series, times, strict=True)):
            raise BacktestError(f"dataset for {symbol} is not aligned on open_time_ms with the other symbols")
    rows = [tuple((datasets[symbol][index].open, datasets[symbol][index].close) for symbol in symbols) for index in range(len(first))]
    return times, rows


def run_tsmom_backtest(
    datasets: Mapping[str, Sequence[Candle]],
    *,
    dataset_ids: Mapping[str, str] | None = None,
    dataset_hashes: Mapping[str, str] | None = None,
    lookback_days: int = DEFAULT_LOOKBACK_DAYS,
    cost_model: CostModel = DEFAULT_COST_MODEL,
    periods_per_year: int = DEFAULT_PERIODS_PER_YEAR,
) -> TsmomBacktestResult:
    """Run the TSMOM long/flat backtest and return a deterministic report."""
    if isinstance(lookback_days, bool) or not isinstance(lookback_days, int) or lookback_days < 1:
        raise BacktestError("lookback_days must be an integer >= 1")
    if isinstance(periods_per_year, bool) or not isinstance(periods_per_year, int) or periods_per_year < 1:
        raise BacktestError("periods_per_year must be an integer >= 1")
    if cost_model.fee_bps < 0 or cost_model.slippage_bps < 0:
        raise BacktestError("cost model values must be >= 0")

    symbols = sorted(datasets)
    times, rows = _aligned_series(datasets)
    count = len(times)
    if count <= lookback_days + 1:
        raise BacktestError(f"at least lookback_days + 2 candles are required: have {count}, lookback {lookback_days}")

    # Rebalance signal days: the last candle of each UTC month.
    signal_days = [index for index in range(lookback_days, count - 1) if index == count - 1 or _month(times[index]) != _month(times[index + 1])]
    if not signal_days:
        raise BacktestError("no UTC month-end candles available after the lookback window")

    symbol_count = len(symbols)
    zero_weights = tuple(0.0 for _ in symbols)
    targets: dict[int, tuple[float, ...]] = {}
    rebalances: list[dict[str, Any]] = []
    for signal_day in signal_days:
        weights: list[float] = []
        signals: list[float] = []
        for position in range(symbol_count):
            close_price = rows[signal_day][position][1]
            base_close = rows[signal_day - lookback_days][position][1]
            signal = float(close_price / base_close) - 1.0
            signals.append(signal)
            weights.append(1.0 if signal > 0.0 else 0.0)
        winners = sum(weights)
        target = tuple(round(1.0 / winners, 12) if winners > 0.0 and weight > 0.0 else 0.0 for weight in weights)
        fill_day = signal_day + 1
        targets[fill_day] = target
        rebalances.append(
            {
                "signal_day_ms": times[signal_day],
                "fill_day_ms": times[fill_day],
                "signals": {symbol: round(value, 12) for symbol, value in zip(symbols, signals, strict=True)},
                "weights": {symbol: weight for symbol, weight in zip(symbols, target, strict=True) if weight > 0.0},
            }
        )

    rate = cost_model.one_way_rate
    first_fill = min(targets)
    overnight = [0.0] * count
    intraday = [0.0] * count
    costs = [0.0] * count
    entry_costs: dict[int, float] = {}
    exit_costs: dict[int, float] = {}
    current = zero_weights

    for day in range(1, count):
        previous_close = rows[day - 1]
        today = rows[day]
        overnight_return = 0.0
        for position, weight in enumerate(current):
            if weight > 0.0:
                overnight_return += weight * (float(today[position][0] / previous_close[position][1]) - 1.0)
        overnight[day] = overnight_return
        target = targets.get(day)
        if target is not None:
            exit_cost = sum(max(current[position] - target[position], 0.0) for position in range(symbol_count)) * rate
            entry_cost = sum(max(target[position] - current[position], 0.0) for position in range(symbol_count)) * rate
            costs[day] = exit_cost + entry_cost
            exit_costs[day] = exit_cost
            entry_costs[day] = entry_cost
            current = target
        intraday_return = 0.0
        for position, weight in enumerate(current):
            if weight > 0.0:
                intraday_return += weight * (float(today[position][1] / today[position][0]) - 1.0)
        intraday[day] = intraday_return

    # Close any open position at the last close and charge the closing cost.
    closing_cost = sum(current) * rate
    costs[count - 1] += closing_cost

    net_returns = [0.0] * count
    gross_returns = [0.0] * count
    for day in range(first_fill, count):
        gross_returns[day] = overnight[day] + intraday[day]
        net_returns[day] = gross_returns[day] - costs[day]

    trade_days = sorted(targets)
    trades: list[TradeOutcome] = []
    for position, start in enumerate(trade_days):
        target = targets[start]
        if sum(target) <= 0.0:
            continue
        end = trade_days[position + 1] if position + 1 < len(trade_days) else count
        factor = 1.0
        for day in range(start, end):
            factor *= 1.0 + gross_returns[day]
        if end < count:
            factor *= 1.0 + overnight[end]
            exit_cost = exit_costs[end]
        else:
            exit_cost = sum(target) * rate
        trades.append(
            TradeOutcome(
                timestamp=times[start] / 1000.0,
                gross_return=round(factor - 1.0, 12),
                cost=round(entry_costs[start] + exit_cost, 12),
            )
        )

    active = net_returns[first_fill:]
    drawdown_pct, drawdown_days = max_drawdown(active)
    sharpe = sharpe_ratio(active, periods_per_year)
    parameters: dict[str, Any] = {
        "strategy_id": STRATEGY_ID,
        "strategy_version": STRATEGY_VERSION,
        "symbols": list(symbols),
        "dataset_ids": dict(dataset_ids or {}),
        "dataset_hashes": dict(dataset_hashes or {}),
        "lookback_days": lookback_days,
        "periods_per_year": periods_per_year,
        "signal_rule": "close[t] / close[t - lookback_days] - 1 > 0",
        "execution": "rebalance at UTC month-end close, fill at next candle open",
        "sizing": "equal weight across positive-signal assets, max gross exposure 1.0",
        "cost_model": cost_model.to_dict(),
        "evidence_level": "BACKTEST",
    }
    metrics: dict[str, Any] = {
        "backtest_start_ms": times[first_fill],
        "backtest_end_ms": times[-1],
        "days": len(active),
        "rebalance_count": len(rebalances),
        "trade_count": len(trades),
        "exposure_days": sum(1 for value in active if value != 0.0),
        "total_return_net": round(total_return(active), 12),
        "sharpe_net": None if sharpe is None else round(sharpe, 12),
        "max_drawdown_pct": round(drawdown_pct, 12),
        "max_drawdown_duration_days": drawdown_days,
        "costs_total": round(sum(costs[first_fill:]), 12),
    }
    report_body: dict[str, Any] = {
        "report_schema_version": REPORT_SCHEMA_VERSION,
        "parameters": parameters,
        "metrics": metrics,
        "trades": [
            {"timestamp": trade.timestamp, "gross_return": round(trade.gross_return, _HASH_ROUND), "cost": round(trade.cost, _HASH_ROUND)} for trade in trades
        ],
        "rebalances": rebalances,
    }
    report_hash = "sha256:" + hashlib.sha256(json.dumps(report_body, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    report = {**report_body, "report_hash": report_hash}
    return TsmomBacktestResult(
        parameters=parameters,
        metrics=metrics,
        trades=tuple(trades),
        rebalances=tuple(rebalances),
        report=report,
        report_hash=report_hash,
    )


def backtest_from_data_lab(
    dataset_ids: Sequence[str],
    *,
    data_dir: str | Path | None = None,
    lookback_days: int = DEFAULT_LOOKBACK_DAYS,
    cost_model: CostModel = DEFAULT_COST_MODEL,
    periods_per_year: int = DEFAULT_PERIODS_PER_YEAR,
) -> TsmomBacktestResult:
    """Load Data Lab datasets by id, verify their hashes and run the backtest."""
    root = Path(data_dir) if data_dir is not None else default_data_dir()
    datasets: dict[str, Sequence[Candle]] = {}
    ids: dict[str, str] = {}
    hashes: dict[str, str] = {}
    for dataset_id in dataset_ids:
        manifest, candles = load_dataset(dataset_id, root)
        if manifest.symbol in datasets:
            raise BacktestError(f"duplicate symbol {manifest.symbol} in dataset selection")
        datasets[manifest.symbol] = candles
        ids[manifest.symbol] = manifest.dataset_id
        hashes[manifest.symbol] = manifest.dataset_hash
    return run_tsmom_backtest(
        datasets,
        dataset_ids=ids,
        dataset_hashes=hashes,
        lookback_days=lookback_days,
        cost_model=cost_model,
        periods_per_year=periods_per_year,
    )


def default_report_dir() -> Path:
    override = os.environ.get("OWNEX_INCOME_LAB_REPORT_DIR", "").strip()
    return Path(override) if override else DEFAULT_REPORT_DIR


def write_backtest_report(result: TsmomBacktestResult, report_dir: str | Path | None = None) -> Path:
    """Persist the report atomically; an existing different report is never overwritten."""
    root = Path(report_dir) if report_dir is not None else default_report_dir()
    payload = json.dumps(result.report, indent=2, sort_keys=True) + "\n"
    target = root / f"backtest-{result.report_hash.split(':', 1)[1][:12]}.json"
    if target.exists():
        if target.read_text(encoding="utf-8") != payload:
            raise BacktestError(f"report {target} exists with different content")
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    try:
        tmp.write_text(payload, encoding="utf-8")
        tmp.replace(target)
    finally:
        tmp.unlink(missing_ok=True)
    return target


__all__ = [
    "DEFAULT_COST_MODEL",
    "DEFAULT_LOOKBACK_DAYS",
    "DEFAULT_PERIODS_PER_YEAR",
    "DEFAULT_REPORT_DIR",
    "PROVISIONAL_COST_MODEL_ID",
    "PROVISIONAL_FEE_BPS",
    "PROVISIONAL_SLIPPAGE_BPS",
    "REPORT_SCHEMA_VERSION",
    "STRATEGY_ID",
    "STRATEGY_VERSION",
    "BacktestError",
    "CostModel",
    "TsmomBacktestResult",
    "backtest_from_data_lab",
    "default_report_dir",
    "run_tsmom_backtest",
    "write_backtest_report",
]
