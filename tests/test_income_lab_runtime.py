"""F4 core tests: CapitalPolicy + persistent supervised LabRun runtime (synthetic only)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest

from core.quant.capital import CapitalPolicy, CapitalScope
from core.quant.runtime import (
    AutonomyMode,
    ConfirmationRequiredError,
    InvalidPolicyError,
    InvalidTransitionError,
    LabAction,
    LabRunState,
    LabRuntime,
    LeaseDeniedError,
    OperationConflictError,
    ResourceLimits,
)


class FakeClock:
    def __init__(self, start: float = 1_800_000_000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> float:
        self.now += seconds
        return self.now


def _policy(**overrides: Any) -> CapitalPolicy:
    values: dict[str, Any] = {
        "policy_id": "cap-001",
        "version": "1.0.0",
        "budget_amount": Decimal("100.00"),
        "budget_currency": "USDT",
        "scope": CapitalScope.PAPER.value,
        "source_type": "virtual",
        "limits_version": "limits-v1",
        "max_per_strategy": Decimal("25.00"),
        "max_open_exposure": Decimal("50.00"),
        "daily_loss_limit": Decimal("5.00"),
        "weekly_loss_limit": Decimal("10.00"),
        "max_drawdown_fraction": Decimal("0.10"),
        "venue_constraints_snapshot": {"venue": "binance", "min_notional": "10.00", "fee_pct": "0.001"},
        "created_by": "adrie",
        "approved_at": "2026-12-16T12:00:00+00:00",
    }
    values.update(overrides)
    return CapitalPolicy(**values)


def _runtime(tmp_path: Any) -> tuple[LabRuntime, FakeClock]:
    clock = FakeClock()
    return LabRuntime(tmp_path / "income_lab.db", clock=clock), clock


def _start(runtime: LabRuntime, *, run_id: str = "lab-001", operation_id: str = "op-start-1", **overrides: Any) -> Any:
    kwargs: dict[str, Any] = {
        "run_id": run_id,
        "operation_id": operation_id,
        "capital_policy": _policy(),
        "market_scope": {"venues": ["binance"], "instruments": ["BTC/USDT"], "timeframe": "1h"},
        "created_by": "adrie",
    }
    kwargs.update(overrides)
    return runtime.start(**kwargs)


# ── CapitalPolicy ──────────────────────────────────────────────────────────


@pytest.mark.parametrize("budget", ["10", "25", "100", "500", "1000", "250000"])
def test_capital_policy_has_no_fixed_budget_limit(budget: str) -> None:
    policy = _policy(budget_amount=Decimal(budget), max_per_strategy=Decimal("5"), max_open_exposure=Decimal("10"))
    assert policy.validation_errors() == []


def test_capital_policy_rejects_floats_and_non_positive_amounts() -> None:
    errors = _policy(budget_amount=25.0).validation_errors()  # type: ignore[arg-type]
    assert any("budget_amount" in error for error in errors)
    errors = _policy(budget_amount=Decimal("-1")).validation_errors()
    assert any("budget_amount" in error for error in errors)
    errors = _policy(max_drawdown_fraction=Decimal("0")).validation_errors()
    assert any("max_drawdown_fraction" in error for error in errors)


def test_capital_policy_requires_currency_scope_source_and_approval() -> None:
    errors = _policy(
        budget_currency="",
        scope="LIVE",
        source_type="",
        approved_at="",
        venue_constraints_snapshot={},
    ).validation_errors()
    joined = " ".join(errors)
    assert "budget_currency" in joined
    assert "scope" in joined
    assert "source_type" in joined
    assert "approved_at" in joined
    assert "venue_constraints_snapshot" in joined


def test_capital_policy_enforces_allocations_and_reserve() -> None:
    ok = _policy(
        reserved_amount=Decimal("10.00"),
        allocations={"strat-a": Decimal("20.00"), "strat-b": Decimal("25.00")},
    )
    assert ok.validation_errors() == []
    assert ok.allocated_amount == Decimal("45.00")
    assert ok.available_amount == Decimal("45.00")

    over_budget = _policy(
        reserved_amount=Decimal("10.00"),
        allocations={"strat-a": Decimal("25.00"), "strat-b": Decimal("25.00"), "strat-c": Decimal("25.00"), "strat-d": Decimal("25.00")},
    )
    assert any("exceed budget_amount" in error for error in over_budget.validation_errors())

    over_ceiling = _policy(allocations={"strat-a": Decimal("30.00")})
    assert any("max_per_strategy" in error for error in over_ceiling.validation_errors())

    non_positive = _policy(allocations={"strat-a": Decimal("0")})
    assert any("greater than zero" in error for error in non_positive.validation_errors())


def test_capital_policy_roundtrip_keeps_exact_decimals() -> None:
    policy = _policy(
        budget_amount=Decimal("1000.50"),
        reserved_amount=Decimal("0.25"),
        allocations={"strat-a": Decimal("10.10"), "strat-b": Decimal("20.20")},
    )
    restored = CapitalPolicy.from_dict(policy.to_dict())
    assert restored == policy
    assert restored.budget_amount == Decimal("1000.50")
    with pytest.raises(ValueError):
        CapitalPolicy.from_dict({**policy.to_dict(), "budget_amount": 1000.5})


# ── LabRun lifecycle ───────────────────────────────────────────────────────


def test_start_persists_run_across_restart(tmp_path: Any) -> None:
    runtime, _ = _runtime(tmp_path)
    run = _start(runtime)
    assert run.state == LabRunState.STARTING.value
    assert run.capital_policy == _policy()

    restarted = LabRuntime(tmp_path / "income_lab.db", clock=FakeClock())
    stored = restarted.get("lab-001")
    assert stored is not None
    assert stored.run_id == "lab-001"
    assert stored.state == LabRunState.STARTING.value
    assert stored.capital_policy.budget_amount == Decimal("100.00")


def test_start_rejects_invalid_policy_and_creates_no_run(tmp_path: Any) -> None:
    runtime, _ = _runtime(tmp_path)
    with pytest.raises(InvalidPolicyError):
        _start(runtime, capital_policy=_policy(budget_amount=Decimal("0")))
    assert runtime.get("lab-001") is None

    with pytest.raises(InvalidPolicyError):
        _start(runtime, autonomy_mode="AUTONOMOUS")
    assert runtime.get("lab-001") is None

    with pytest.raises(InvalidPolicyError):
        _start(runtime, resource_limits=ResourceLimits(max_workers=0))
    assert runtime.get("lab-001") is None


def test_start_is_idempotent_and_never_duplicates_run(tmp_path: Any) -> None:
    runtime, _ = _runtime(tmp_path)
    first = _start(runtime)
    replay = _start(runtime)
    assert replay == first
    again = _start(runtime, operation_id="op-start-2")
    assert again == first
    with pytest.raises(OperationConflictError):
        runtime.pause("lab-001", "op-start-1")


def test_start_rejects_restarting_terminal_run(tmp_path: Any) -> None:
    runtime, _ = _runtime(tmp_path)
    _start(runtime)
    runtime.stop("lab-001", "op-stop-1", reason="user requested stop")
    with pytest.raises(InvalidTransitionError):
        _start(runtime, operation_id="op-start-2")


def test_acquire_lease_activates_run_and_blocks_second_worker(tmp_path: Any) -> None:
    runtime, clock = _runtime(tmp_path)
    _start(runtime)
    active = runtime.acquire_lease("lab-001", "worker-1")
    assert active.state == LabRunState.ACTIVE.value
    assert active.worker_id == "worker-1"
    assert active.last_heartbeat is not None
    assert active.lease_expires_at is not None

    with pytest.raises(LeaseDeniedError):
        runtime.acquire_lease("lab-001", "worker-2")

    renewed = runtime.acquire_lease("lab-001", "worker-1")
    assert renewed.state == LabRunState.ACTIVE.value

    clock.advance(200)
    with pytest.raises(LeaseDeniedError):
        runtime.acquire_lease("lab-001", "worker-1")
    with pytest.raises(LeaseDeniedError):
        runtime.acquire_lease("lab-001", "worker-2")


def test_heartbeat_requires_live_lease_and_saves_checkpoint(tmp_path: Any) -> None:
    runtime, clock = _runtime(tmp_path)
    _start(runtime)
    with pytest.raises(InvalidTransitionError):
        runtime.heartbeat("lab-001", "worker-1")
    runtime.acquire_lease("lab-001", "worker-1")

    beat = runtime.heartbeat(
        "lab-001",
        "worker-1",
        checkpoint={"stage": "evaluating", "cursor": 3},
        next_cycle_at="2026-12-16T13:00:00+00:00",
    )
    assert beat.checkpoint == {"stage": "evaluating", "cursor": 3}
    assert beat.next_cycle_at == "2026-12-16T13:00:00+00:00"

    with pytest.raises(LeaseDeniedError):
        runtime.heartbeat("lab-001", "worker-2")

    clock.advance(100)
    with pytest.raises(LeaseDeniedError):
        runtime.heartbeat("lab-001", "worker-1")


def test_pause_is_idempotent_and_suspends_next_cycle(tmp_path: Any) -> None:
    runtime, _ = _runtime(tmp_path)
    _start(runtime)
    runtime.acquire_lease("lab-001", "worker-1")
    runtime.heartbeat("lab-001", "worker-1", next_cycle_at="2026-12-16T13:00:00+00:00")

    paused = runtime.pause("lab-001", "op-pause-1")
    assert paused.state == LabRunState.PAUSED.value
    assert paused.next_cycle_at is None
    assert runtime.pause("lab-001", "op-pause-1") == paused
    assert runtime.pause("lab-001", "op-pause-2").state == LabRunState.PAUSED.value

    with pytest.raises(LeaseDeniedError):
        runtime.acquire_lease("lab-001", "worker-2")


def test_resume_uses_live_lease_or_waits_for_worker(tmp_path: Any) -> None:
    runtime, clock = _runtime(tmp_path)
    _start(runtime)
    runtime.acquire_lease("lab-001", "worker-1")
    runtime.pause("lab-001", "op-pause-1")

    resumed = runtime.resume("lab-001", "op-resume-1")
    assert resumed.state == LabRunState.ACTIVE.value

    runtime.pause("lab-001", "op-pause-2")
    clock.advance(120)
    resumed = runtime.resume("lab-001", "op-resume-2")
    assert resumed.state == LabRunState.STARTING.value
    assert resumed.worker_id is None
    assert resumed.lease_expires_at is None
    assert runtime.acquire_lease("lab-001", "worker-2").state == LabRunState.ACTIVE.value


def test_resume_revalidates_policy_and_keeps_paused_on_error(tmp_path: Any) -> None:
    runtime, _ = _runtime(tmp_path)
    _start(runtime)
    runtime.pause("lab-001", "op-pause-1")
    corrupt = _policy(budget_amount=Decimal("0"))
    conn_runtime = LabRuntime(tmp_path / "income_lab.db")
    with conn_runtime._tx() as conn:  # noqa: SLF001 — seed a corrupted stored policy
        run = conn_runtime._require_run(conn, "lab-001")  # noqa: SLF001
        conn_runtime._save_run(conn, type(run)(**{**run.__dict__, "capital_policy": corrupt}))  # noqa: SLF001

    with pytest.raises(InvalidPolicyError):
        runtime.resume("lab-001", "op-resume-1")
    stored = runtime.get("lab-001")
    assert stored is not None
    assert stored.state == LabRunState.PAUSED.value


def test_resume_rejects_stopped_run(tmp_path: Any) -> None:
    runtime, _ = _runtime(tmp_path)
    _start(runtime)
    runtime.stop("lab-001", "op-stop-1", reason="done")
    with pytest.raises(InvalidTransitionError):
        runtime.resume("lab-001", "op-resume-1")


def test_stop_terminates_run_and_blocks_new_work(tmp_path: Any) -> None:
    runtime, _ = _runtime(tmp_path)
    _start(runtime)
    runtime.acquire_lease("lab-001", "worker-1")
    stopped = runtime.stop("lab-001", "op-stop-1", reason="user requested stop")
    assert stopped.state == LabRunState.STOPPED.value
    assert stopped.stop_reason == "user requested stop"
    assert stopped.worker_id is None
    assert stopped.lease_expires_at is None

    assert runtime.stop("lab-001", "op-stop-1", reason="user requested stop") == stopped
    assert runtime.stop("lab-001", "op-stop-2", reason="again").state == LabRunState.STOPPED.value
    with pytest.raises(LeaseDeniedError):
        runtime.acquire_lease("lab-001", "worker-1")
    with pytest.raises(InvalidTransitionError):
        runtime.pause("lab-001", "op-pause-1")
    with pytest.raises(InvalidTransitionError):
        runtime.heartbeat("lab-001", "worker-1")


def test_stop_requires_reason(tmp_path: Any) -> None:
    runtime, _ = _runtime(tmp_path)
    _start(runtime)
    with pytest.raises(ValueError, match="reason"):
        runtime.stop("lab-001", "op-stop-1", reason="  ")


def test_emergency_stop_requires_confirmation_and_is_auditable(tmp_path: Any) -> None:
    runtime, _ = _runtime(tmp_path)
    _start(runtime)
    runtime.acquire_lease("lab-001", "worker-1")
    with pytest.raises(ConfirmationRequiredError):
        runtime.emergency_stop("lab-001", "op-emerg-1", reason="risk lock", confirmed=False, actor="adrie")
    assert runtime.get("lab-001").state == LabRunState.ACTIVE.value  # type: ignore[union-attr]

    stopped = runtime.emergency_stop("lab-001", "op-emerg-1", reason="risk lock", confirmed=True, actor="adrie")
    assert stopped.state == LabRunState.STOPPED.value
    assert stopped.stop_reason == "EMERGENCY_STOP:adrie:risk lock"
    assert runtime.emergency_stop("lab-001", "op-emerg-1", reason="risk lock", confirmed=True, actor="adrie") == stopped
    assert runtime.emergency_stop("lab-001", "op-emerg-2", reason="repeat", confirmed=True, actor="adrie").state == LabRunState.STOPPED.value


def test_recover_expired_leases_flags_runs_without_duplicating_work(tmp_path: Any) -> None:
    runtime, clock = _runtime(tmp_path)
    _start(runtime, run_id="run-active")
    _start(runtime, run_id="run-starting", operation_id="op-start-2")
    _start(runtime, run_id="run-paused", operation_id="op-start-3")
    runtime.acquire_lease("run-active", "worker-1")
    runtime.acquire_lease("run-paused", "worker-1")
    runtime.pause("run-paused", "op-pause-1")

    clock.advance(60)
    assert runtime.recover_expired_leases(startup_timeout_seconds=90) == []

    clock.advance(60)
    changed = {run.run_id: run for run in runtime.recover_expired_leases(startup_timeout_seconds=90)}
    assert set(changed) == {"run-active", "run-starting"}
    assert changed["run-active"].state == LabRunState.NEEDS_ATTENTION.value
    assert changed["run-active"].attention_reason == "worker_lease_expired"
    assert changed["run-active"].worker_id is None
    assert changed["run-starting"].attention_reason == "worker_not_started"
    assert runtime.get("run-paused").state == LabRunState.PAUSED.value  # type: ignore[union-attr]
    with pytest.raises(LeaseDeniedError):
        runtime.acquire_lease("run-active", "worker-1")

    stopped = runtime.stop("run-active", "op-stop-a", reason="needs manual reset")
    assert stopped.state == LabRunState.STOPPED.value


def test_paused_run_survives_restart_and_resumes_from_persisted_state(tmp_path: Any) -> None:
    clock = FakeClock()
    path = tmp_path / "income_lab.db"
    runtime = LabRuntime(path, clock=clock)
    _start(runtime)
    runtime.acquire_lease("lab-001", "worker-1")
    runtime.heartbeat("lab-001", "worker-1", checkpoint={"cursor": 7})
    runtime.pause("lab-001", "op-pause-1")

    restarted = LabRuntime(path, clock=clock)
    stored = restarted.get("lab-001")
    assert stored is not None
    assert stored.state == LabRunState.PAUSED.value
    assert stored.checkpoint == {"cursor": 7}

    resumed = restarted.resume("lab-001", "op-resume-1")
    assert resumed.state == LabRunState.ACTIVE.value
    assert resumed.worker_id == "worker-1"
    assert resumed.checkpoint == {"cursor": 7}


def test_only_supervised_autonomy_and_valid_limits_are_accepted(tmp_path: Any) -> None:
    runtime, _ = _runtime(tmp_path)
    run = _start(runtime, autonomy_mode=AutonomyMode.SUPERVISED.value)
    assert run.autonomy_mode == AutonomyMode.SUPERVISED.value
    assert run.resource_limits == ResourceLimits()

    for bad_limits in (
        ResourceLimits(max_workers=0),
        ResourceLimits(max_experiments_per_day=-1),
        ResourceLimits(max_memory_mb=0),
    ):
        assert bad_limits.validation_errors()
        with pytest.raises(InvalidPolicyError):
            _start(runtime, run_id="lab-bad", operation_id="op-bad", resource_limits=bad_limits)

    assert all(action.value for action in LabAction)
