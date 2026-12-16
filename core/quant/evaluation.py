"""Independent evaluation gate for the OWNEX Income Lab (F1).

Pure, deterministic screening over already simulated trades:

* seven gates (G1..G7) from ``docs/architecture/OWNEX_INCOME_LAB_SPEC.md`` §7;
* fail-closed blocking controls (leakage, provenance, evidence identifiers,
  cost model, holdout integrity, finite data, temporal split);
* an adversarial critic that only adds findings and never edits the strategy.

The gate is simulation-only: it approves ``APPROVE_PAPER`` at most. It never
touches network, exchanges, permissions or real money. Thresholds live in the
versioned config ``config/income_lab_gates.json`` and are never hardcoded here.
"""

from __future__ import annotations

import json
import math
import os
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from statistics import NormalDist
from typing import Any
from uuid import uuid4

from core.quant.contracts import (
    EvaluationReport,
    EvidenceLevel,
    GateCheck,
    GateDecision,
    GateDecisionType,
    GateInputs,
    StrategyFamily,
    TradeOutcome,
)

GATE_CONFIG_ENV = "OWNEX_INCOME_LAB_GATE_CONFIG"
DEFAULT_CONFIG_RELATIVE_PATH = Path("config") / "income_lab_gates.json"
_REPO_ROOT = Path(__file__).resolve().parents[2]

_EULER_MASCHERONI = 0.5772156649015329
_DATA_SUFFICIENCY_CHECKS = frozenset({"G1.trades_total", "G1.coverage_days", "G5.window_count"})

_PROFILE_NUMBER_KEYS = (
    "min_trades",
    "min_coverage_days",
    "min_is_sharpe",
    "min_oos_sharpe",
    "max_drawdown_pct",
    "max_drawdown_duration_periods",
    "min_walk_forward_windows",
    "min_positive_walk_forward_ratio",
    "cost_stress_multiplier",
    "min_dsr",
    "periods_per_year",
    "critic_drop_top_trades",
)

_REQUIRED_EVIDENCE_FIELDS = (
    "run_id",
    "dataset_id",
    "dataset_hash",
    "code_commit",
    "parameters_hash",
    "cost_model_id",
)


class GateConfigError(RuntimeError):
    """Raised when the versioned gate config is missing or malformed."""


def default_gate_config_path() -> Path:
    override = os.environ.get(GATE_CONFIG_ENV, "").strip()
    if override:
        return Path(override)
    return _REPO_ROOT / DEFAULT_CONFIG_RELATIVE_PATH


def load_gate_config(path: str | Path | None = None) -> dict[str, Any]:
    config_path = Path(path) if path is not None else default_gate_config_path()
    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise GateConfigError(f"Cannot read gate config {config_path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise GateConfigError(f"Invalid JSON in gate config {config_path}: {exc}") from exc
    if not isinstance(data, dict):
        raise GateConfigError("Gate config root must be an object")
    for key in ("gate_version", "config_version", "profiles", "families"):
        if key not in data:
            raise GateConfigError(f"Gate config is missing required key '{key}'")
    if not isinstance(data["profiles"], dict) or not isinstance(data["families"], dict):
        raise GateConfigError("Gate config 'profiles' and 'families' must be objects")
    return data


def resolve_profile(config: Mapping[str, Any], family: str) -> tuple[str, dict[str, Any]] | None:
    """Return ``(profile_name, profile)`` or ``None`` if the family is not approved."""
    family_key = family.value if isinstance(family, StrategyFamily) else str(family)
    families = config.get("families", {})
    if family_key not in families:
        return None
    profile_name = families[family_key]
    if profile_name is None:
        return None
    profiles = config.get("profiles", {})
    profile = profiles.get(profile_name) if isinstance(profiles, Mapping) else None
    if not isinstance(profile, dict):
        raise GateConfigError(f"Family '{family_key}' maps to unknown profile '{profile_name}'")
    validate_profile(profile_name, profile)
    return str(profile_name), profile


def validate_profile(profile_name: str, profile: Mapping[str, Any]) -> None:
    for key in _PROFILE_NUMBER_KEYS:
        if key not in profile:
            raise GateConfigError(f"Profile '{profile_name}' is missing '{key}'")
        value = profile[key]
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise GateConfigError(f"Profile '{profile_name}.{key}' must be a number")
        if not math.isfinite(float(value)):
            raise GateConfigError(f"Profile '{profile_name}.{key}' must be finite")
    if profile["periods_per_year"] <= 0:
        raise GateConfigError(f"Profile '{profile_name}.periods_per_year' must be > 0")
    if profile["cost_stress_multiplier"] <= 1.0:
        raise GateConfigError(f"Profile '{profile_name}.cost_stress_multiplier' must be > 1.0")
    if profile["min_trades"] < 1 or profile["min_walk_forward_windows"] < 1:
        raise GateConfigError(f"Profile '{profile_name}' minimum counts must be >= 1")
    if profile["critic_drop_top_trades"] < 0:
        raise GateConfigError(f"Profile '{profile_name}.critic_drop_top_trades' must be >= 0")


# ── Pure metrics ──────────────────────────────────────────────────────────


def mean(values: Sequence[float]) -> float:
    return sum(values) / len(values)


def sample_std(values: Sequence[float]) -> float | None:
    if len(values) < 2:
        return None
    avg = mean(values)
    variance = sum((value - avg) ** 2 for value in values) / (len(values) - 1)
    if variance <= 0.0:
        return 0.0
    return math.sqrt(variance)


def total_return(returns: Sequence[float]) -> float:
    equity = 1.0
    for value in returns:
        equity *= 1.0 + value
        if equity <= 0.0:
            return -1.0
    return equity - 1.0


def sharpe_ratio(returns: Sequence[float], periods_per_year: float) -> float | None:
    if len(returns) < 2:
        return None
    std = sample_std(returns)
    if std is None or std <= 0.0:
        return None
    return (mean(returns) / std) * math.sqrt(periods_per_year)


def max_drawdown(returns: Sequence[float]) -> tuple[float, int]:
    """Return ``(max_drawdown_pct, longest_underwater_periods)`` on compounded equity."""
    equity = 1.0
    peak = 1.0
    max_dd_pct = 0.0
    underwater = 0
    longest_underwater = 0
    for value in returns:
        equity *= 1.0 + value
        if equity >= peak:
            peak = equity
            underwater = 0
        else:
            underwater += 1
            longest_underwater = max(longest_underwater, underwater)
        drawdown_pct = (peak - equity) / peak * 100.0
        max_dd_pct = max(max_dd_pct, drawdown_pct)
    return max_dd_pct, longest_underwater


def deflated_sharpe_probability(returns: Sequence[float], n_trials: int) -> float | None:
    """Deflated Sharpe probability (Bailey & Lopez de Prado) for ``n_trials``."""
    count = len(returns)
    if count < 2 or n_trials < 1:
        return None
    std = sample_std(returns)
    if std is None or std <= 0.0:
        return None
    sr = mean(returns) / std
    centered = [(value - mean(returns)) / std for value in returns]
    skew = sum(value**3 for value in centered) / count
    kurtosis = sum(value**4 for value in centered) / count
    if n_trials > 1:
        normal = NormalDist()
        z_one = normal.inv_cdf(1.0 - 1.0 / n_trials)
        z_two = normal.inv_cdf(1.0 - 1.0 / (n_trials * math.e))
        expected_max_sr = (1.0 - _EULER_MASCHERONI) * z_one + _EULER_MASCHERONI * z_two
    else:
        expected_max_sr = 0.0
    denominator = 1.0 - skew * sr + ((kurtosis - 1.0) / 4.0) * (sr**2)
    if denominator <= 0.0:
        return None
    variance = denominator / (count - 1)
    if variance <= 0.0:
        return None
    z_score = (sr - expected_max_sr) / math.sqrt(variance)
    return NormalDist().cdf(z_score)


# ── Validation helpers ────────────────────────────────────────────────────


def _is_finite_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(float(value))


def _all_trade_series(inputs: GateInputs) -> list[tuple[str, Sequence[TradeOutcome]]]:
    series: list[tuple[str, Sequence[TradeOutcome]]] = [
        ("train", inputs.train),
        ("oos", inputs.oos),
        ("walk_forward", tuple(trade for window in inputs.walk_forward_windows for trade in window)),
        ("parameter_perturbations", tuple(trade for window in inputs.parameter_perturbations for trade in window)),
    ]
    return series


def _timestamp_errors(inputs: GateInputs) -> list[str]:
    errors: list[str] = []
    train = tuple(inputs.train)
    oos = tuple(inputs.oos)
    if train and oos and max(t.timestamp for t in train) >= min(t.timestamp for t in oos):
        errors.append("train timestamps must be strictly earlier than out-of-sample timestamps")
    if any(train[i].timestamp > train[i + 1].timestamp for i in range(len(train) - 1)):
        errors.append("train timestamps must be non-decreasing")
    if any(oos[i].timestamp > oos[i + 1].timestamp for i in range(len(oos) - 1)):
        errors.append("oos timestamps must be non-decreasing")
    previous_window_max: float | None = None
    for index, window in enumerate(inputs.walk_forward_windows):
        trades = tuple(window)
        if not trades:
            errors.append(f"walk-forward window {index} is empty")
            continue
        if any(trades[i].timestamp > trades[i + 1].timestamp for i in range(len(trades) - 1)):
            errors.append(f"walk-forward window {index} timestamps must be non-decreasing")
        if train and min(t.timestamp for t in trades) < max(t.timestamp for t in train):
            errors.append(f"walk-forward window {index} starts before the end of the train partition")
        if previous_window_max is not None and min(t.timestamp for t in trades) < previous_window_max:
            errors.append(f"walk-forward window {index} overlaps or precedes window {index - 1}")
        previous_window_max = max(t.timestamp for t in trades)
    return errors


def _blocking_checks(inputs: GateInputs, evidence_ref: str) -> tuple[list[GateCheck], list[str]]:
    checks: list[GateCheck] = []
    issues: list[str] = []

    def add(name: str, passed: bool, detail: str) -> None:
        check = GateCheck(
            name=f"blocking.{name}",
            metric_value=None,
            threshold=None,
            passed=passed,
            evidence_ref=evidence_ref,
            detail=detail,
        )
        checks.append(check)
        if not passed:
            issues.append(f"blocking.{name}: {detail}")

    for field_name in _REQUIRED_EVIDENCE_FIELDS:
        value = getattr(inputs, field_name)
        present = isinstance(value, str) and bool(value.strip())
        add(field_name, present, "evidence identifier present" if present else f"{field_name} is missing")

    provenance = str(inputs.data_provenance or "").strip()
    provenance_ok = bool(provenance) and provenance.upper() != "UNKNOWN"
    add(
        "data_provenance",
        provenance_ok,
        f"declared provenance '{provenance}'" if provenance_ok else "dataset provenance is empty or UNKNOWN",
    )

    lookahead_ok = inputs.lookahead_detected is False
    if lookahead_ok:
        lookahead_detail = "leakage check ran and found no lookahead"
    elif inputs.lookahead_detected is True:
        lookahead_detail = "lookahead/leakage detected"
    else:
        lookahead_detail = "leakage check was not performed (fail closed)"
    add("lookahead", lookahead_ok, lookahead_detail)

    holdout_ok = inputs.oos_untouched is True
    holdout_detail = "holdout attested untouched" if holdout_ok else "holdout integrity not attested"
    add("holdout_integrity", holdout_ok, holdout_detail)

    n_trials_ok = isinstance(inputs.n_trials, int) and not isinstance(inputs.n_trials, bool) and inputs.n_trials >= 1
    add("n_trials", n_trials_ok, f"n_trials={inputs.n_trials!r}" if n_trials_ok else "n_trials must be an integer >= 1")

    finite_errors: list[str] = []
    cost_errors: list[str] = []
    for label, series in _all_trade_series(inputs):
        for index, trade in enumerate(series):
            if not isinstance(trade, TradeOutcome):
                finite_errors.append(f"{label}[{index}] is not a TradeOutcome")
                continue
            if not _is_finite_number(trade.timestamp):
                finite_errors.append(f"{label}[{index}].timestamp is not finite")
            if not _is_finite_number(trade.gross_return):
                finite_errors.append(f"{label}[{index}].gross_return is not finite")
            if not _is_finite_number(trade.cost):
                finite_errors.append(f"{label}[{index}].cost is not finite")
            elif trade.cost < 0.0:
                cost_errors.append(f"{label}[{index}].cost is negative ({trade.cost})")
    add("finite_values", not finite_errors, "; ".join(finite_errors[:5]) if finite_errors else "all trade values are finite")
    add("non_negative_costs", not cost_errors, "; ".join(cost_errors[:5]) if cost_errors else "all costs are >= 0")

    presence_errors: list[str] = []
    if not inputs.train:
        presence_errors.append("train series is empty")
    if not inputs.oos:
        presence_errors.append("oos series is empty")
    if not inputs.walk_forward_windows:
        presence_errors.append("walk_forward_windows is empty")
    add("trade_series_present", not presence_errors, "; ".join(presence_errors) if presence_errors else "train, oos and windows present")

    time_errors = _timestamp_errors(inputs)
    add("temporal_split", not time_errors, "; ".join(time_errors[:5]) if time_errors else "train precedes oos; windows ordered")

    return checks, issues


# ── Gates and critic ──────────────────────────────────────────────────────


def _gate_checks(
    inputs: GateInputs,
    profile: Mapping[str, Any],
    evidence_ref: str,
) -> tuple[list[GateCheck], dict[str, Any], list[str]]:
    checks: list[GateCheck] = []
    metrics: dict[str, Any] = {}
    notes: list[str] = []

    train = tuple(inputs.train)
    oos = tuple(inputs.oos)
    train_net = [trade.net_return() for trade in train]
    oos_net = [trade.net_return() for trade in oos]
    periods_per_year = float(profile["periods_per_year"])
    stress_multiplier = float(profile["cost_stress_multiplier"])

    def add(name: str, metric_value: float | None, threshold: float | None, passed: bool, detail: str) -> None:
        checks.append(
            GateCheck(
                name=name,
                metric_value=metric_value,
                threshold=threshold,
                passed=passed,
                evidence_ref=evidence_ref,
                detail=detail,
            )
        )

    # G1 — sample size and temporal coverage.
    trades_total = len(train) + len(oos)
    min_trades = float(profile["min_trades"])
    metrics["trades_total"] = trades_total
    add(
        "G1.trades_total",
        float(trades_total),
        min_trades,
        trades_total >= min_trades,
        f"{trades_total} trades (minimum {profile['min_trades']})",
    )
    all_ts = [trade.timestamp for trade in (*train, *oos)]
    coverage_days = (max(all_ts) - min(all_ts)) / 86400.0
    min_coverage_days = float(profile["min_coverage_days"])
    metrics["coverage_days"] = round(coverage_days, 4)
    add(
        "G1.coverage_days",
        round(coverage_days, 4),
        min_coverage_days,
        coverage_days >= min_coverage_days,
        f"{coverage_days:.2f} days covered (minimum {profile['min_coverage_days']})",
    )

    # G2 — in-sample Sharpe.
    sharpe_is = sharpe_ratio(train_net, periods_per_year)
    min_is_sharpe = float(profile["min_is_sharpe"])
    metrics["sharpe_is"] = None if sharpe_is is None else round(sharpe_is, 4)
    add(
        "G2.sharpe_is",
        metrics["sharpe_is"],
        min_is_sharpe,
        sharpe_is is not None and sharpe_is >= min_is_sharpe,
        f"IS Sharpe {metrics['sharpe_is']} (minimum {profile['min_is_sharpe']})"
        if sharpe_is is not None
        else "IS Sharpe not computable (zero volatility or too few observations)",
    )

    # G3 — out-of-sample Sharpe.
    sharpe_oos = sharpe_ratio(oos_net, periods_per_year)
    min_oos_sharpe = float(profile["min_oos_sharpe"])
    metrics["sharpe_oos"] = None if sharpe_oos is None else round(sharpe_oos, 4)
    add(
        "G3.sharpe_oos",
        metrics["sharpe_oos"],
        min_oos_sharpe,
        sharpe_oos is not None and sharpe_oos >= min_oos_sharpe,
        f"OOS Sharpe {metrics['sharpe_oos']} (minimum {profile['min_oos_sharpe']})"
        if sharpe_oos is not None
        else "OOS Sharpe not computable (zero volatility or too few observations)",
    )

    # G4 — max drawdown and underwater duration.
    dd_pct, dd_duration = max_drawdown(oos_net)
    max_dd_limit = float(profile["max_drawdown_pct"])
    max_dd_duration_limit = float(profile["max_drawdown_duration_periods"])
    metrics["max_drawdown_pct"] = round(dd_pct, 4)
    metrics["max_drawdown_duration"] = dd_duration
    add(
        "G4.max_drawdown_pct",
        round(dd_pct, 4),
        max_dd_limit,
        dd_pct <= max_dd_limit,
        f"OOS max drawdown {dd_pct:.2f}% (limit {profile['max_drawdown_pct']}%)",
    )
    add(
        "G4.max_drawdown_duration",
        float(dd_duration),
        max_dd_duration_limit,
        dd_duration <= max_dd_duration_limit,
        f"longest underwater stretch {dd_duration} periods (limit {profile['max_drawdown_duration_periods']})",
    )

    # G5 — walk-forward windows.
    windows = tuple(tuple(window) for window in inputs.walk_forward_windows)
    window_returns = [total_return([trade.net_return() for trade in window]) for window in windows]
    positive_windows = sum(1 for value in window_returns if value > 0.0)
    window_count = len(windows)
    min_windows = float(profile["min_walk_forward_windows"])
    metrics["walk_forward_windows"] = window_count
    add(
        "G5.window_count",
        float(window_count),
        min_windows,
        window_count >= min_windows,
        f"{window_count} walk-forward windows (minimum {profile['min_walk_forward_windows']})",
    )
    wf_ratio = positive_windows / window_count if window_count else 0.0
    min_wf_ratio = float(profile["min_positive_walk_forward_ratio"])
    metrics["walk_forward_positive_ratio"] = round(wf_ratio, 4)
    add(
        "G5.walk_forward_ratio",
        round(wf_ratio, 4),
        min_wf_ratio,
        wf_ratio >= min_wf_ratio,
        f"{positive_windows}/{window_count} positive windows (minimum ratio {profile['min_positive_walk_forward_ratio']})",
    )

    # G6 — stressed costs.
    stressed_net = [trade.stressed_net_return(stress_multiplier) for trade in oos]
    stressed_return = total_return(stressed_net)
    metrics["cost_stress_return"] = round(stressed_return, 6)
    metrics["cost_stress_multiplier"] = stress_multiplier
    add(
        "G6.cost_stress_return",
        round(stressed_return, 6),
        0.0,
        stressed_return > 0.0,
        f"OOS net return with costs x{stress_multiplier} is {stressed_return:.4%} (must stay > 0)",
    )

    # G7 — deflated Sharpe against the declared number of trials.
    dsr = deflated_sharpe_probability(oos_net, inputs.n_trials)
    min_dsr = float(profile["min_dsr"])
    metrics["deflated_sharpe_probability"] = None if dsr is None else round(dsr, 6)
    metrics["n_trials"] = inputs.n_trials
    add(
        "G7.deflated_sharpe",
        metrics["deflated_sharpe_probability"],
        min_dsr,
        dsr is not None and dsr >= min_dsr,
        f"deflated Sharpe probability {metrics['deflated_sharpe_probability']} with n_trials={inputs.n_trials} (minimum {profile['min_dsr']})"
        if dsr is not None
        else "deflated Sharpe not computable (zero volatility, degenerate moments or too few observations)",
    )

    # Adversarial critic: findings only, never edits the strategy.
    unstressed_return = total_return(oos_net)
    metrics["oos_total_return"] = round(unstressed_return, 6)
    add(
        "critic.beats_cash",
        round(unstressed_return, 6),
        0.0,
        unstressed_return > 0.0,
        f"OOS net total return {unstressed_return:.4%} (must beat cash: > 0)",
    )
    add(
        "critic.cost_stress_duplicate",
        round(stressed_return, 6),
        0.0,
        stressed_return > 0.0,
        f"OOS net return with duplicated costs x{stress_multiplier} is {stressed_return:.4%}",
    )

    drop_count = int(profile["critic_drop_top_trades"])
    if drop_count > 0 and drop_count < len(oos_net):
        ranked = sorted(oos_net, reverse=True)
        remaining = ranked[drop_count:]
        remaining_return = total_return(remaining)
        metrics["critic_return_without_top_trades"] = round(remaining_return, 6)
        add(
            "critic.drop_best_trades",
            round(remaining_return, 6),
            0.0,
            remaining_return > 0.0,
            f"OOS net return without the top {drop_count} trades is {remaining_return:.4%} (must stay > 0)",
        )
        notes.append(f"Critic removed the top {drop_count} OOS trades: remaining net return {remaining_return:.4%}")
    else:
        notes.append(f"Critic could not drop top trades (drop_count={drop_count}, oos_trades={len(oos_net)})")
        add(
            "critic.drop_best_trades",
            None,
            None,
            False,
            f"cannot drop {drop_count} top trades from {len(oos_net)} OOS trades",
        )

    if inputs.parameter_perturbations:
        worst_return: float | None = None
        for index, series in enumerate(inputs.parameter_perturbations):
            stressed = [trade.stressed_net_return(stress_multiplier) for trade in series]
            series_return = total_return(stressed)
            worst_return = series_return if worst_return is None else min(worst_return, series_return)
            notes.append(f"Parameter perturbation {index}: stressed net return {series_return:.4%}")
        metrics["critic_worst_perturbation_return"] = None if worst_return is None else round(worst_return, 6)
        add(
            "critic.parameter_perturbation",
            metrics["critic_worst_perturbation_return"],
            0.0,
            worst_return is not None and worst_return > 0.0,
            f"worst perturbed replay net return {worst_return:.4%} (must stay > 0)" if worst_return is not None else "no usable perturbations",
        )
    else:
        notes.append("Parameter perturbation replays not supplied: F3 Strategy adapters must run them for every candidate")

    notes.append(f"Unstressed OOS net total return {unstressed_return:.4%}; stressed (x{stress_multiplier}) {stressed_return:.4%}")
    return checks, metrics, notes


# ── Public API ────────────────────────────────────────────────────────────


def _evidence_ref(inputs: GateInputs) -> str:
    return f"run:{inputs.run_id}#dataset:{inputs.dataset_id}@{inputs.dataset_hash}#commit:{inputs.code_commit}"


def _finalize(
    *,
    report_id: str,
    inputs: GateInputs,
    config: Mapping[str, Any],
    profile_name: str,
    checks: list[GateCheck],
    blocking_issues: list[str],
    critic_notes: list[str],
    metrics: Mapping[str, Any],
    evaluated_at: str,
    forced_decision: GateDecisionType | None = None,
) -> EvaluationReport:
    failed_checks = tuple(check.name for check in checks if not check.passed)
    if forced_decision is not None:
        decision = forced_decision
    elif blocking_issues:
        decision = GateDecisionType.QUARANTINE
    elif not failed_checks:
        decision = GateDecisionType.APPROVE_PAPER
    elif set(failed_checks) <= _DATA_SUFFICIENCY_CHECKS:
        decision = GateDecisionType.NEEDS_MORE_DATA
    else:
        decision = GateDecisionType.REJECT

    verdict = "PASS" if decision is GateDecisionType.APPROVE_PAPER else "FAIL"
    reasons: list[str] = []
    if blocking_issues:
        reasons.extend(blocking_issues)
    for check in checks:
        if not check.passed:
            reasons.append(f"{check.name}: {check.detail}")
    if not reasons:
        reasons.append("All gates and blocking controls passed; technical approval for paper trading only (not LIVE)")

    return EvaluationReport(
        report_id=report_id,
        run_id=inputs.run_id,
        strategy_id=inputs.strategy_id,
        dataset_hash=inputs.dataset_hash,
        gate_version=str(config["gate_version"]),
        config_version=str(config["config_version"]),
        profile=profile_name,
        evidence_level=EvidenceLevel.BACKTEST.value,
        verdict=verdict,
        decision=decision.value,
        checks=tuple(checks),
        failed_checks=failed_checks,
        blocking_issues=tuple(blocking_issues),
        critic_notes=tuple(critic_notes),
        reasons=tuple(reasons),
        metrics=dict(metrics),
        evaluated_at=evaluated_at,
    )


def evaluate_strategy(
    inputs: GateInputs,
    *,
    config: Mapping[str, Any] | None = None,
    config_path: str | Path | None = None,
    now: str | None = None,
    report_id: str | None = None,
) -> EvaluationReport:
    """Run blocking controls, gates G1..G7 and the adversarial critic."""
    loaded_config: Mapping[str, Any] = config if config is not None else load_gate_config(config_path)
    evaluated_at = now if now is not None else datetime.now(UTC).isoformat()
    report_id_value = report_id if report_id is not None else f"eval-{uuid4().hex}"
    evidence_ref = _evidence_ref(inputs)
    family_key = inputs.family_key()

    resolved = resolve_profile(loaded_config, family_key)
    if resolved is None:
        check = GateCheck(
            name="config.family_profile",
            metric_value=None,
            threshold=None,
            passed=False,
            evidence_ref=evidence_ref,
            detail=f"No approved gate profile for family '{family_key}'; thresholds are per family and never reused by default",
        )
        return _finalize(
            report_id=report_id_value,
            inputs=inputs,
            config=loaded_config,
            profile_name="",
            checks=[check],
            blocking_issues=[],
            critic_notes=[],
            metrics={},
            evaluated_at=evaluated_at,
            forced_decision=GateDecisionType.NEEDS_MORE_DATA,
        )

    profile_name, profile = resolved
    blocking_checks, blocking_issues = _blocking_checks(inputs, evidence_ref)
    if blocking_issues:
        return _finalize(
            report_id=report_id_value,
            inputs=inputs,
            config=loaded_config,
            profile_name=profile_name,
            checks=blocking_checks,
            blocking_issues=blocking_issues,
            critic_notes=[],
            metrics={},
            evaluated_at=evaluated_at,
            forced_decision=GateDecisionType.QUARANTINE,
        )

    gate_checks, metrics, critic_notes = _gate_checks(inputs, profile, evidence_ref)
    return _finalize(
        report_id=report_id_value,
        inputs=inputs,
        config=loaded_config,
        profile_name=profile_name,
        checks=blocking_checks + gate_checks,
        blocking_issues=[],
        critic_notes=critic_notes,
        metrics=metrics,
        evaluated_at=evaluated_at,
    )


def build_gate_decision(report: EvaluationReport, *, decided_at: str | None = None) -> GateDecision:
    """Technical decision derived from a report. It never grants LIVE permission."""
    return GateDecision(
        strategy_id=report.strategy_id,
        report_id=report.report_id,
        decision=report.decision,
        failed_checks=report.failed_checks,
        blocking_issues=report.blocking_issues,
        reasons=report.reasons,
        gate_version=report.gate_version,
        decided_at=decided_at if decided_at is not None else report.evaluated_at,
        decided_by="gate",
    )


def profile_with_overrides(
    config: Mapping[str, Any],
    family: str,
    overrides: Mapping[str, Any],
) -> dict[str, Any]:
    """Return a copy of ``config`` with one family profile tweaked (tests/calibration)."""
    resolved = resolve_profile(config, family)
    if resolved is None:
        raise GateConfigError(f"Family '{family}' has no approved profile to override")
    profile_name, _ = resolved
    copy = json.loads(json.dumps(config))
    copy["profiles"][profile_name] = {**copy["profiles"][profile_name], **dict(overrides)}
    validate_profile(profile_name, copy["profiles"][profile_name])
    return copy


__all__ = [
    "GATE_CONFIG_ENV",
    "GateConfigError",
    "build_gate_decision",
    "default_gate_config_path",
    "deflated_sharpe_probability",
    "evaluate_strategy",
    "load_gate_config",
    "max_drawdown",
    "mean",
    "profile_with_overrides",
    "resolve_profile",
    "sample_std",
    "sharpe_ratio",
    "total_return",
    "validate_profile",
]
