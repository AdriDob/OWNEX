"""Materialize endpoint risk scores so request paths never score in bulk.

`unified_score()` is pure Python. Scoring every endpoint inside a request is what
made `/api/overview` and `/api/opportunities` hang: with 1,033,979 endpoints and
1,031,572 distinct `(path, method)` pairs the in-process score cache almost never
hits. This module persists the score once per endpoint
(`risk_score`/`risk_vector`/`risk_surfaces`/`risk_meta`) so read paths can
aggregate in SQL.

Rows with `risk_score IS NULL` are the queue. New endpoints join it
automatically (no insert path has to know about scoring) and the scheduler drains
it in batches via :func:`scheduled_backfill`.

Batches read only the columns scoring needs and write with a single
``executemany`` UPDATE: a per-row ORM flush keeps SQLite in a write transaction
long enough to starve every reader in the API.
"""

from __future__ import annotations

import ast
import json
import logging
import threading
import time
from typing import Any

from sqlalchemy import bindparam, select, text, update

from cores.engine.unified_scoring import score as unified_score
from database import db, models

logger = logging.getLogger("ownex.engine.risk_backfill")

DEFAULT_BATCH_SIZE = 5000
_MAX_LOGGED_FAILURES = 5

# Single-flight guard: a batch still draining makes the next tick a no-op.
_BACKFILL_INFLIGHT = threading.Lock()


def _parse_params(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except (json.JSONDecodeError, ValueError):
        try:
            parsed = ast.literal_eval(raw)
        except (ValueError, SyntaxError):
            return {}
    return parsed if isinstance(parsed, dict) else {}


def _payload_for(path: str, method: str | None, raw_params: str | None) -> dict[str, Any]:
    payload = unified_score(path, method or "GET", _parse_params(raw_params))
    surfaces = payload.get("attack_surface") or []
    return {
        "score": float(payload.get("risk_score") or 0.0),
        "vector": str(payload.get("vector") or "Unknown"),
        "surfaces": ",".join(str(s) for s in surfaces),
        "meta": json.dumps(payload, sort_keys=True),
    }


def _failure_payload() -> dict[str, Any]:
    return {
        "score": 0.0,
        "vector": "Unscored",
        "surfaces": "",
        "meta": json.dumps({"risk_score": 0.0, "vector": "Unscored", "attack_surface": []}, sort_keys=True),
    }


def backfill_endpoint_risk_scores(limit: int = DEFAULT_BATCH_SIZE) -> dict[str, int]:
    """Score up to ``limit`` endpoints whose ``risk_score`` is still NULL.

    Returns ``{"scored", "failed", "remaining"}``. A row that fails to score is
    written with a neutral score (never left NULL) so the queue always advances.
    """
    session = db.SessionLocal()
    scored = 0
    failed = 0
    try:
        rows = session.execute(
            select(
                models.Endpoint.id,
                models.Endpoint.path,
                models.Endpoint.method,
                models.Endpoint.params,
            )
            .where(models.Endpoint.risk_score.is_(None))
            .order_by(models.Endpoint.id)
            .limit(limit)
        ).all()
        if not rows:
            return {"scored": 0, "failed": 0, "remaining": 0}

        updates: list[dict[str, Any]] = []
        for endpoint_id, path, method, raw_params in rows:
            try:
                payload = _payload_for(path, method, raw_params)
            except Exception as exc:  # noqa: BLE001 — one bad row must not stall the queue
                failed += 1
                if failed <= _MAX_LOGGED_FAILURES:
                    logger.warning("Scoring failed for endpoint %s: %s", endpoint_id, exc)
                payload = _failure_payload()
            else:
                scored += 1
            updates.append(
                {
                    "b_id": endpoint_id,
                    "b_score": payload["score"],
                    "b_vector": payload["vector"],
                    "b_surfaces": payload["surfaces"],
                    "b_meta": payload["meta"],
                }
            )

        # Core table UPDATE, not the ORM entity: no identity map is involved, so
        # this is a plain executemany with no ORM bulk-sync requirements.
        endpoint_table = models.Endpoint.__table__
        session.execute(
            update(endpoint_table)
            .where(endpoint_table.c.id == bindparam("b_id"))
            .values(
                risk_score=bindparam("b_score"),
                risk_vector=bindparam("b_vector"),
                risk_surfaces=bindparam("b_surfaces"),
                risk_meta=bindparam("b_meta"),
            ),
            updates,
        )
        session.commit()
        # Keep the WAL from growing for the whole drain — PASSIVE never blocks readers.
        session.execute(text("PRAGMA wal_checkpoint(PASSIVE);"))

        remaining = session.query(models.Endpoint).filter(models.Endpoint.risk_score.is_(None)).count()
        return {"scored": scored, "failed": failed, "remaining": int(remaining)}
    finally:
        session.close()


def _drain_batch() -> None:
    started = time.monotonic()
    try:
        result = backfill_endpoint_risk_scores()
        if result["scored"] or result["failed"]:
            logger.info(
                "[RISK-BACKFILL] scored=%s failed=%s remaining=%s in %.1fs",
                result["scored"],
                result["failed"],
                result["remaining"],
                time.monotonic() - started,
            )
    except Exception:  # noqa: BLE001 — a failed batch must not kill the scheduler
        logger.exception("[RISK-BACKFILL] batch failed")
    finally:
        _BACKFILL_INFLIGHT.release()


def scheduled_backfill() -> dict[str, int]:
    """Scheduler entry point — dispatch one batch, never block the caller.

    The core scheduler invokes job handlers directly on the asyncio loop, so a
    synchronous drain froze every API request for the length of the batch.
    """
    if not _BACKFILL_INFLIGHT.acquire(blocking=False):
        return {"dispatched": 0}
    threading.Thread(target=_drain_batch, name="risk-backfill", daemon=True).start()
    return {"dispatched": 1}
