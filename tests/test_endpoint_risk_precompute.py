"""Endpoint risk-score materialization (``cores.engine.risk_backfill``).

Read paths (``/api/overview``, ``/api/opportunities``) aggregate ``risk_score``
in SQL instead of scoring ~1M endpoints per request. These tests pin the
contract between the backfill and the read helper that consumes it.
"""

from __future__ import annotations

import json

from api.services import data_service
from cores.engine import risk_backfill
from database import db, models


def _new_target(session, name: str) -> models.Target:
    target = models.Target(name=name, domain=f"{name}.example.com")
    session.add(target)
    session.commit()
    session.refresh(target)
    return target


def test_backfill_materializes_unscored_endpoints() -> None:
    session = db.SessionLocal()
    try:
        target = _new_target(session, "risk-precompute-target")
        endpoint = models.Endpoint(target_id=target.id, path="/api/v1/users/1", method="GET")
        session.add(endpoint)
        session.commit()
        session.refresh(endpoint)
        endpoint_id = endpoint.id
        assert endpoint.risk_score is None
    finally:
        session.close()

    result = risk_backfill.backfill_endpoint_risk_scores(limit=200)
    assert result["scored"] >= 1

    session = db.SessionLocal()
    try:
        stored = session.query(models.Endpoint).filter(models.Endpoint.id == endpoint_id).one()
        assert stored.risk_score is not None
        assert stored.risk_vector
        meta = json.loads(stored.risk_meta)
        assert meta["risk_score"] == stored.risk_score
        assert meta["vector"] == stored.risk_vector
    finally:
        session.close()


def test_backfill_drains_the_queue() -> None:
    risk_backfill.backfill_endpoint_risk_scores(limit=10000)
    result = risk_backfill.backfill_endpoint_risk_scores(limit=10000)
    assert result["scored"] == 0
    assert result["remaining"] == 0


def test_score_endpoint_prefers_materialized_value() -> None:
    endpoint = models.Endpoint(target_id=1, path="/api/admin/export", method="POST")
    endpoint.risk_score = 42.0
    endpoint.risk_vector = "IDOR"
    endpoint.risk_meta = json.dumps({"risk_score": 42.0, "vector": "IDOR", "attack_surface": ["admin_surface"]})

    score = data_service._score_endpoint(endpoint)
    assert score["risk_score"] == 42.0
    assert score["vector"] == "IDOR"


def test_score_endpoint_falls_back_when_unscored() -> None:
    endpoint = models.Endpoint(target_id=1, path="/api/v1/users/1", method="GET")

    score = data_service._score_endpoint(endpoint)
    assert score["risk_score"] > 0
