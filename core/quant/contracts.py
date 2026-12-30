"""Data contracts for the OWNEX Income Lab (F1, ``core/quant`` namespace).

These contracts follow ``docs/architecture/OWNEX_INCOME_LAB_SPEC.md`` section 5.
They are pure data holders: no I/O, no network, no order execution and no
persistence. Values are declared, never inferred; simulated results carry an
explicit evidence level and can never be presented as collected income.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any


class StrategyFamily(StrEnum):
    FREQAI = "FREQAI"
    TREND = "TREND"
    MEAN_REVERSION = "MEAN_REVERSION"
    STAT_ARB = "STAT_ARB"
    MARKET_MAKING = "MARKET_MAKING"
    BINARY_ARB = "BINARY_ARB"
    TARGET_PRICE_PROB = "TARGET_PRICE_PROB"
    RL = "RL"


class EvidenceLevel(StrEnum):
    RESEARCH = "RESEARCH"
    BACKTEST = "BACKTEST"
    PAPER = "PAPER"
    LIVE_UNRECONCILED = "LIVE_UNRECONCILED"
    REALIZED_RECONCILED = "REALIZED_RECONCILED"
    CASH_RECEIVED = "CASH_RECEIVED"


class ExperimentStatus(StrEnum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    DONE = "DONE"
    FAILED = "FAILED"


class GateDecisionType(StrEnum):
    APPROVE_PAPER = "APPROVE_PAPER"
    REJECT = "REJECT"
    QUARANTINE = "QUARANTINE"
    NEEDS_MORE_DATA = "NEEDS_MORE_DATA"


_REQUIRED_SPEC_TEXT = (
    "strategy_id",
    "version",
    "cost_model_id",
    "risk_profile_id",
    "created_by",
)

_REQUIRED_RUN_TEXT = (
    "run_id",
    "strategy_id",
    "strategy_version",
    "dataset_id",
    "dataset_hash",
    "code_commit",
    "engine",
    "engine_version",
    "cost_model_id",
    "fill_model_id",
    "timerange_start",
    "timerange_end",
    "started_at",
)


def _text_errors(record: str, values: Mapping[str, Any], keys: tuple[str, ...]) -> list[str]:
    errors: list[str] = []
    for key in keys:
        value = values.get(key)
        if not isinstance(value, str) or not value.strip():
            errors.append(f"{record}.{key} is required and must be a non-empty string")
    return errors


@dataclass(frozen=True)
class TradeOutcome:
    """One closed trade of a simulated experiment.

    ``gross_return`` and ``cost`` are fractional returns of the traded capital
    (for example ``0.01`` = 1 %). ``cost`` covers fees, spread, slippage and
    impact already modeled by the experiment; it is never negative.
    ``timestamp`` is epoch seconds in UTC and is used to verify temporal
    separation between train and out-of-sample data.
    """

    timestamp: float
    gross_return: float
    cost: float

    def net_return(self) -> float:
        return self.gross_return - self.cost

    def stressed_net_return(self, cost_multiplier: float) -> float:
        return self.gross_return - (self.cost * cost_multiplier)


@dataclass(frozen=True)
class StrategySpec:
    strategy_id: str
    version: str
    family: str
    market_scope: Mapping[str, Any]
    hypothesis: Mapping[str, Any] | str
    data_requirements: Mapping[str, Any]
    entry_exit_rules: Mapping[str, Any] | str
    cost_model_id: str
    risk_profile_id: str
    execution_adapter: Mapping[str, Any] | str
    source_provenance: Mapping[str, Any]
    created_by: str

    def validation_errors(self) -> list[str]:
        raw: dict[str, Any] = {
            "strategy_id": self.strategy_id,
            "version": self.version,
            "cost_model_id": self.cost_model_id,
            "risk_profile_id": self.risk_profile_id,
            "created_by": self.created_by,
        }
        errors = _text_errors("StrategySpec", raw, _REQUIRED_SPEC_TEXT)
        if not self.execution_adapter:
            errors.append("StrategySpec.execution_adapter must not be empty")
        valid_families = {member.value for member in StrategyFamily}
        if self.family not in valid_families:
            errors.append(f"StrategySpec.family must be one of {sorted(valid_families)}")
        if not self.market_scope:
            errors.append("StrategySpec.market_scope must not be empty")
        if not self.hypothesis:
            errors.append("StrategySpec.hypothesis must not be empty")
        if not self.data_requirements:
            errors.append("StrategySpec.data_requirements must not be empty")
        if not self.entry_exit_rules:
            errors.append("StrategySpec.entry_exit_rules must not be empty")
        if not self.source_provenance:
            errors.append("StrategySpec.source_provenance must not be empty")
        return errors

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ExperimentRun:
    """One immutable simulation run. Changing inputs creates a new ``run_id``."""

    run_id: str
    strategy_id: str
    strategy_version: str
    dataset_id: str
    dataset_hash: str
    code_commit: str
    parameters: Mapping[str, Any]
    parameters_hash: str
    seed: int | None
    engine: str
    engine_version: str
    timerange_start: str
    timerange_end: str
    cost_model_id: str
    fill_model_id: str
    started_at: str
    finished_at: str | None = None
    status: str = ExperimentStatus.QUEUED.value
    artifact_uri: str = ""
    logs_uri: str = ""

    def validation_errors(self) -> list[str]:
        raw: dict[str, Any] = {
            "run_id": self.run_id,
            "strategy_id": self.strategy_id,
            "strategy_version": self.strategy_version,
            "dataset_id": self.dataset_id,
            "dataset_hash": self.dataset_hash,
            "code_commit": self.code_commit,
            "engine": self.engine,
            "engine_version": self.engine_version,
            "cost_model_id": self.cost_model_id,
            "fill_model_id": self.fill_model_id,
            "timerange_start": self.timerange_start,
            "timerange_end": self.timerange_end,
            "started_at": self.started_at,
        }
        errors = _text_errors("ExperimentRun", raw, _REQUIRED_RUN_TEXT)
        if not self.parameters:
            errors.append("ExperimentRun.parameters must not be empty")
        if not self.parameters_hash.strip():
            errors.append("ExperimentRun.parameters_hash is required and must be a non-empty string")
        valid_status = {member.value for member in ExperimentStatus}
        if self.status not in valid_status:
            errors.append(f"ExperimentRun.status must be one of {sorted(valid_status)}")
        return errors

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class GateInputs:
    """Everything the F1 evaluation gate consumes, and nothing else.

    Integrity attestations default to "not verified" (``None``) so the gate
    fails closed unless the caller explicitly attests them:

    * ``lookahead_detected``: ``False`` only when a leakage check actually ran.
    * ``oos_untouched``: ``True`` only when the holdout was never used to tune.
    * ``data_provenance``: origin label of the dataset; empty/``UNKNOWN`` blocks.
    """

    strategy_id: str
    run_id: str
    family: str
    dataset_id: str
    dataset_hash: str
    code_commit: str
    parameters_hash: str
    cost_model_id: str
    data_provenance: str
    train: tuple[TradeOutcome, ...]
    oos: tuple[TradeOutcome, ...]
    walk_forward_windows: tuple[tuple[TradeOutcome, ...], ...]
    n_trials: int
    lookahead_detected: bool | None = None
    oos_untouched: bool | None = None
    parameter_perturbations: tuple[tuple[TradeOutcome, ...], ...] = ()
    seed: int | None = None

    def family_key(self) -> str:
        if isinstance(self.family, StrategyFamily):
            return self.family.value
        return str(self.family)


@dataclass(frozen=True)
class GateCheck:
    name: str
    metric_value: float | None
    threshold: float | None
    passed: bool
    evidence_ref: str
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class EvaluationReport:
    report_id: str
    run_id: str
    strategy_id: str
    dataset_hash: str
    gate_version: str
    config_version: str
    profile: str
    evidence_level: str
    verdict: str
    decision: str
    checks: tuple[GateCheck, ...]
    failed_checks: tuple[str, ...]
    blocking_issues: tuple[str, ...]
    critic_notes: tuple[str, ...]
    reasons: tuple[str, ...]
    metrics: Mapping[str, Any]
    evaluated_at: str
    evaluator: str = "evaluation_gate"
    extra: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["checks"] = [check.to_dict() for check in self.checks]
        return data


@dataclass(frozen=True)
class GateDecision:
    strategy_id: str
    report_id: str
    decision: str
    failed_checks: tuple[str, ...]
    blocking_issues: tuple[str, ...]
    reasons: tuple[str, ...]
    gate_version: str
    decided_at: str
    decided_by: str = "gate"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
