"""EconomicEvent — canonical cross-engine event log (V4 §6).

Shared contract for income/investment/orchestrator events. Same
transactional persistence pattern as ``payment_trail``: atomic tmp +
os.replace, rollback on failure, ``EventPersistenceError`` propagated —
never a silent in-memory success.

Events carry provenance: id, type, timestamp, source engine, entity,
payload, evidence and schema version. Engines consume events through
this store; they never write into each other's protected records.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import uuid
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

logger = logging.getLogger("ownex.economy.events")

SCHEMA_VERSION = "1.0"

# Canonical event types (V4 §6) — extend, don't rename.
EVENT_TYPES = {
    "REWARD_DISCOVERED",
    "REWARD_QUALIFIED",
    "WORK_STARTED",
    "DELIVERABLE_READY",
    "REWARD_APPROVED",
    "PAYMENT_CONFIRMED",
    "CAPITAL_AVAILABLE",
    "INVESTMENT_OPPORTUNITY_DETECTED",
    "INVESTMENT_RECOMMENDATION_CREATED",
    "INVESTMENT_APPROVAL_REQUIRED",
    "ORDER_AUTHORIZED",
    "ORDER_EXECUTED",
    "POSITION_UPDATED",
    "RISK_LIMIT_BREACHED",
    "INVESTMENT_CLOSED",
    "REALIZED_PROFIT_RECORDED",
    "SYSTEM_IMPROVEMENT_PROPOSED",
}


class EventPersistenceError(RuntimeError):
    """Raised when an event cannot be durably persisted."""


def _store_path() -> Path:
    base = os.environ.get("OWNEX_DATA_DIR")
    root = Path(base) if base else Path(__file__).resolve().parents[2] / "data"
    return root / "economic_events.json"


@dataclass(slots=True)
class EconomicEvent:
    """One auditable economic event."""

    event_type: str
    source_engine: str  # income|investment|orchestrator|self_improvement
    entity_id: str = ""
    payload: dict[str, Any] = field(default_factory=dict)
    evidence: dict[str, Any] = field(default_factory=dict)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:16])
    schema_version: str = SCHEMA_VERSION
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    status: str = "recorded"


_events: list[EconomicEvent] = []
_loaded = False


def _ensure_loaded() -> None:
    global _loaded
    if _loaded:
        return
    _loaded = True
    path = _store_path()
    try:
        data = json.loads(path.read_text())
    except Exception:
        return
    for item in data.get("events", []):
        try:
            _events.append(EconomicEvent(**item))
        except Exception:
            continue


def _persist() -> None:
    path = _store_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    try:
        tmp.write_text(json.dumps({"events": [asdict(e) for e in _events]}, indent=2, default=str))
        os.replace(tmp, path)
    except Exception as exc:
        with contextlib.suppress(OSError):
            tmp.unlink(missing_ok=True)
        raise EventPersistenceError(str(exc)) from exc


def record_event(
    event_type: str,
    source_engine: str,
    entity_id: str = "",
    payload: dict[str, Any] | None = None,
    evidence: dict[str, Any] | None = None,
    idempotency_key: str | None = None,
) -> EconomicEvent:
    """Append an event and persist atomically.

    Unknown event types are accepted but flagged ``status="unregistered"``
    so consumers can distinguish contract events from ad-hoc ones.
    Raises ``EventPersistenceError`` — the event is NOT kept in memory
    if persistence fails.

    ``idempotency_key`` dedupes replays: if an event with the same type
    and key was already recorded, the existing event is returned and no
    duplicate is persisted.
    """
    _ensure_loaded()
    if idempotency_key:
        for existing in _events:
            if existing.event_type == event_type and existing.payload.get("idempotency_key") == idempotency_key:
                return existing
    body = dict(payload or {})
    if idempotency_key:
        body["idempotency_key"] = idempotency_key
    if event_type not in EVENT_TYPES:
        logger.warning("unregistered economic event type: %s", event_type)
    event = EconomicEvent(
        event_type=event_type,
        source_engine=source_engine,
        entity_id=entity_id,
        payload=body,
        evidence=evidence or {},
        status="recorded" if event_type in EVENT_TYPES else "unregistered",
    )
    snapshot_len = len(_events)
    _events.append(event)
    try:
        _persist()
    except Exception:
        del _events[snapshot_len:]
        raise
    return event


def get_events(
    event_type: str | None = None,
    source_engine: str | None = None,
    entity_id: str | None = None,
    limit: int = 200,
) -> list[EconomicEvent]:
    """Read-back, newest first."""
    _ensure_loaded()
    items = list(_events)
    if event_type:
        items = [e for e in items if e.event_type == event_type]
    if source_engine:
        items = [e for e in items if e.source_engine == source_engine]
    if entity_id:
        items = [e for e in items if e.entity_id == entity_id]
    items.sort(key=lambda e: e.created_at, reverse=True)
    return items[:limit]


def emit_payment_confirmed(
    trail_id: str,
    amount: float,
    currency: str,
    evidence: dict[str, Any],
    idempotency_key: str | None = None,
) -> EconomicEvent:
    """Convenience wrapper: income engine → orchestrator contract."""
    return record_event(
        "PAYMENT_CONFIRMED",
        source_engine="income",
        entity_id=trail_id,
        payload={"amount": amount, "currency": currency},
        evidence=evidence,
        idempotency_key=idempotency_key,
    )


def emit_capital_available(
    amount: float,
    currency: str,
    evidence: dict[str, Any],
    idempotency_key: str | None = None,
) -> EconomicEvent:
    """Convenience wrapper: orchestrator → investment engine contract."""
    return record_event(
        "CAPITAL_AVAILABLE",
        source_engine="orchestrator",
        entity_id="capital",
        payload={"amount": amount, "currency": currency},
        evidence=evidence,
        idempotency_key=idempotency_key,
    )
