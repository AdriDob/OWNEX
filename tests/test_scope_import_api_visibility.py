"""Scope provenance fields remain visible through the existing economic read API."""

from __future__ import annotations

from types import SimpleNamespace

from api.routers.economic import _program_to_out, _scope_to_out

def test_program_output_exposes_scope_state_separately_from_platform_status() -> None:
    program = SimpleNamespace(
        id=1,
        name="Example",
        platform="hackerone",
        platform_program_id="example",
        program_url="https://hackerone.com/example",
        private=False,
        status="active",
        scope_summary="policy",
        rewards_text=None,
        exclusions_text="user-maintained asset exclusions",
        provider_exclusions_text="HackerOne report/category exclusions (not out-of-scope assets): Physical attacks",
        policy_text="policy",
        technologies=None,
        assets="[]",
        orion_score=1.2,
        priority="medium",
        total_reports=0,
        confirmed_reports=0,
        total_earned=0.0,
        total_hours_spent=0.0,
        last_scope_fetch=None,
        scope_state="imported_unverified",
        scope_source="hackerone_authenticated_api",
        created_at=None,
        updated_at=None,
    )

    result = _program_to_out(program)

    assert result.status == "active"
    assert result.scope_state == "imported_unverified"
    assert result.scope_source == "hackerone_authenticated_api"
    assert result.exclusions_text == "user-maintained asset exclusions"
    assert result.provider_exclusions_text.startswith("HackerOne report/category exclusions")

def test_scope_document_output_exposes_source_and_completeness() -> None:
    doc = SimpleNamespace(
        id=22,
        program_id=1,
        original_url="https://hackerone.com/example",
        content_type="application/json",
        summary="Provider scope snapshot",
        hash="a" * 64,
        assets_extracted="[]",
        changes_from_previous="{}",
        source_type="authenticated_api",
        source_version="hacker-api-v1",
        scope_state="imported_incomplete",
        is_complete=False,
        source_updated_at=None,
        fetched_at=None,
        created_at=None,
    )

    result = _scope_to_out(doc)

    assert result.source_type == "authenticated_api"
    assert result.source_version == "hacker-api-v1"
    assert result.scope_state == "imported_incomplete"
    assert result.is_complete is False

def test_intigriti_scope_sync_returns_not_implemented_without_researcher_api_contract() -> None:
    import asyncio

    import pytest
    from fastapi import HTTPException

    from api.routers.scope_import import sync_program_scopes

    with pytest.raises(HTTPException) as exc:
        asyncio.run(sync_program_scopes("intigriti", limit=10))

    assert exc.value.status_code == 501
    assert "Company Admin credentials" in exc.value.detail

def test_hackerone_scope_sync_requires_researcher_credentials(monkeypatch) -> None:
    import asyncio

    import pytest
    from fastapi import HTTPException

    from api.routers.scope_import import sync_program_scopes

    monkeypatch.setattr(
        "core.scope_import.service.get_platform_credentials",
        lambda platform: {},
    )
    with pytest.raises(HTTPException) as exc:
        asyncio.run(sync_program_scopes("hackerone", limit=10))

    assert exc.value.status_code == 400
    assert "HACKERONE_API_USERNAME" in exc.value.detail
    assert "HACKERONE_API_TOKEN" in exc.value.detail
