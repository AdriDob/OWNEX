"""Persistent supervised runtime core for the OWNEX Income Lab (spec sections 18-19).

Durable ``LabRun`` records in SQLite, idempotent lifecycle operations
(start, pause, resume, stop, emergency stop), worker leases, heartbeat and
restart recovery. Workers are not spawned yet: this layer only guarantees that
the session state survives restarts, is never duplicated and fails closed when
the state cannot be trusted.

Simulation only. This module never places orders, never enables LIVE, never
changes grants or risk limits and never touches exchange credentials.
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

from core.quant.capital import CapitalPolicy

DEFAULT_LEASE_TTL_SECONDS = 90.0


class LabRunState(StrEnum):
    IDLE = "IDLE"
    STARTING = "STARTING"
    ACTIVE = "ACTIVE"
    PAUSED = "PAUSED"
    STOPPING = "STOPPING"
    STOPPED = "STOPPED"
    DEGRADED = "DEGRADED"
    NEEDS_ATTENTION = "NEEDS_ATTENTION"
    FAILED = "FAILED"


class LabAction(StrEnum):
    START = "START"
    PAUSE = "PAUSE"
    RESUME = "RESUME"
    STOP = "STOP"
    EMERGENCY_STOP = "EMERGENCY_STOP"


class AutonomyMode(StrEnum):
    """Only the supervised semi-automatic mode is allowed in simulation."""

    SUPERVISED = "SUPERVISED"


class LabRuntimeError(ValueError):
    """Base error of the lab runtime."""


class InvalidTransitionError(LabRuntimeError):
    """The requested lifecycle action is not valid for the current state."""


class OperationConflictError(LabRuntimeError):
    """An operation_id was reused with a different run or action."""


class LeaseDeniedError(LabRuntimeError):
    """The worker cannot hold or renew the run lease."""


class InvalidPolicyError(LabRuntimeError):
    """The capital policy, autonomy mode or resource limits are not valid."""


class ConfirmationRequiredError(LabRuntimeError):
    """A dangerous action was requested without explicit confirmation."""


_NON_TERMINAL_STATES = frozenset(
    {
        LabRunState.STARTING.value,
        LabRunState.ACTIVE.value,
        LabRunState.PAUSED.value,
        LabRunState.DEGRADED.value,
        LabRunState.NEEDS_ATTENTION.value,
    }
)
_STOPPABLE_STATES = frozenset({*_NON_TERMINAL_STATES, LabRunState.STOPPING.value})

_SCHEMA = """
CREATE TABLE IF NOT EXISTS income_lab_runs (
    run_id TEXT PRIMARY KEY,
    updated_at TEXT NOT NULL,
    payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS income_lab_operations (
    operation_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    action TEXT NOT NULL,
    applied_at TEXT NOT NULL,
    result_state TEXT NOT NULL
);
"""


def default_store_path() -> Path:
    override = os.environ.get("OWNEX_INCOME_LAB_DB", "").strip()
    if override:
        return Path(override)
    data_dir = os.environ.get("ORION_DATA_DIR", "").strip()
    if data_dir:
        return Path(data_dir) / "income_lab.db"
    return Path.home() / ".orion" / "data" / "income_lab.db"


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=UTC).isoformat()


def _epoch(value: str | None) -> float | None:
    if not value:
        return None
    return datetime.fromisoformat(value).timestamp()


def _require_text(name: str, value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise LabRuntimeError(f"{name} is required and must be a non-empty string")
    return value


@dataclass(frozen=True)
class ResourceLimits:
    """Finite compute budget of a continuous run. Continuous is never unlimited."""

    max_workers: int = 1
    max_experiments_per_cycle: int = 1
    max_experiments_per_day: int = 20
    max_cpu_seconds_per_day: int = 3600
    max_memory_mb: int = 1024
    max_ai_calls_per_day: int = 0

    def validation_errors(self) -> list[str]:
        errors: list[str] = []
        checks = {
            "max_workers": (self.max_workers, 1),
            "max_experiments_per_cycle": (self.max_experiments_per_cycle, 0),
            "max_experiments_per_day": (self.max_experiments_per_day, 0),
            "max_cpu_seconds_per_day": (self.max_cpu_seconds_per_day, 0),
            "max_memory_mb": (self.max_memory_mb, 1),
            "max_ai_calls_per_day": (self.max_ai_calls_per_day, 0),
        }
        for name, (value, minimum) in checks.items():
            if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
                errors.append(f"ResourceLimits.{name} must be an integer >= {minimum}")
        return errors


@dataclass(frozen=True)
class LabRun:
    """Durable supervised lab session."""

    run_id: str
    state: str
    capital_policy: CapitalPolicy
    market_scope: Mapping[str, Any]
    autonomy_mode: str
    resource_limits: ResourceLimits
    created_by: str
    started_at: str
    updated_at: str
    last_heartbeat: str | None = None
    worker_id: str | None = None
    lease_expires_at: str | None = None
    checkpoint: Mapping[str, Any] = field(default_factory=dict)
    next_cycle_at: str | None = None
    summary: Mapping[str, Any] = field(default_factory=dict)
    attention_reason: str | None = None
    stop_reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "state": self.state,
            "capital_policy": self.capital_policy.to_dict(),
            "market_scope": dict(self.market_scope),
            "autonomy_mode": self.autonomy_mode,
            "resource_limits": {
                "max_workers": self.resource_limits.max_workers,
                "max_experiments_per_cycle": self.resource_limits.max_experiments_per_cycle,
                "max_experiments_per_day": self.resource_limits.max_experiments_per_day,
                "max_cpu_seconds_per_day": self.resource_limits.max_cpu_seconds_per_day,
                "max_memory_mb": self.resource_limits.max_memory_mb,
                "max_ai_calls_per_day": self.resource_limits.max_ai_calls_per_day,
            },
            "created_by": self.created_by,
            "started_at": self.started_at,
            "updated_at": self.updated_at,
            "last_heartbeat": self.last_heartbeat,
            "worker_id": self.worker_id,
            "lease_expires_at": self.lease_expires_at,
            "checkpoint": dict(self.checkpoint),
            "next_cycle_at": self.next_cycle_at,
            "summary": dict(self.summary),
            "attention_reason": self.attention_reason,
            "stop_reason": self.stop_reason,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> LabRun:
        return cls(
            run_id=data["run_id"],
            state=data["state"],
            capital_policy=CapitalPolicy.from_dict(data["capital_policy"]),
            market_scope=dict(data.get("market_scope") or {}),
            autonomy_mode=data["autonomy_mode"],
            resource_limits=ResourceLimits(**dict(data["resource_limits"])),
            created_by=data["created_by"],
            started_at=data["started_at"],
            updated_at=data["updated_at"],
            last_heartbeat=data.get("last_heartbeat"),
            worker_id=data.get("worker_id"),
            lease_expires_at=data.get("lease_expires_at"),
            checkpoint=dict(data.get("checkpoint") or {}),
            next_cycle_at=data.get("next_cycle_at"),
            summary=dict(data.get("summary") or {}),
            attention_reason=data.get("attention_reason"),
            stop_reason=data.get("stop_reason"),
        )


class LabRuntime:
    """Lifecycle and persistence of supervised lab runs."""

    def __init__(self, db_path: str | Path | None = None, *, clock: Callable[[], float] | None = None) -> None:
        self._db_path = Path(db_path) if db_path is not None else default_store_path()
        self._clock = clock or time.time
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self._db_path, timeout=10)
        try:
            conn.executescript(_SCHEMA)
        finally:
            conn.close()

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self._db_path, timeout=10, isolation_level=None)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.execute("COMMIT")
        except BaseException:
            with suppress(sqlite3.Error):
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    def _load_run(self, conn: sqlite3.Connection, run_id: str) -> LabRun | None:
        row = conn.execute("SELECT payload FROM income_lab_runs WHERE run_id = ?", (run_id,)).fetchone()
        if row is None:
            return None
        return LabRun.from_dict(json.loads(row["payload"]))

    def _require_run(self, conn: sqlite3.Connection, run_id: str) -> LabRun:
        run = self._load_run(conn, run_id)
        if run is None:
            raise LabRuntimeError(f"run {run_id!r} not found")
        return run

    def _save_run(self, conn: sqlite3.Connection, run: LabRun) -> None:
        conn.execute(
            "INSERT INTO income_lab_runs (run_id, updated_at, payload) VALUES (?, ?, ?) "
            "ON CONFLICT(run_id) DO UPDATE SET updated_at = excluded.updated_at, payload = excluded.payload",
            (run.run_id, run.updated_at, json.dumps(run.to_dict(), sort_keys=True)),
        )

    def _operation_replay(self, conn: sqlite3.Connection, operation_id: str, run_id: str, action: LabAction) -> LabRun | None:
        row = conn.execute("SELECT run_id, action FROM income_lab_operations WHERE operation_id = ?", (operation_id,)).fetchone()
        if row is None:
            return None
        if row["run_id"] != run_id or row["action"] != action.value:
            raise OperationConflictError(f"operation_id {operation_id!r} was already used for {row['action']} on run {row['run_id']!r}")
        return self._require_run(conn, run_id)

    def _record_operation(
        self,
        conn: sqlite3.Connection,
        operation_id: str,
        run_id: str,
        action: LabAction,
        run: LabRun,
        now_iso: str,
    ) -> None:
        conn.execute(
            "INSERT INTO income_lab_operations (operation_id, run_id, action, applied_at, result_state) VALUES (?, ?, ?, ?, ?)",
            (operation_id, run_id, action.value, now_iso, run.state),
        )

    def get(self, run_id: str) -> LabRun | None:
        conn = sqlite3.connect(self._db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            return self._load_run(conn, run_id)
        finally:
            conn.close()

    def start(
        self,
        *,
        run_id: str,
        operation_id: str,
        capital_policy: CapitalPolicy,
        market_scope: Mapping[str, Any],
        created_by: str,
        autonomy_mode: str = AutonomyMode.SUPERVISED.value,
        resource_limits: ResourceLimits | None = None,
    ) -> LabRun:
        run_id = _require_text("run_id", run_id)
        operation_id = _require_text("operation_id", operation_id)
        created_by = _require_text("created_by", created_by)
        limits = resource_limits or ResourceLimits()
        now_iso = _iso(self._clock())
        with self._tx() as conn:
            replayed = self._operation_replay(conn, operation_id, run_id, LabAction.START)
            if replayed is not None:
                return replayed
            existing = self._load_run(conn, run_id)
            if existing is not None:
                if existing.state in _NON_TERMINAL_STATES:
                    self._record_operation(conn, operation_id, run_id, LabAction.START, existing, now_iso)
                    return existing
                raise InvalidTransitionError(f"run {run_id!r} is {existing.state}; start a new run_id instead of restarting it")

            policy_errors = capital_policy.validation_errors()
            if policy_errors:
                raise InvalidPolicyError("; ".join(policy_errors))
            if autonomy_mode != AutonomyMode.SUPERVISED.value:
                raise InvalidPolicyError(f"autonomy_mode must be {AutonomyMode.SUPERVISED.value!r}; other modes are not allowed in simulation")
            if not isinstance(market_scope, Mapping) or not market_scope:
                raise InvalidPolicyError("market_scope must not be empty")
            limit_errors = limits.validation_errors()
            if limit_errors:
                raise InvalidPolicyError("; ".join(limit_errors))

            run = LabRun(
                run_id=run_id,
                state=LabRunState.STARTING.value,
                capital_policy=capital_policy,
                market_scope=dict(market_scope),
                autonomy_mode=autonomy_mode,
                resource_limits=limits,
                created_by=created_by,
                started_at=now_iso,
                updated_at=now_iso,
            )
            self._save_run(conn, run)
            self._record_operation(conn, operation_id, run_id, LabAction.START, run, now_iso)
            return run

    def acquire_lease(self, run_id: str, worker_id: str, *, lease_ttl_seconds: float = DEFAULT_LEASE_TTL_SECONDS) -> LabRun:
        run_id = _require_text("run_id", run_id)
        worker_id = _require_text("worker_id", worker_id)
        if lease_ttl_seconds <= 0:
            raise LabRuntimeError("lease_ttl_seconds must be positive")
        now = self._clock()
        now_iso = _iso(now)
        with self._tx() as conn:
            run = self._require_run(conn, run_id)
            expires = _epoch(run.lease_expires_at)
            if run.state == LabRunState.STARTING.value:
                updated = replace(
                    run,
                    state=LabRunState.ACTIVE.value,
                    worker_id=worker_id,
                    last_heartbeat=now_iso,
                    lease_expires_at=_iso(now + lease_ttl_seconds),
                    updated_at=now_iso,
                )
            elif run.state == LabRunState.ACTIVE.value:
                if expires is None or expires <= now:
                    raise LeaseDeniedError(f"lease for run {run_id!r} expired; run recovery before granting new work")
                if run.worker_id != worker_id:
                    raise LeaseDeniedError(f"run {run_id!r} lease is held by another worker")
                updated = replace(
                    run,
                    last_heartbeat=now_iso,
                    lease_expires_at=_iso(now + lease_ttl_seconds),
                    updated_at=now_iso,
                )
            else:
                raise LeaseDeniedError(f"run {run_id!r} is {run.state}; a lease cannot be acquired")
            self._save_run(conn, updated)
            return updated

    def heartbeat(
        self,
        run_id: str,
        worker_id: str,
        *,
        lease_ttl_seconds: float = DEFAULT_LEASE_TTL_SECONDS,
        checkpoint: Mapping[str, Any] | None = None,
        next_cycle_at: str | None = None,
    ) -> LabRun:
        run_id = _require_text("run_id", run_id)
        worker_id = _require_text("worker_id", worker_id)
        if lease_ttl_seconds <= 0:
            raise LabRuntimeError("lease_ttl_seconds must be positive")
        now = self._clock()
        now_iso = _iso(now)
        with self._tx() as conn:
            run = self._require_run(conn, run_id)
            allowed = (LabRunState.ACTIVE.value, LabRunState.PAUSED.value)
            if run.state not in allowed:
                raise InvalidTransitionError(f"heartbeat is only valid for ACTIVE or PAUSED runs; run is {run.state}")
            expires = _epoch(run.lease_expires_at)
            if run.worker_id != worker_id or expires is None or expires <= now:
                raise LeaseDeniedError(f"worker {worker_id!r} does not hold a live lease for run {run_id!r}")
            updates: dict[str, Any] = {
                "last_heartbeat": now_iso,
                "lease_expires_at": _iso(now + lease_ttl_seconds),
                "updated_at": now_iso,
            }
            if checkpoint is not None:
                updates["checkpoint"] = dict(checkpoint)
            if next_cycle_at is not None:
                updates["next_cycle_at"] = next_cycle_at
            updated = replace(run, **updates)
            self._save_run(conn, updated)
            return updated

    def pause(self, run_id: str, operation_id: str) -> LabRun:
        run_id = _require_text("run_id", run_id)
        operation_id = _require_text("operation_id", operation_id)
        now_iso = _iso(self._clock())
        with self._tx() as conn:
            replayed = self._operation_replay(conn, operation_id, run_id, LabAction.PAUSE)
            if replayed is not None:
                return replayed
            run = self._require_run(conn, run_id)
            if run.state == LabRunState.PAUSED.value:
                self._record_operation(conn, operation_id, run_id, LabAction.PAUSE, run, now_iso)
                return run
            if run.state not in (LabRunState.STARTING.value, LabRunState.ACTIVE.value, LabRunState.DEGRADED.value):
                raise InvalidTransitionError(f"cannot pause run in state {run.state}")
            updated = replace(run, state=LabRunState.PAUSED.value, next_cycle_at=None, updated_at=now_iso)
            self._save_run(conn, updated)
            self._record_operation(conn, operation_id, run_id, LabAction.PAUSE, updated, now_iso)
            return updated

    def resume(self, run_id: str, operation_id: str) -> LabRun:
        run_id = _require_text("run_id", run_id)
        operation_id = _require_text("operation_id", operation_id)
        now = self._clock()
        now_iso = _iso(now)
        with self._tx() as conn:
            replayed = self._operation_replay(conn, operation_id, run_id, LabAction.RESUME)
            if replayed is not None:
                return replayed
            run = self._require_run(conn, run_id)
            if run.state == LabRunState.ACTIVE.value:
                self._record_operation(conn, operation_id, run_id, LabAction.RESUME, run, now_iso)
                return run
            if run.state != LabRunState.PAUSED.value:
                raise InvalidTransitionError(f"cannot resume run in state {run.state}")
            policy_errors = run.capital_policy.validation_errors()
            if policy_errors:
                raise InvalidPolicyError("; ".join(policy_errors))
            expires = _epoch(run.lease_expires_at)
            worker_alive = run.worker_id is not None and expires is not None and expires > now
            if worker_alive:
                updated = replace(run, state=LabRunState.ACTIVE.value, attention_reason=None, updated_at=now_iso)
            else:
                updated = replace(
                    run,
                    state=LabRunState.STARTING.value,
                    worker_id=None,
                    lease_expires_at=None,
                    attention_reason=None,
                    updated_at=now_iso,
                )
            self._save_run(conn, updated)
            self._record_operation(conn, operation_id, run_id, LabAction.RESUME, updated, now_iso)
            return updated

    def stop(self, run_id: str, operation_id: str, *, reason: str) -> LabRun:
        run_id = _require_text("run_id", run_id)
        operation_id = _require_text("operation_id", operation_id)
        reason = _require_text("reason", reason)
        now_iso = _iso(self._clock())
        with self._tx() as conn:
            replayed = self._operation_replay(conn, operation_id, run_id, LabAction.STOP)
            if replayed is not None:
                return replayed
            run = self._require_run(conn, run_id)
            if run.state == LabRunState.STOPPED.value:
                self._record_operation(conn, operation_id, run_id, LabAction.STOP, run, now_iso)
                return run
            if run.state not in _STOPPABLE_STATES:
                raise InvalidTransitionError(f"cannot stop run in state {run.state}")
            updated = replace(
                run,
                state=LabRunState.STOPPED.value,
                stop_reason=reason,
                worker_id=None,
                lease_expires_at=None,
                next_cycle_at=None,
                updated_at=now_iso,
            )
            self._save_run(conn, updated)
            self._record_operation(conn, operation_id, run_id, LabAction.STOP, updated, now_iso)
            return updated

    def emergency_stop(self, run_id: str, operation_id: str, *, reason: str, confirmed: bool, actor: str) -> LabRun:
        run_id = _require_text("run_id", run_id)
        operation_id = _require_text("operation_id", operation_id)
        reason = _require_text("reason", reason)
        actor = _require_text("actor", actor)
        if confirmed is not True:
            raise ConfirmationRequiredError("emergency_stop requires explicit confirmation (confirmed=True)")
        now_iso = _iso(self._clock())
        with self._tx() as conn:
            replayed = self._operation_replay(conn, operation_id, run_id, LabAction.EMERGENCY_STOP)
            if replayed is not None:
                return replayed
            run = self._require_run(conn, run_id)
            if run.state == LabRunState.STOPPED.value:
                self._record_operation(conn, operation_id, run_id, LabAction.EMERGENCY_STOP, run, now_iso)
                return run
            if run.state not in _STOPPABLE_STATES:
                raise InvalidTransitionError(f"cannot emergency-stop run in state {run.state}")
            updated = replace(
                run,
                state=LabRunState.STOPPED.value,
                stop_reason=f"EMERGENCY_STOP:{actor}:{reason}",
                attention_reason=None,
                worker_id=None,
                lease_expires_at=None,
                next_cycle_at=None,
                updated_at=now_iso,
            )
            self._save_run(conn, updated)
            self._record_operation(conn, operation_id, run_id, LabAction.EMERGENCY_STOP, updated, now_iso)
            return updated

    def recover_expired_leases(self, *, startup_timeout_seconds: float = DEFAULT_LEASE_TTL_SECONDS) -> list[LabRun]:
        if startup_timeout_seconds <= 0:
            raise LabRuntimeError("startup_timeout_seconds must be positive")
        now = self._clock()
        now_iso = _iso(now)
        changed: list[LabRun] = []
        with self._tx() as conn:
            rows = conn.execute("SELECT payload FROM income_lab_runs").fetchall()
            for row in rows:
                run = LabRun.from_dict(json.loads(row["payload"]))
                updated = self._recover_run(run, now, now_iso, startup_timeout_seconds)
                if updated is not None:
                    self._save_run(conn, updated)
                    changed.append(updated)
        return changed

    @staticmethod
    def _recover_run(run: LabRun, now: float, now_iso: str, startup_timeout_seconds: float) -> LabRun | None:
        if run.state == LabRunState.ACTIVE.value:
            expires = _epoch(run.lease_expires_at)
            if expires is None or expires <= now:
                return replace(
                    run,
                    state=LabRunState.NEEDS_ATTENTION.value,
                    attention_reason="worker_lease_expired",
                    worker_id=None,
                    lease_expires_at=None,
                    next_cycle_at=None,
                    updated_at=now_iso,
                )
        elif run.state == LabRunState.STARTING.value:
            started = _epoch(run.started_at)
            if started is not None and started + startup_timeout_seconds <= now:
                return replace(
                    run,
                    state=LabRunState.NEEDS_ATTENTION.value,
                    attention_reason="worker_not_started",
                    worker_id=None,
                    lease_expires_at=None,
                    next_cycle_at=None,
                    updated_at=now_iso,
                )
        return None
