"""Regression tests: synthetic validation must never create Findings."""

from __future__ import annotations

import sys

from cores.cycles.stages import get_executor


def test_mock_verdict_path_is_removed() -> None:
    executor = get_executor("validation")

    assert not hasattr(executor, "_mock_execute_steps")
    assert not hasattr(executor, "_mock_verdict")


def test_hypotheses_remain_inconclusive_without_live_validator() -> None:
    executor = get_executor("validation")
    result = executor.execute(
        {
            "target": "example.invalid",
            # A target-shaped scope string is deliberately not authorization.
            "scope": ["example.invalid"],
            "hypotheses": [
                {"id": "H-IDOR", "vulnerability_type": "idor", "endpoint": "/account"},
                {"id": "H-SQLI", "vulnerability_type": "sqli", "endpoint": "/search"},
                {"id": "H-XSS", "vulnerability_type": "xss", "endpoint": "/profile"},
            ],
        }
    )

    assert result["stage"] == "validation"
    assert result["status"] == "skipped"
    details = result["details"]
    assert details["confirmed_count"] == 0
    assert details["rejected_count"] == 0
    assert details["inconclusive_count"] == 3
    assert details["confirmed_hypotheses"] == []
    assert details["promotion_blocked"] is True
    assert all(item["status"] == "inconclusive" for item in details["validated"])
    assert all(item["evidence_count"] == 0 for item in details["validated"])
    assert all(item["validation_provenance"] == "not_executed" for item in details["validated"])


def test_persistence_refuses_confirmed_items_without_database_access(monkeypatch) -> None:
    executor = get_executor("validation")

    # Importing the database package would indicate that this path can write.
    monkeypatch.setitem(sys.modules, "database", None)
    persisted = executor._persist_findings(
        "example.invalid",
        [
            {
                "status": "confirmed",
                "vulnerability_type": "idor",
                "confidence": 1.0,
                "evidence_count": 99,
            }
        ],
    )

    assert persisted is False


def test_execute_does_not_persist_findings(monkeypatch) -> None:
    executor = get_executor("validation")

    def fail_if_persisted(*args, **kwargs):
        raise AssertionError("validation stage must not persist Findings while disabled")

    monkeypatch.setattr(executor, "_persist_findings", fail_if_persisted)
    result = executor.execute(
        {
            "target": "example.invalid",
            "scope": ["example.invalid"],
            "hypotheses": [{"id": "H-1", "vulnerability_type": "sqli"}],
        }
    )

    assert result["status"] == "skipped"
    assert result["details"]["confirmed_count"] == 0


def test_missing_scope_keeps_hypotheses_inconclusive() -> None:
    executor = get_executor("validation")
    result = executor.execute(
        {
            "target": "example.invalid",
            "hypotheses": [{"id": "H-NO-SCOPE", "vulnerability_type": "idor"}],
        }
    )

    assert result["status"] == "skipped"
    assert result["details"]["validated"][0]["status"] == "inconclusive"
    assert result["details"]["promotion_blocked"] is True


def test_hostname_scope_string_is_not_an_authorization_attestation() -> None:
    executor = get_executor("validation")
    result = executor.execute(
        {
            "target": "example.invalid",
            "scope": "example.invalid",
            "hypotheses": [{"id": "H-STRING-SCOPE", "vulnerability_type": "auth_bypass"}],
        }
    )

    assert result["details"]["confirmed_count"] == 0
    assert result["details"]["validated"][0]["status"] == "inconclusive"


def test_unexecuted_hypothesis_has_no_fake_steps_or_test_plan() -> None:
    executor = get_executor("validation")
    result = executor.execute(
        {
            "target": "example.invalid",
            "hypotheses": [{"id": "H-NO-POC", "vulnerability_type": "xss"}],
        }
    )

    item = result["details"]["validated"][0]
    assert item["executed_steps"] == []
    assert item["steps_executed"] == 0
    assert item["test_plan_id"] is None
    assert item["evidence_count"] == 0


def test_unknown_vulnerability_type_is_not_confirmed() -> None:
    executor = get_executor("validation")
    result = executor.execute(
        {
            "target": "example.invalid",
            "hypotheses": [{"id": "H-UNKNOWN", "vulnerability_type": "unknown_vector"}],
        }
    )

    item = result["details"]["validated"][0]
    assert item["status"] == "inconclusive"
    assert item["confidence"] == 0.0
    assert result["details"]["confirmed_count"] == 0


def test_empty_hypothesis_list_skips_without_persistence(monkeypatch) -> None:
    executor = get_executor("validation")

    def fail_if_persisted(*args, **kwargs):
        raise AssertionError("empty validation stage must not persist Findings")

    monkeypatch.setattr(executor, "_persist_findings", fail_if_persisted)
    result = executor.execute({"target": "example.invalid", "hypotheses": []})

    assert result["status"] == "skipped"
    assert result["details"]["reason"] == "empty_hypotheses"
    assert result["details"]["confirmed_count"] == 0


def test_high_confidence_claim_cannot_bypass_persistence_guard() -> None:
    executor = get_executor("validation")
    persisted = executor._persist_findings(
        "unregistered.example.invalid",
        [
            {
                "status": "confirmed",
                "vulnerability_type": "sqli",
                "confidence": 1.0,
                "evidence_count": 100,
                "executed_steps": [{"body": "synthetic"}],
                "validation_provenance": "mock",
            }
        ],
    )

    assert persisted is False
