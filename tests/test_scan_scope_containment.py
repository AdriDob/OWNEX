"""Regression tests for stopping unscoped active reconnaissance."""

from __future__ import annotations

import asyncio
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException

from api.routers.scans import launch_scan as api_launch_scan
from api.routers.scans import run_nuclei_scan, run_unified_scan
from api.routers.targets import trigger_target_scan
from apps.aegis.api.routers import run_full_scan as aegis_full_scan_route
from apps.aegis.api.routers import run_recon as aegis_recon_route
from api.scheduler import ScanScheduler
from apps.aegis.engines.deep_study import DeepStudyEngine
from apps.aegis.engines.recon import ReconEngine
from apps.aegis.engines.scanner import ScannerEngine
from core.ai_bounty.engine import AIBountyEngine
from core.cycles.security import SecurityCycle
from core.cycles.tasks import advance_security_pipeline
from cores.orchestrator.scan_service import launch_scan as service_launch_scan


def _assert_service_unavailable(callable_) -> None:
    with pytest.raises(HTTPException) as exc:
        callable_()
    assert exc.value.status_code == 503


def test_scan_service_rejects_before_database_or_network_work() -> None:
    session = MagicMock()

    _assert_service_unavailable(
        lambda: asyncio.run(
            service_launch_scan(
                target_name="example",
                target_domain="example.invalid",
                target_mode="FAST",
                session=session,
            )
        )
    )

    session.query.assert_not_called()
    session.add.assert_not_called()
    session.commit.assert_not_called()


def test_public_scan_endpoint_rejects_before_opening_database() -> None:
    _assert_service_unavailable(lambda: asyncio.run(api_launch_scan(None)))


def test_unified_scan_endpoint_rejects_before_scanner_initialization() -> None:
    _assert_service_unavailable(lambda: asyncio.run(run_unified_scan(None)))


def test_nuclei_endpoint_rejects_before_tempfiles_or_scanner_initialization() -> None:
    _assert_service_unavailable(lambda: asyncio.run(run_nuclei_scan(None)))


def test_target_scan_endpoint_rejects_before_target_lookup() -> None:
    _assert_service_unavailable(lambda: asyncio.run(trigger_target_scan(123, None)))


def test_security_cycle_pipeline_is_skipped_without_authoritative_scope() -> None:
    cycle = SecurityCycle.__new__(SecurityCycle)

    result = cycle.run_pipeline({"target": "example.invalid", "scope": ["example.invalid"]})

    assert result["overall"] == "skipped"
    assert result["stages_completed"] == 0
    assert result["promotion_blocked"] is True
    assert result["reason"] == "verified_program_scope_required_before_recon"
    assert result["results"] == []


def test_scheduled_security_advancement_does_not_resolve_or_scan_targets() -> None:
    result = advance_security_pipeline()

    assert result["status"] == "skipped"
    assert result["promotion_blocked"] is True
    assert result["targets"] == []


def test_legacy_scheduler_recon_stage_is_noop() -> None:
    scheduler = ScanScheduler.__new__(ScanScheduler)
    scheduler._last_run = {}

    asyncio.run(scheduler._stage_recon())

    assert "recon" in scheduler._last_run



def test_ai_bounty_scan_challenge_is_blocked_without_scope() -> None:
    engine = AIBountyEngine.__new__(AIBountyEngine)

    result = engine.scan_challenge("openai", "openai_program")

    assert result["scan_blocked"] is True
    assert result["findings"] == []
    assert result["targets"] == []


def test_ai_bounty_private_target_scanner_is_also_blocked() -> None:
    engine = AIBountyEngine.__new__(AIBountyEngine)

    result = engine._run_scan_on_target("https://example.invalid", [])

    assert result["scan_blocked"] is True
    assert result["findings"] == []


def test_aegis_full_scan_is_blocked_before_database_access() -> None:
    _assert_service_unavailable(lambda: asyncio.run(ScannerEngine().run_full(123)))


def test_scheduled_ai_bounty_stage_is_noop() -> None:
    scheduler = ScanScheduler.__new__(ScanScheduler)
    scheduler._last_run = {}

    asyncio.run(scheduler._stage_ai_bounty())

    assert "ai_bounty" in scheduler._last_run



def test_aegis_recon_engine_is_blocked_before_database_access() -> None:
    _assert_service_unavailable(lambda: asyncio.run(ReconEngine().run(123)))


def test_aegis_recon_and_full_scan_routes_return_503() -> None:
    _assert_service_unavailable(lambda: asyncio.run(aegis_recon_route(123)))
    _assert_service_unavailable(lambda: asyncio.run(aegis_full_scan_route(123)))



def test_aegis_deep_study_is_blocked_before_http_probing() -> None:
    engine = DeepStudyEngine()

    _assert_service_unavailable(lambda: asyncio.run(engine.run(123)))



def test_legacy_scheduler_auto_validate_and_validate_stages_are_noops() -> None:
    scheduler = ScanScheduler.__new__(ScanScheduler)
    scheduler._last_run = {}

    asyncio.run(scheduler._stage_auto_validate())
    asyncio.run(scheduler._stage_validate())

    assert "auto_validate" in scheduler._last_run
    assert "validate" in scheduler._last_run
