"""Regression tests for report-submission approval containment."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from api.routers.auto_submit import approve_submission, trigger_elite_submission
from api.routers.reports import submit_report_to_platform_endpoint
from cores.revenue.pipeline import RevenuePipeline as DuplicateRevenuePipeline
from cores.tracking.service import submit_report_to_platform
from cores.auto_submit.pipeline import AutoSubmitPipeline


@pytest.mark.parametrize(
    "handler,args",
    [
        (approve_submission, (123,)),
        (trigger_elite_submission, (123,)),
    ],
)
def test_auto_submit_mutation_routes_are_disabled(handler, args) -> None:
    with pytest.raises(HTTPException) as exc:
        handler(*args)

    assert exc.value.status_code == 503


def test_private_auto_submit_helper_is_fail_closed() -> None:
    pipeline = AutoSubmitPipeline()
    finding = SimpleNamespace(id=123)

    result = pipeline._auto_submit(
        finding=finding,
        platform="hackerone",
        quality_score=SimpleNamespace(score=100.0),
        payload={"manual_approval": True},
        submit_reason="manual_approval",
    )

    assert result["action"] == "blocked"
    assert result["finding_id"] == 123



def test_legacy_reports_submit_endpoint_is_disabled() -> None:
    with pytest.raises(HTTPException) as exc:
        submit_report_to_platform_endpoint(42, {"platform": "hackerone"})

    assert exc.value.status_code == 503


def test_tracking_service_never_calls_platform_submit_without_bound_approval() -> None:
    result = submit_report_to_platform(42, "hackerone")

    assert result["success"] is False
    assert "approval" in result["error"].lower()


def test_duplicate_revenue_pipeline_is_fail_closed() -> None:
    pipeline = DuplicateRevenuePipeline()

    result = pipeline.submit_report(
        finding_id=42,
        platform_id="hackerone",
        program="test-program",
        evidence={"summary": "test"},
    )

    assert result.success is False
    assert "approval" in result.error.lower()
