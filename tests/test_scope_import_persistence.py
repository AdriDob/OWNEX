"""Persistence tests for authenticated scope snapshots (no real API/network calls)."""

from __future__ import annotations

import asyncio
import hashlib
import json
from datetime import UTC, datetime
from urllib.parse import urlparse

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from core.scope_import.providers import ProgramScopeData, ScopeAssetData
from core.scope_import.service import sync_scope_provider
from database.db import Base
from database.models_assets import Asset
from database.models_economic import Program, ScopeDocument


class FakeResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code

    def json(self):
        return self._payload


class FakeHackerOneClient:
    def __init__(self):
        self.asset_value = "https://api.example.test"
        self.status = 200
        self.calls = []

    async def get(self, url, *, params=None, headers=None, auth=None):
        path = urlparse(url).path
        self.calls.append((path, params or {}, headers or {}, auth))
        if self.status != 200:
            return FakeResponse({"errors": []}, status_code=self.status)
        if path == "/v1/hackers/programs":
            return FakeResponse({
                "data": [{
                    "id": "program-44",
                    "type": "program",
                    "attributes": {
                        "handle": "example-program",
                        "name": "Example Program",
                        "state": "public_mode",
                        "submission_state": "open",
                    },
                }]
            })
        if path == "/v1/hackers/programs/example-program":
            return FakeResponse({
                "data": {
                    "id": "program-44",
                    "attributes": {
                        "handle": "example-program",
                        "name": "Example Program",
                        "state": "public_mode",
                        "submission_state": "open",
                        "policy": "Only use assigned test accounts.",
                        "updated_at": "2026-12-01T00:00:00Z",
                    },
                }
            })
        if path.endswith("/structured_scopes"):
            return FakeResponse({
                "data": [{
                    "id": "asset-1",
                    "type": "structured_scope",
                    "attributes": {
                        "asset_type": "URL",
                        "asset_identifier": self.asset_value,
                        "eligible_for_bounty": True,
                        "eligible_for_submission": True,
                        "instruction": "Use test accounts only.",
                        "max_severity": "high",
                    },
                }]
            })
        if path.endswith("/scope_exclusions"):
            return FakeResponse({"data": []})
        raise AssertionError(f"Unexpected request path: {path}")


def _session_factory(tmp_path):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False), engine


def test_provider_scope_is_persisted_as_pending_unverified_and_inactive(tmp_path) -> None:
    factory, engine = _session_factory(tmp_path)
    client = FakeHackerOneClient()
    try:
        result = asyncio.run(sync_scope_provider(
            "hackerone",
            credentials={"api_username": "tester", "api_token": "do-not-store-me"},
            client=client,
            session_factory=factory,
        ))

        assert result["retrieved_programs"] == 1
        assert result["imported"] == 1
        assert result["unchanged"] == 0
        assert result["authorization_enabled"] is False
        assert result["assets_stored"] == 1

        session = factory()
        try:
            program = session.query(Program).filter_by(platform_program_id="example-program").one()
            snapshot = session.query(ScopeDocument).filter_by(program_id=program.id).one()
            asset = session.query(Asset).filter_by(program_id=program.id).one()

            assert program.scope_state == "imported_unverified"
            assert program.scope_source == "hackerone_authenticated_api"
            assert program.status == "active"
            assert snapshot.source_type == "authenticated_api"
            assert snapshot.source_version == "hacker-api-v1"
            assert snapshot.scope_state == "imported_unverified"
            assert snapshot.is_complete is True
            assert len(snapshot.hash) == 64
            raw = json.loads(snapshot.raw_text)
            assert raw["provider"] == "hackerone"
            assert "scope" in raw

            assert asset.scope_document_id == snapshot.id
            assert asset.value == "https://api.example.test"
            assert asset.provider_in_scope is True
            assert asset.eligible_for_bounty is True
            assert asset.eligible_for_submission is True
            assert asset.is_in_scope is False
            assert asset.is_active is False
            assert asset.authorization_state == "pending_review"
            assert asset.last_verified_at is None

            # API credentials must never be copied into snapshots or program data.
            assert "do-not-store-me" not in snapshot.raw_text
            assert "do-not-store-me" not in (program.platform_data or "")
            assert "HackerOne report/category exclusions" in program.provider_exclusions_text
            assert "HackerOne report/category exclusions" not in (program.exclusions_text or "")
        finally:
            session.close()
    finally:
        engine.dispose()


def test_repeated_identical_import_is_idempotent_and_changed_scope_is_snapshotted(tmp_path) -> None:
    factory, engine = _session_factory(tmp_path)
    client = FakeHackerOneClient()
    try:
        first = asyncio.run(sync_scope_provider(
            "hackerone",
            credentials={"api_username": "tester", "api_token": "token"},
            client=client,
            session_factory=factory,
        ))
        second = asyncio.run(sync_scope_provider(
            "hackerone",
            credentials={"api_username": "tester", "api_token": "token"},
            client=client,
            session_factory=factory,
        ))
        assert first["imported"] == 1
        assert second["unchanged"] == 1

        session = factory()
        try:
            previous_asset = session.query(Asset).filter_by(value="https://api.example.test").one()
            # Simulate a previously reviewed row; a newer provider snapshot
            # must invalidate it until reviewed again.
            previous_asset.is_active = True
            previous_asset.is_in_scope = True
            previous_asset.authorization_state = "authorized"
            session.commit()
        finally:
            session.close()

        client.asset_value = "https://new-api.example.test"
        third = asyncio.run(sync_scope_provider(
            "hackerone",
            credentials={"api_username": "tester", "api_token": "token"},
            client=client,
            session_factory=factory,
        ))
        assert third["imported"] == 1

        session = factory()
        try:
            assert session.query(Program).count() == 1
            assert session.query(ScopeDocument).count() == 2
            assert session.query(Asset).count() == 2
            latest = session.query(ScopeDocument).order_by(ScopeDocument.id.desc()).first()
            diff = json.loads(latest.changes_from_previous)
            assert diff["has_changes"] is True
            assert diff["has_asset_changes"] is True
            assert any(item["value"] == "https://new-api.example.test" for item in diff["added"])
            assert any(item["value"] == "https://api.example.test" for item in diff["removed"])
            previous_asset = session.query(Asset).filter_by(value="https://api.example.test").one()
            new_asset = session.query(Asset).filter_by(value="https://new-api.example.test").one()
            assert previous_asset.is_active is False
            assert previous_asset.is_in_scope is False
            assert previous_asset.authorization_state == "superseded_by_new_snapshot"
            assert new_asset.is_active is False
            assert new_asset.is_in_scope is False
            assert new_asset.authorization_state == "pending_review"
        finally:
            session.close()
    finally:
        engine.dispose()


def test_incomplete_provider_snapshot_is_retained_but_not_usable(tmp_path, monkeypatch) -> None:

    factory, engine = _session_factory(tmp_path)
    incomplete = ProgramScopeData(
        platform="bugcrowd",
        platform_program_id="bc-incomplete",
        name="Incomplete Program",
        handle="incomplete",
        program_url="https://bugcrowd.com/incomplete",
        description="",
        platform_status="open",
        private=False,
        source_version="test-incomplete",
        source_updated_at=datetime.now(UTC),
        policy_text="",
        assets=[],
        raw_program={"id": "bc-incomplete"},
        raw_scope={"partial": True},
        complete=False,
        completeness_notes=("targets were not fully returned",),
    )

    class FakeProvider:
        async def fetch_programs(self, limit: int):
            return [incomplete]

    monkeypatch.setattr(
        "core.scope_import.service.make_scope_provider",
        lambda platform, credentials, client=None: FakeProvider(),
    )
    try:
        result = asyncio.run(sync_scope_provider(
            "bugcrowd",
            credentials={"api_username": "researcher", "api_token": "token"},
            session_factory=factory,
        ))
        assert result["incomplete"] == 1
        assert result["authorization_enabled"] is False

        session = factory()
        try:
            program = session.query(Program).filter_by(platform_program_id="bc-incomplete").one()
            snapshot = session.query(ScopeDocument).filter_by(program_id=program.id).one()
            assert program.scope_state == "imported_incomplete"
            assert snapshot.scope_state == "imported_incomplete"
            assert snapshot.is_complete is False
            assert session.query(Asset).filter_by(program_id=program.id).count() == 0
        finally:
            session.close()
    finally:
        engine.dispose()


def test_intigriti_import_requires_researcher_token_before_opening_database() -> None:
    def forbidden_session_factory():
        raise AssertionError("database must not be opened without the researcher PAT")

    try:
        asyncio.run(sync_scope_provider(
            "intigriti",
            credentials={"api_key": "legacy-company-key"},
            session_factory=forbidden_session_factory,
        ))
    except Exception as exc:
        assert "INTIGRITI_RESEARCHER_TOKEN" in str(exc)
    else:
        raise AssertionError("expected missing researcher PAT")


def test_missing_credentials_fail_before_opening_database() -> None:
    def forbidden_session_factory():
        raise AssertionError("database must not be opened when credentials are missing")

    try:
        asyncio.run(sync_scope_provider(
            "hackerone",
            credentials={},
            session_factory=forbidden_session_factory,
        ))
    except Exception as exc:
        assert "HACKERONE_API_USERNAME" in str(exc)
        assert "HACKERONE_API_TOKEN" in str(exc)
    else:
        raise AssertionError("expected missing credential error")



def test_provider_upsert_matches_existing_program_by_exact_url_when_names_duplicate(tmp_path, monkeypatch) -> None:

    factory, engine = _session_factory(tmp_path)
    session = factory()
    try:
        first = Program(
            name="Same Name",
            platform="hackerone",
            program_url="https://hackerone.com/first",
            status="unknown",
        )
        second = Program(
            name="Same Name",
            platform="hackerone",
            program_url="https://hackerone.com/second",
            status="unknown",
        )
        session.add_all([first, second])
        session.commit()
        first_id, second_id = first.id, second.id
    finally:
        session.close()

    imported = ProgramScopeData(
        platform="hackerone",
        platform_program_id="second-handle",
        name="Same Name",
        handle="second-handle",
        program_url="https://hackerone.com/second",
        description="",
        platform_status="open",
        private=False,
        source_version="test",
        source_updated_at=datetime.now(UTC),
        policy_text="",
        assets=[],
        raw_program={"id": "program-2"},
        raw_scope={"structured_scopes": []},
        complete=False,
    )

    class FakeProvider:
        async def fetch_programs(self, limit: int):
            return [imported]

    monkeypatch.setattr(
        "core.scope_import.service.make_scope_provider",
        lambda platform, credentials, client=None: FakeProvider(),
    )
    try:
        result = asyncio.run(sync_scope_provider(
            "hackerone",
            credentials={"api_username": "researcher", "api_token": "test-token"},
            session_factory=factory,
        ))
        assert result["retrieved_programs"] == 1
        session = factory()
        try:
            programs = session.query(Program).filter_by(platform="hackerone").all()
            assert len(programs) == 2
            first_after = session.query(Program).filter_by(id=first_id).one()
            second_after = session.query(Program).filter_by(id=second_id).one()
            assert first_after.platform_program_id is None
            assert second_after.platform_program_id == "second-handle"
            assert second_after.scope_state == "imported_incomplete"
        finally:
            session.close()
    finally:
        engine.dispose()



def test_import_revokes_legacy_assets_without_provider_snapshot_provenance(tmp_path) -> None:
    factory, engine = _session_factory(tmp_path)
    client = FakeHackerOneClient()
    session = factory()
    try:
        program = Program(
            name="Example Program",
            platform="hackerone",
            platform_program_id="example-program",
            program_url="https://hackerone.com/example-program",
            status="active",
            scope_state="discovery_only",
        )
        session.add(program)
        session.flush()
        legacy_asset = Asset(
            program_id=program.id,
            asset_type="domain",
            value="legacy.example.test",
            is_active=True,
            is_in_scope=True,
            provider_in_scope=True,
            authorization_state="authorized",
            source="public_catalog",
            confidence=0.9,
        )
        session.add(legacy_asset)
        session.commit()
        legacy_asset_id = legacy_asset.id
    finally:
        session.close()

    try:
        result = asyncio.run(sync_scope_provider(
            "hackerone",
            credentials={"api_username": "tester", "api_token": "token"},
            client=client,
            session_factory=factory,
        ))
        assert result["imported"] == 1

        session = factory()
        try:
            legacy = session.query(Asset).filter_by(id=legacy_asset_id).one()
            assert legacy.scope_document_id is None
            assert legacy.is_active is False
            assert legacy.is_in_scope is False
            assert legacy.provider_in_scope is None
            assert legacy.authorization_state == "legacy_unverified"
        finally:
            session.close()
    finally:
        engine.dispose()



def test_intigriti_researcher_scope_persists_as_pending_review(tmp_path, monkeypatch) -> None:

    factory, engine = _session_factory(tmp_path)
    data = ProgramScopeData(
        platform="intigriti",
        platform_program_id="f2f7c29e-1d01-4f09-9e1d-3458c3a2a111",
        name="Acme",
        handle="acme",
        program_url="https://app.intigriti.com/programs/acme",
        description="",
        platform_status="Open",
        private=False,
        source_version="intigriti-researcher-api-v1.0-beta",
        source_updated_at=datetime.now(UTC),
        policy_text="Only use researcher accounts.",
        assets=[
            ScopeAssetData(
                source_id="domain-1",
                asset_type="domain",
                value="api.acme.example",
                provider_in_scope=True,
                instruction="Intigriti bounty tier: High",
            )
        ],
        raw_program={"id": "f2f7c29e-1d01-4f09-9e1d-3458c3a2a111"},
        raw_scope={"domains_version": {"id": "domains-v1"}, "rules_version": {"id": "rules-v1"}},
        complete=True,
    )

    class FakeProvider:
        async def fetch_programs(self, limit: int):
            return [data]

    monkeypatch.setattr(
        "core.scope_import.service.make_scope_provider",
        lambda platform, credentials, client=None: FakeProvider(),
    )
    try:
        result = asyncio.run(sync_scope_provider(
            "intigriti",
            credentials={"researcher_token": "researcher-pat"},
            session_factory=factory,
        ))
        assert result["imported"] == 1
        assert result["authorization_enabled"] is False

        session = factory()
        try:
            program = session.query(Program).filter_by(platform_program_id=data.platform_program_id).one()
            asset = session.query(Asset).filter_by(program_id=program.id).one()
            snapshot = session.query(ScopeDocument).filter_by(program_id=program.id).one()
            assert program.scope_state == "imported_unverified"
            assert program.scope_source == "intigriti_authenticated_api"
            assert snapshot.source_version == "intigriti-researcher-api-v1.0-beta"
            assert asset.value == "api.acme.example"
            assert asset.provider_in_scope is True
            assert asset.eligible_for_bounty is None
            assert asset.is_in_scope is False
            assert asset.is_active is False
            assert asset.authorization_state == "pending_review"
        finally:
            session.close()
    finally:
        engine.dispose()



def test_legacy_program_hash_without_authenticated_snapshot_is_not_idempotent(tmp_path, monkeypatch) -> None:
    data = ProgramScopeData(
        platform="hackerone",
        platform_program_id="legacy-handle",
        name="Legacy Program",
        handle="legacy-handle",
        program_url="https://hackerone.com/legacy-handle",
        description="",
        platform_status="open",
        private=False,
        source_version="hacker-api-v1",
        source_updated_at=None,
        policy_text="Use designated test accounts.",
        assets=[
            ScopeAssetData(
                source_id="scope-legacy-1",
                asset_type="domain",
                value="api.legacy.example",
                provider_in_scope=True,
            )
        ],
        raw_program={
            "id": "legacy-handle",
            "attributes": {"handle": "legacy-handle", "name": "Legacy Program"},
        },
        raw_scope={
            "structured_scopes": [{
                "id": "scope-legacy-1",
                "attributes": {
                    "asset_type": "DOMAIN",
                    "asset_identifier": "api.legacy.example",
                },
            }]
        },
        complete=True,
    )
    raw_snapshot = {
        "provider": data.platform,
        "source_version": data.source_version,
        "program": data.raw_program,
        "scope": data.raw_scope,
    }
    raw_text = json.dumps(raw_snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    legacy_hash = hashlib.sha256(raw_text.encode("utf-8")).hexdigest()

    factory, engine = _session_factory(tmp_path)
    session = factory()
    try:
        program = Program(
            name=data.name,
            platform=data.platform,
            platform_program_id=None,
            program_url=data.program_url,
            status="active",
            scope_state="discovery_only",
            last_scope_hash=legacy_hash,
        )
        session.add(program)
        session.commit()
        legacy_program_id = program.id
        assert session.query(ScopeDocument).filter_by(program_id=legacy_program_id).count() == 0
    finally:
        session.close()

    class FakeProvider:
        async def fetch_programs(self, limit: int):
            return [data]

    monkeypatch.setattr(
        "core.scope_import.service.make_scope_provider",
        lambda platform, credentials, client=None: FakeProvider(),
    )
    try:
        result = asyncio.run(sync_scope_provider(
            "hackerone",
            credentials={"api_username": "researcher", "api_token": "test-token"},
            session_factory=factory,
        ))
        assert result["imported"] == 1
        assert result["unchanged"] == 0

        session = factory()
        try:
            program = session.query(Program).filter_by(id=legacy_program_id).one()
            snapshot = session.query(ScopeDocument).filter_by(program_id=legacy_program_id).one()
            asset = session.query(Asset).filter_by(program_id=legacy_program_id).one()
            assert snapshot.source_type == "authenticated_api"
            assert snapshot.hash == legacy_hash
            assert program.scope_state == "imported_unverified"
            assert program.last_scope_hash == snapshot.hash
            assert asset.scope_document_id == snapshot.id
            assert asset.is_in_scope is False
            assert asset.is_active is False
            assert asset.authorization_state == "pending_review"
        finally:
            session.close()
    finally:
        engine.dispose()
