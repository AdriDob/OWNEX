"""F1 tests: contracts + deterministic evaluation gate (synthetic fixtures only)."""

from __future__ import annotations

import json
import math
import random
from dataclasses import replace
from typing import Any

import pytest

from core.quant.contracts import (
    ExperimentRun,
    ExperimentStatus,
    GateDecisionType,
    GateInputs,
    StrategyFamily,
    StrategySpec,
    TradeOutcome,
)
from core.quant.evaluation import (
    GateConfigError,
    build_gate_decision,
    evaluate_strategy,
    load_gate_config,
    profile_with_overrides,
    resolve_profile,
    validate_profile,
)

STEP_SECONDS = 6 * 3600
START_TS = 1_700_000_000.0
NOW = "2026-12-16T12:00:00+00:00"
REPORT_ID = "eval-test-0001"

RUN_ID = "run-001"
DATASET_ID = "btc-usdt-spot"
DATASET_HASH = "sha256:abc123"
CODE_COMMIT = "deadbeef"
PARAMS_HASH = "sha256:params"
COST_MODEL_ID = "cost-model-v1"
STRATEGY_ID = "strat-trend-1"


def _timestamps(count: int, start_index: int) -> list[float]:
    return [START_TS + (start_index + index) * STEP_SECONDS for index in range(count)]


def _gaussian_series(count: int, start_index: int, seed: int, gross_mean: float, gross_std: float, cost: float) -> tuple[TradeOutcome, ...]:
    rng = random.Random(seed)
    stamps = _timestamps(count, start_index)
    return tuple(
        TradeOutcome(timestamp=stamps[index], gross_return=round(rng.gauss(gross_mean, gross_std), 6), cost=cost)
        for index in range(count)
    )


def _constant_series(count: int, start_index: int, gross_return: float, cost: float) -> tuple[TradeOutcome, ...]:
    stamps = _timestamps(count, start_index)
    return tuple(TradeOutcome(timestamp=stamps[index], gross_return=gross_return, cost=cost) for index in range(count))


def _windows(series: tuple[TradeOutcome, ...], size: int) -> tuple[tuple[TradeOutcome, ...], ...]:
    return tuple(series[index : index + size] for index in range(0, len(series), size))


def _passing_inputs(**overrides: Any) -> GateInputs:
    train = _gaussian_series(120, 0, seed=7, gross_mean=0.012, gross_std=0.02, cost=0.002)
    oos = _gaussian_series(160, 120, seed=11, gross_mean=0.012, gross_std=0.02, cost=0.002)
    base: dict[str, Any] = {
        "strategy_id": STRATEGY_ID,
        "run_id": RUN_ID,
        "family": StrategyFamily.TREND,
        "dataset_id": DATASET_ID,
        "dataset_hash": DATASET_HASH,
        "code_commit": CODE_COMMIT,
        "parameters_hash": PARAMS_HASH,
        "cost_model_id": COST_MODEL_ID,
        "data_provenance": "exchange_ohlcv",
        "train": train,
        "oos": oos,
        "walk_forward_windows": _windows(oos, 40),
        "n_trials": 1,
        "lookahead_detected": False,
        "oos_untouched": True,
        "seed": 7,
    }
    base.update(overrides)
    return GateInputs(**base)


def _evaluate(inputs: GateInputs, **kwargs: Any) -> Any:
    kwargs.setdefault("now", NOW)
    kwargs.setdefault("report_id", REPORT_ID)
    return evaluate_strategy(inputs, **kwargs)


def _check_names(report: Any) -> set[str]:
    return {check.name for check in report.checks}


# ── Config ────────────────────────────────────────────────────────────────


def test_default_config_loads_versioned_thresholds() -> None:
    config = load_gate_config()
    assert config["gate_version"]
    assert config["config_version"]
    resolved = resolve_profile(config, StrategyFamily.TREND)
    assert resolved is not None
    profile_name, profile = resolved
    assert profile_name == "directional_liquid"
    assert profile["min_trades"] == 100
    assert profile["cost_stress_multiplier"] == 2.0
    assert profile["min_dsr"] == 0.95


def test_unapproved_families_have_no_profile() -> None:
    config = load_gate_config()
    for family in ("MARKET_MAKING", "BINARY_ARB", "STAT_ARB", "TARGET_PRICE_PROB", "RL"):
        assert resolve_profile(config, family) is None


def test_unconfigured_family_returns_needs_more_data() -> None:
    report = _evaluate(_passing_inputs(family=StrategyFamily.MARKET_MAKING))
    assert report.decision == GateDecisionType.NEEDS_MORE_DATA.value
    assert report.verdict == "FAIL"
    assert report.failed_checks == ("config.family_profile",)
    assert report.profile == ""
    assert report.checks[0].evidence_ref.startswith(f"run:{RUN_ID}#dataset:{DATASET_ID}@{DATASET_HASH}")


def test_config_errors_are_explicit(tmp_path: Any) -> None:
    with pytest.raises(GateConfigError):
        load_gate_config(tmp_path / "missing.json")
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(GateConfigError):
        load_gate_config(bad)
    with pytest.raises(GateConfigError):
        validate_profile("p", {"min_trades": 100})
    config = load_gate_config()
    with pytest.raises(GateConfigError):
        profile_with_overrides(config, "MARKET_MAKING", {"min_trades": 10})
    with pytest.raises(GateConfigError):
        profile_with_overrides(config, "TREND", {"cost_stress_multiplier": 1.0})


def test_gate_decision_enum_has_no_live_value() -> None:
    assert {member.value for member in GateDecisionType} == {"APPROVE_PAPER", "REJECT", "QUARANTINE", "NEEDS_MORE_DATA"}


# ── Passing path and determinism ──────────────────────────────────────────


def test_passing_fixture_is_approved_for_paper_only() -> None:
    report = _evaluate(_passing_inputs())
    assert report.decision == GateDecisionType.APPROVE_PAPER.value
    assert report.verdict == "PASS"
    assert report.failed_checks == ()
    assert report.blocking_issues == ()
    assert report.evidence_level == "BACKTEST"
    names = _check_names(report)
    for expected in (
        "G1.trades_total",
        "G1.coverage_days",
        "G2.sharpe_is",
        "G3.sharpe_oos",
        "G4.max_drawdown_pct",
        "G4.max_drawdown_duration",
        "G5.window_count",
        "G5.walk_forward_ratio",
        "G6.cost_stress_return",
        "G7.deflated_sharpe",
        "critic.beats_cash",
        "critic.drop_best_trades",
    ):
        assert expected in names
    for check in report.checks:
        assert check.passed is True
        assert RUN_ID in check.evidence_ref
        assert DATASET_HASH in check.evidence_ref
    assert report.metrics["n_trials"] == 1
    assert report.critic_notes
    assert any("not supplied" in note for note in report.critic_notes)

    decision = build_gate_decision(report)
    assert decision.decided_by == "gate"
    assert decision.decision == report.decision
    assert decision.strategy_id == STRATEGY_ID
    assert decision.report_id == report.report_id
    assert decision.decided_at == NOW


def test_evaluation_is_deterministic() -> None:
    inputs = _passing_inputs()
    first = _evaluate(inputs)
    second = _evaluate(inputs)
    assert first.to_dict() == second.to_dict()
    assert build_gate_decision(first).to_dict() == build_gate_decision(second).to_dict()
    json.dumps(first.to_dict())
    spec = first.to_dict()
    assert spec["report_id"] == REPORT_ID
    assert spec["gate_version"]
    assert spec["config_version"]
    assert all({"name", "metric_value", "threshold", "passed", "evidence_ref"} <= set(check) for check in spec["checks"])


# ── Individual gates ──────────────────────────────────────────────────────


def test_insufficient_sample_returns_needs_more_data() -> None:
    train = _gaussian_series(30, 0, seed=3, gross_mean=0.012, gross_std=0.02, cost=0.002)
    oos = _gaussian_series(30, 30, seed=5, gross_mean=0.012, gross_std=0.02, cost=0.002)
    inputs = _passing_inputs(train=train, oos=oos, walk_forward_windows=_windows(oos, 15))
    report = _evaluate(inputs)
    assert report.decision == GateDecisionType.NEEDS_MORE_DATA.value
    assert "G1.trades_total" in report.failed_checks
    assert "G1.coverage_days" in report.failed_checks
    assert "G5.window_count" in report.failed_checks
    assert set(report.failed_checks) <= {"G1.trades_total", "G1.coverage_days", "G5.window_count"}


def test_low_out_of_sample_sharpe_is_rejected() -> None:
    alternating = tuple(
        TradeOutcome(
            timestamp=START_TS + (120 + index) * STEP_SECONDS,
            gross_return=0.0 if index % 2 == 0 else 0.002,
            cost=0.002,
        )
        for index in range(160)
    )
    report = _evaluate(_passing_inputs(oos=alternating, walk_forward_windows=_windows(alternating, 40)))
    assert report.decision == GateDecisionType.REJECT.value
    assert "G3.sharpe_oos" in report.failed_checks


def test_excessive_drawdown_is_rejected() -> None:
    winners = _constant_series(60, 120, gross_return=0.022, cost=0.002)
    losers = _constant_series(5, 180, gross_return=-0.03, cost=0.002)
    oos = winners + losers
    windows = (oos[0:20], oos[20:40], oos[40:60], oos[60:65])
    report = _evaluate(_passing_inputs(oos=oos, walk_forward_windows=windows))
    assert report.decision == GateDecisionType.REJECT.value
    assert "G4.max_drawdown_pct" in report.failed_checks
    assert report.metrics["max_drawdown_pct"] > 8.0


def test_walk_forward_ratio_failure_is_rejected() -> None:
    positive_one = _constant_series(40, 120, gross_return=0.022, cost=0.002)
    positive_two = _constant_series(40, 200, gross_return=0.022, cost=0.002)
    loser_one = _constant_series(40, 160, gross_return=0.001, cost=0.002)
    loser_two = _constant_series(40, 240, gross_return=0.001, cost=0.002)
    oos = positive_one + loser_one + positive_two + loser_two
    windows = (positive_one, loser_one, positive_two, loser_two)
    report = _evaluate(_passing_inputs(oos=oos, walk_forward_windows=windows))
    assert report.decision == GateDecisionType.REJECT.value
    assert "G5.walk_forward_ratio" in report.failed_checks
    assert report.metrics["walk_forward_positive_ratio"] == 0.5


def test_cost_stress_failure_is_rejected() -> None:
    high = _constant_series(80, 120, gross_return=0.0045, cost=0.002)
    low = _constant_series(80, 200, gross_return=0.0025, cost=0.002)
    oos = tuple(
        TradeOutcome(
            timestamp=START_TS + (120 + index) * STEP_SECONDS,
            gross_return=(0.0045 if index % 2 == 0 else 0.0025),
            cost=0.002,
        )
        for index in range(160)
    )
    assert len(high) == len(low) == 80
    windows = _windows(oos, 40)
    report = _evaluate(_passing_inputs(oos=oos, walk_forward_windows=windows))
    assert report.metrics["oos_total_return"] > 0.0
    assert report.metrics["cost_stress_return"] < 0.0
    assert report.decision == GateDecisionType.REJECT.value
    assert "G6.cost_stress_return" in report.failed_checks
    assert "critic.cost_stress_duplicate" in report.failed_checks


def test_deflated_sharpe_accounts_for_multiple_trials() -> None:
    single = _evaluate(_passing_inputs(n_trials=1))
    many = _evaluate(_passing_inputs(n_trials=50))
    assert "G7.deflated_sharpe" not in single.failed_checks
    assert "G7.deflated_sharpe" in many.failed_checks
    assert many.decision == GateDecisionType.REJECT.value
    assert many.metrics["n_trials"] == 50
    assert many.metrics["deflated_sharpe_probability"] < single.metrics["deflated_sharpe_probability"]


# ── Adversarial critic ────────────────────────────────────────────────────


def test_critic_drop_best_trades_collapse_vetoes() -> None:
    blocks: list[tuple[TradeOutcome, ...]] = []
    for block_index in range(3):
        start = 120 + block_index * 20
        winner = (TradeOutcome(timestamp=START_TS + start * STEP_SECONDS, gross_return=0.09, cost=0.002),)
        losers = _constant_series(19, start + 1, gross_return=0.001, cost=0.002)
        blocks.append(winner + losers)
    blocks.append(_constant_series(20, 180, gross_return=0.001, cost=0.002))
    oos = tuple(trade for block in blocks for trade in block)
    config = profile_with_overrides(load_gate_config(), "TREND", {"min_dsr": 0.5})
    report = _evaluate(_passing_inputs(oos=oos, walk_forward_windows=tuple(blocks)), config=config)
    assert report.metrics["oos_total_return"] > 0.0
    assert report.metrics["critic_return_without_top_trades"] < 0.0
    assert report.decision == GateDecisionType.REJECT.value
    assert report.failed_checks == ("critic.drop_best_trades",)


def test_parameter_perturbation_collapse_vetoes() -> None:
    collapsing = _constant_series(160, 120, gross_return=0.0, cost=0.002)
    inputs = _passing_inputs(parameter_perturbations=(collapsing,))
    report = _evaluate(inputs)
    assert report.decision == GateDecisionType.REJECT.value
    assert "critic.parameter_perturbation" in report.failed_checks
    assert any("Parameter perturbation 0" in note for note in report.critic_notes)


# ── Blocking controls (fail closed) ───────────────────────────────────────


def _with_nan_gross(inputs: GateInputs) -> GateInputs:
    oos = list(inputs.oos)
    oos[5] = replace(oos[5], gross_return=math.nan)
    return replace(inputs, oos=tuple(oos))


def _with_negative_cost(inputs: GateInputs) -> GateInputs:
    oos = list(inputs.oos)
    oos[3] = replace(oos[3], cost=-0.001)
    return replace(inputs, oos=tuple(oos))


def _with_leaked_timestamp(inputs: GateInputs) -> GateInputs:
    oos = list(inputs.oos)
    oos[0] = replace(oos[0], timestamp=inputs.train[-1].timestamp)
    return replace(inputs, oos=tuple(oos))


@pytest.mark.parametrize(
    ("mutate", "expected_block"),
    [
        (lambda i: replace(i, run_id=""), "blocking.run_id"),
        (lambda i: replace(i, dataset_hash="   "), "blocking.dataset_hash"),
        (lambda i: replace(i, code_commit=""), "blocking.code_commit"),
        (lambda i: replace(i, parameters_hash=""), "blocking.parameters_hash"),
        (lambda i: replace(i, cost_model_id=""), "blocking.cost_model_id"),
        (lambda i: replace(i, data_provenance=""), "blocking.data_provenance"),
        (lambda i: replace(i, data_provenance="UNKNOWN"), "blocking.data_provenance"),
        (lambda i: replace(i, lookahead_detected=None), "blocking.lookahead"),
        (lambda i: replace(i, lookahead_detected=True), "blocking.lookahead"),
        (lambda i: replace(i, oos_untouched=None), "blocking.holdout_integrity"),
        (lambda i: replace(i, oos_untouched=False), "blocking.holdout_integrity"),
        (lambda i: replace(i, n_trials=0), "blocking.n_trials"),
        (_with_nan_gross, "blocking.finite_values"),
        (_with_negative_cost, "blocking.non_negative_costs"),
        (_with_leaked_timestamp, "blocking.temporal_split"),
    ],
)
def test_blocking_controls_quarantine_without_metric_gates(mutate: Any, expected_block: str) -> None:
    report = _evaluate(mutate(_passing_inputs()))
    assert report.decision == GateDecisionType.QUARANTINE.value
    assert report.verdict == "FAIL"
    assert expected_block in report.failed_checks
    assert report.blocking_issues
    assert all(name.startswith("blocking.") for name in _check_names(report))


# ── Contracts ─────────────────────────────────────────────────────────────


def _valid_spec() -> StrategySpec:
    return StrategySpec(
        strategy_id="spec-1",
        version="1.0.0",
        family="TREND",
        market_scope={"venue": "freqtrade", "instrument": "BTC/USDT", "timeframe": "1h"},
        hypothesis={"thesis": "momentum continues", "invalidation": "regime change"},
        data_requirements={"ohlcv": "1h", "lookback_days": 365},
        entry_exit_rules={"entry": "close > sma200", "exit": "close < sma50"},
        cost_model_id=COST_MODEL_ID,
        risk_profile_id="risk-v1",
        execution_adapter={"adapter": "freqtrade", "mode": "paper"},
        source_provenance={"author": "human", "commit": CODE_COMMIT},
        created_by="research",
    )


def test_strategy_spec_validation_and_serialization() -> None:
    spec = _valid_spec()
    assert spec.validation_errors() == []
    assert spec.to_dict()["family"] == "TREND"

    broken = replace(spec, strategy_id="", family="UNKNOWN_FAMILY", source_provenance={})
    errors = broken.validation_errors()
    assert any("strategy_id" in error for error in errors)
    assert any("family" in error for error in errors)
    assert any("source_provenance" in error for error in errors)


def _valid_run() -> ExperimentRun:
    return ExperimentRun(
        run_id=RUN_ID,
        strategy_id=STRATEGY_ID,
        strategy_version="1.0.0",
        dataset_id=DATASET_ID,
        dataset_hash=DATASET_HASH,
        code_commit=CODE_COMMIT,
        parameters={"lookback": 200},
        parameters_hash=PARAMS_HASH,
        seed=7,
        engine="freqtrade",
        engine_version="2025.1",
        timerange_start="2024-01-01",
        timerange_end="2026-01-01",
        cost_model_id=COST_MODEL_ID,
        fill_model_id="fill-v1",
        started_at="2026-12-16T10:00:00+00:00",
        finished_at="2026-12-16T10:05:00+00:00",
        status=ExperimentStatus.DONE.value,
        artifact_uri="artifacts/run-001.json",
    )


def test_experiment_run_validation_and_serialization() -> None:
    run = _valid_run()
    assert run.validation_errors() == []
    assert run.status == "DONE"
    json.dumps(run.to_dict())

    broken = replace(run, run_id="", parameters={}, status="UNKNOWN")
    errors = broken.validation_errors()
    assert any("run_id" in error for error in errors)
    assert any("parameters" in error for error in errors)
    assert any("status" in error for error in errors)


def test_trade_outcome_net_and_stressed_returns() -> None:
    trade = TradeOutcome(timestamp=START_TS, gross_return=0.012, cost=0.002)
    assert trade.net_return() == pytest.approx(0.010)
    assert trade.stressed_net_return(2.0) == pytest.approx(0.008)
