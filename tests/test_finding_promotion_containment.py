"""Fail-closed regression tests for remaining Finding promotion paths."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException

from api.routers.findings import _validate_finding_status
from api.routers.validation import batch_validate, validate_and_report
from core.pipeline.hypothesis_bridge import _create_finding, run_promote
from core.validation.bridge import ValidationBridge
from core.validation.models import AttackCandidate, ProbeResult, ValidationResult, VulnType
from cores.execution.differential_engine import DifferentialEngine
from cores.scope_enforcement import AssetType, ScopeEnforcer, ScopeViolationError
from cores.validation.verdict_handler import VerdictHandler
from cores.validation.bridge import ValidationBridge as LegacyValidationBridge
from cores.validation.promoter import ValidationPromoter as LegacyValidationPromoter


def test_verdict_handler_downgrades_confirmed_without_attestations(monkeypatch) -> None:
    handler = VerdictHandler(session=MagicMock())
    saved_statuses = []

    def save_verdict(verdict, *args, **kwargs):
        saved_statuses.append(verdict.status)
        return SimpleNamespace(id=1)

    monkeypatch.setattr(handler, "_save_verdict", save_verdict)
    monkeypatch.setattr(handler, "_save_evidence", lambda *args, **kwargs: None)

    def unexpected_create(*args, **kwargs):
        raise AssertionError("VerdictHandler must not create a Finding")

    monkeypatch.setattr(handler, "_create_finding", unexpected_create)
    verdict = SimpleNamespace(status="confirmed", hot_path_id="hp-1")

    result = handler.process_verdict(
        verdict=verdict,
        endpoint_id=10,
        target_id=20,
        evidence_records=[],
    )

    assert result is None
    assert verdict.status == "inconclusive"
    assert saved_statuses == ["inconclusive"]


def test_verdict_handler_private_finding_creator_is_fail_closed() -> None:
    handler = VerdictHandler(session=MagicMock())
    verdict = SimpleNamespace(hot_path_id="hp-2")

    assert handler._create_finding(verdict, endpoint_id=1, target_id=2) is None


def test_hypothesis_promote_does_not_query_or_probe() -> None:
    session = MagicMock()

    result = run_promote(session)

    assert result["promotion_blocked"] is True
    assert result["hypotheses_tested"] == 0
    assert result["findings_created"] == 0
    session.query.assert_not_called()


def test_hypothesis_finding_creator_refuses_persistence() -> None:
    session = MagicMock()

    result = _create_finding(session, object(), object(), object(), "hyp-1")

    assert result is None
    session.add.assert_not_called()
    session.commit.assert_not_called()


@pytest.mark.parametrize("status", ["confirmed", "CONFIRMED", " confirmed "])
def test_findings_api_blocks_confirmation_status(status: str) -> None:
    with pytest.raises(HTTPException) as exc:
        _validate_finding_status(status)
    assert exc.value.status_code == 409


def test_findings_api_allows_non_confirmation_statuses() -> None:
    assert _validate_finding_status("open") == "open"
    assert _validate_finding_status("IN_PROGRESS") == "in_progress"
    assert _validate_finding_status("rejected") == "rejected"


@pytest.mark.parametrize("endpoint", [validate_and_report, batch_validate])
def test_public_validation_routes_are_disabled_without_scope(endpoint) -> None:
    with pytest.raises(HTTPException) as exc:
        endpoint(None)
    assert exc.value.status_code == 503


def test_validation_bridge_blocks_live_requests() -> None:
    bridge = ValidationBridge.__new__(ValidationBridge)

    assert bridge.validate_endpoint({"path": "/users"}, dry_run=False) == []
    assert bridge.validate_batch([{"path": "/users"}], dry_run=False) == []


def test_differential_engine_does_not_replay_unscoped_scenarios() -> None:
    engine = DifferentialEngine.__new__(DifferentialEngine)

    assert engine.run(
        hot_paths=[{"id": "hp-1"}],
        endpoint_details_map={},
        endpoint_signals_map={},
    ) == {}


def test_scope_enforcer_rejects_unknown_endpoint_and_asset() -> None:
    enforcer = ScopeEnforcer(event_bus=MagicMock())

    with pytest.raises(ScopeViolationError):
        enforcer.enforce_endpoint("missing-program", "https://unknown.example/")

    with pytest.raises(ScopeViolationError):
        enforcer.enforce_asset("missing-program", AssetType.DOMAIN, "unknown.example")



def test_duplicate_cores_validation_bridge_also_blocks_live_requests() -> None:
    bridge = LegacyValidationBridge.__new__(LegacyValidationBridge)
    assert bridge.validate_endpoint({"path": "/users"}, dry_run=False) == []
    assert bridge.validate_batch([{"path": "/users"}], dry_run=False) == []


def test_duplicate_cores_promoter_also_blocks_finding_creation() -> None:
    promoter = LegacyValidationPromoter()
    candidate = AttackCandidate(
        vulnerability_type=VulnType.IDOR,
        method="GET",
        endpoint_path="/api/users/1",
        target_id=1,
    )
    result = ValidationResult(
        baseline=ProbeResult(success=True, status_code=200, response_size=100),
        probes=[ProbeResult(success=True, status_code=200, response_size=100)],
        reproducible=True,
        false_positive_risk="low",
    )
    session = MagicMock()

    decision = promoter.promote(candidate, result, session=session)

    assert not decision.promoted
    assert decision.finding_id is None
    session.add.assert_not_called()
    session.flush.assert_not_called()
