"""No-network tests for persistent scope request preflight and audit provenance."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from core.scope_import.authorization import evaluate_request_preflight
from core.scope_import.review import finalize_scope_policy, record_asset_review
from database.db import Base
from database.models import User
from database.models_assets import Asset
from database.models_economic import Program, ScopeDocument, ScopeRequestAudit


def _fixture():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    session = factory()
    now = datetime.now(UTC)
    snapshot_hash = "a" * 64
    reviewer = User(
        username="preflight-reviewer",
        email="preflight-reviewer@example.test",
        password_hash="not-a-real-login-hash",
        is_active=True,
        email_verified=True,
    )
    program = Program(
        name="Preflight fixture",
        platform="hackerone",
        platform_program_id="preflight-fixture",
        program_url="https://hackerone.com/preflight-fixture",
        status="active",
        last_scope_hash=snapshot_hash,
        scope_state="imported_unverified",
        scope_source="hackerone_authenticated_api",
    )
    session.add_all([reviewer, program])
    session.flush()
    document = ScopeDocument(
        program_id=program.id,
        original_url=program.program_url,
        content_type="application/json",
        raw_text='{"fixture":true}',
        hash=snapshot_hash,
        assets_extracted="[]",
        changes_from_previous="{}",
        source_type="authenticated_api",
        source_version="test-provider-v1",
        scope_state="imported_unverified",
        is_complete=True,
        source_updated_at=now,
        fetched_at=now,
    )
    session.add(document)
    session.flush()
    asset = Asset(
        program_id=program.id,
        scope_document_id=document.id,
        external_asset_id="preflight-asset",
        asset_type="domain",
        value="api.example.test",
        is_active=False,
        is_in_scope=False,
        provider_in_scope=True,
        authorization_state="pending_review",
        source="hackerone_authenticated_api",
        confidence=0.0,
    )
    session.add(asset)
    session.commit()

    record_asset_review(
        session,
        program_id=program.id,
        scope_document_id=document.id,
        asset_id=asset.id,
        snapshot_hash=snapshot_hash,
        decision="include",
        reason="Provider explicitly marks the domain in scope for this test.",
        reviewer=reviewer,
    )
    policy = finalize_scope_policy(
        session,
        program_id=program.id,
        scope_document_id=document.id,
        snapshot_hash=snapshot_hash,
        reviewer=reviewer,
    )
    return engine, session, program.id, document.id, policy.id, now


def test_matching_target_is_only_preflight_allowed_and_never_network_authorized():
    engine, session, program_id, _document_id, policy_id, now = _fixture()
    try:
        result = evaluate_request_preflight(
            session,
            program_id=program_id,
            policy_version_id=policy_id,
            target_url="https://api.example.test/v1/status",
            method="GET",
            now=now,
        )
        session.commit()

        assert result.decision == "preflight_allowed"
        assert result.network_authorized is False
        audit = session.query(ScopeRequestAudit).filter_by(id=result.audit_id).one()
        assert audit.program_id == program_id
        assert audit.policy_version_id == policy_id
        assert audit.requested_program_id == program_id
        assert audit.requested_policy_version_id == policy_id
        assert audit.snapshot_hash == "a" * 64
        assert audit.policy_hash
        assert audit.target_url == "https://api.example.test/v1/status"
        assert audit.response_status_code is None
        assert audit.response_sha256 is None
        assert audit.evidence_ref is None
    finally:
        session.close()
        engine.dispose()


def test_out_of_scope_target_is_denied_and_audited():
    engine, session, program_id, _document_id, policy_id, now = _fixture()
    try:
        result = evaluate_request_preflight(
            session,
            program_id=program_id,
            policy_version_id=policy_id,
            target_url="https://outside.example.test/",
            method="GET",
            now=now,
        )
        session.commit()

        assert result.decision == "denied"
        assert "out of scope" in result.reason
        assert result.network_authorized is False
        assert session.query(ScopeRequestAudit).filter_by(id=result.audit_id, decision="denied").count() == 1
    finally:
        session.close()
        engine.dispose()


def test_mutating_method_is_denied_by_preflight_allowlist():
    engine, session, program_id, _document_id, policy_id, now = _fixture()
    try:
        result = evaluate_request_preflight(
            session,
            program_id=program_id,
            policy_version_id=policy_id,
            target_url="https://api.example.test/v1/status",
            method="POST",
            now=now,
        )
        session.commit()
        assert result.decision == "denied"
        assert "non-mutating" in result.reason
    finally:
        session.close()
        engine.dispose()


def test_expired_snapshot_is_denied():
    engine, session, program_id, document_id, policy_id, now = _fixture()
    try:
        document = session.query(ScopeDocument).filter_by(id=document_id).one()
        document.fetched_at = now - timedelta(days=2)
        session.commit()

        result = evaluate_request_preflight(
            session,
            program_id=program_id,
            policy_version_id=policy_id,
            target_url="https://api.example.test/",
            method="GET",
            now=now,
            max_snapshot_age=timedelta(days=1),
        )
        session.commit()
        assert result.decision == "denied"
        assert "expired" in result.reason
    finally:
        session.close()
        engine.dispose()


def test_redirect_destination_is_checked_again_and_chain_is_recorded():
    engine, session, program_id, _document_id, policy_id, now = _fixture()
    try:
        first = evaluate_request_preflight(
            session,
            program_id=program_id,
            policy_version_id=policy_id,
            target_url="https://api.example.test/start",
            method="GET",
            now=now,
        )
        session.flush()
        redirected = evaluate_request_preflight(
            session,
            program_id=program_id,
            policy_version_id=policy_id,
            target_url="https://outside.example.test/landing",
            method="GET",
            redirect_from_audit_id=first.audit_id,
            now=now + timedelta(seconds=1),
        )
        session.commit()

        assert first.decision == "preflight_allowed"
        assert redirected.decision == "denied"
        record = session.query(ScopeRequestAudit).filter_by(id=redirected.audit_id).one()
        assert record.redirect_from_audit_id == first.audit_id
    finally:
        session.close()
        engine.dispose()


def test_missing_policy_fails_closed_without_network_authorization():
    engine, session, program_id, _document_id, _policy_id, now = _fixture()
    try:
        result = evaluate_request_preflight(
            session,
            program_id=program_id,
            policy_version_id=999999,
            target_url="https://api.example.test/",
            method="GET",
            now=now,
        )
        session.commit()
        assert result.decision == "denied"
        assert result.network_authorized is False
        audit = session.query(ScopeRequestAudit).filter_by(id=result.audit_id).one()
        assert audit.policy_version_id is None
        assert audit.requested_policy_version_id == 999999
    finally:
        session.close()
        engine.dispose()



def test_missing_redirect_parent_is_denied_and_does_not_break_audit():
    engine, session, program_id, _document_id, policy_id, now = _fixture()
    try:
        result = evaluate_request_preflight(
            session,
            program_id=program_id,
            policy_version_id=policy_id,
            target_url="https://api.example.test/",
            method="GET",
            redirect_from_audit_id=999999,
            now=now,
        )
        session.commit()

        assert result.decision == "denied"
        assert "does not exist" in result.reason
        audit = session.query(ScopeRequestAudit).filter_by(id=result.audit_id).one()
        assert audit.redirect_from_audit_id is None
    finally:
        session.close()
        engine.dispose()
