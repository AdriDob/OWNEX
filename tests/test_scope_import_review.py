"""Persistence and fail-closed tests for human-reviewed scope policies."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from core.scope_import.review import (
    ScopeReviewError,
    finalize_scope_policy,
    get_scope_review_state,
    materialize_reviewed_policy,
    record_asset_review,
)
from database.db import Base
from database.models import User
from database.models_assets import Asset
from database.models_economic import (
    Program,
    ScopeDocument,
    ScopePolicyVersion,
    ScopeReviewDecision,
)


def _database():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False), engine


def _review_fixture(factory, *, provider_flag: bool | None = True, second_asset: bool = True):
    session = factory()
    now = datetime.now(UTC)
    snapshot_hash = "a" * 64
    user = User(
        username="reviewer",
        email="reviewer@example.test",
        password_hash="not-a-real-login-hash",
        is_active=True,
        email_verified=True,
    )
    program = Program(
        name="Review Fixture",
        platform="hackerone",
        platform_program_id="review-fixture",
        program_url="https://hackerone.com/review-fixture",
        status="active",
        last_scope_hash=snapshot_hash,
        scope_state="imported_unverified",
        scope_source="hackerone_authenticated_api",
    )
    session.add_all([user, program])
    session.flush()
    document = ScopeDocument(
        program_id=program.id,
        original_url=program.program_url,
        content_type="application/json",
        raw_text='{"source":"test-fixture"}',
        summary="Test scope snapshot",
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
    first = Asset(
        program_id=program.id,
        scope_document_id=document.id,
        external_asset_id="asset-one",
        asset_type="domain",
        value="api.example.test",
        is_active=False,
        is_in_scope=False,
        provider_in_scope=provider_flag,
        authorization_state="pending_review",
        source="hackerone_authenticated_api",
        confidence=0.0,
    )
    session.add(first)
    second = None
    if second_asset:
        second = Asset(
            program_id=program.id,
            scope_document_id=document.id,
            external_asset_id="asset-two",
            asset_type="url",
            value="https://app.example.test/portal",
            is_active=False,
            is_in_scope=False,
            provider_in_scope=True,
            authorization_state="pending_review",
            source="hackerone_authenticated_api",
            confidence=0.0,
        )
        session.add(second)
    session.commit()
    values = {
        "user_id": user.id,
        "program_id": program.id,
        "document_id": document.id,
        "first_asset_id": first.id,
        "second_asset_id": second.id if second else None,
        "snapshot_hash": snapshot_hash,
    }
    session.close()
    return values


def test_include_requires_explicit_provider_in_scope_flag():
    factory, engine = _database()
    values = _review_fixture(factory, provider_flag=None, second_asset=False)
    try:
        session = factory()
        try:
            user = session.query(User).filter_by(id=values["user_id"]).one()
            with pytest.raises(ScopeReviewError) as exc:
                record_asset_review(
                    session,
                    program_id=values["program_id"],
                    scope_document_id=values["document_id"],
                    asset_id=values["first_asset_id"],
                    snapshot_hash=values["snapshot_hash"],
                    decision="include",
                    reason="Manual review attempted to include an unknown provider flag.",
                    reviewer=user,
                )
            assert exc.value.status_code == 409
            assert session.query(ScopeReviewDecision).count() == 0
        finally:
            session.close()
    finally:
        engine.dispose()


def test_review_requires_exact_current_snapshot_hash():
    factory, engine = _database()
    values = _review_fixture(factory, second_asset=False)
    try:
        session = factory()
        try:
            user = session.query(User).filter_by(id=values["user_id"]).one()
            with pytest.raises(ScopeReviewError, match="Snapshot hash mismatch"):
                record_asset_review(
                    session,
                    program_id=values["program_id"],
                    scope_document_id=values["document_id"],
                    asset_id=values["first_asset_id"],
                    snapshot_hash="b" * 64,
                    decision="include",
                    reason="Current scope was checked against a stale client digest.",
                    reviewer=user,
                )
            assert session.query(ScopeReviewDecision).count() == 0
        finally:
            session.close()
    finally:
        engine.dispose()


def test_policy_cannot_be_finalized_until_every_asset_has_a_decision():
    factory, engine = _database()
    values = _review_fixture(factory)
    try:
        session = factory()
        try:
            user = session.query(User).filter_by(id=values["user_id"]).one()
            record_asset_review(
                session,
                program_id=values["program_id"],
                scope_document_id=values["document_id"],
                asset_id=values["first_asset_id"],
                snapshot_hash=values["snapshot_hash"],
                decision="include",
                reason="Provider scope and asset identity were reviewed manually.",
                reviewer=user,
            )
            with pytest.raises(ScopeReviewError, match="All assets require"):
                finalize_scope_policy(
                    session,
                    program_id=values["program_id"],
                    scope_document_id=values["document_id"],
                    snapshot_hash=values["snapshot_hash"],
                    reviewer=user,
                )
            assert session.query(ScopePolicyVersion).count() == 0
        finally:
            session.close()
    finally:
        engine.dispose()


def test_finalized_policy_is_versioned_but_not_loaded_or_activated():
    factory, engine = _database()
    values = _review_fixture(factory)
    try:
        session = factory()
        try:
            user = session.query(User).filter_by(id=values["user_id"]).one()
            record_asset_review(
                session,
                program_id=values["program_id"],
                scope_document_id=values["document_id"],
                asset_id=values["first_asset_id"],
                snapshot_hash=values["snapshot_hash"],
                decision="include",
                reason="Provider explicitly marked this domain in scope.",
                reviewer=user,
            )
            record_asset_review(
                session,
                program_id=values["program_id"],
                scope_document_id=values["document_id"],
                asset_id=values["second_asset_id"],
                snapshot_hash=values["snapshot_hash"],
                decision="exclude",
                reason="This URL is excluded by the human reviewer.",
                reviewer=user,
            )

            state = get_scope_review_state(session, values["program_id"], values["document_id"])
            assert state["reviewed_count"] == 2
            assert state["pending_count"] == 0
            assert state["finalizable"] is True
            assert state["authorization_enabled"] is False

            policy = finalize_scope_policy(
                session,
                program_id=values["program_id"],
                scope_document_id=values["document_id"],
                snapshot_hash=values["snapshot_hash"],
                reviewer=user,
            )
            payload = json.loads(policy.policy_json)
            assert policy.version == 1
            assert policy.status == "approved_not_enforced"
            assert len(policy.policy_hash) == 64
            assert payload["snapshot_hash"] == values["snapshot_hash"]
            assert payload["rules"] == [
                {
                    "asset_id": values["first_asset_id"],
                    "asset_type": "domain",
                    "description": "Provider explicitly marked this domain in scope.",
                    "is_in_scope": True,
                    "pattern": "api.example.test",
                    "provider_in_scope": True,
                },
                {
                    "asset_id": values["second_asset_id"],
                    "asset_type": "url",
                    "description": "This URL is excluded by the human reviewer.",
                    "is_in_scope": False,
                    "pattern": "https://app.example.test/portal",
                    "provider_in_scope": True,
                },
            ]

            program = session.query(Program).filter_by(id=values["program_id"]).one()
            assets = session.query(Asset).filter_by(program_id=program.id).all()
            assert program.scope_state == "reviewed_not_enforced"
            assert all(asset.is_in_scope is False for asset in assets)
            assert all(asset.is_active is False for asset in assets)
            assert session.query(ScopeReviewDecision).count() == 2
            assert session.query(ScopePolicyVersion).count() == 1
            assert policy.status != "active"
        finally:
            session.close()
    finally:
        engine.dispose()


def test_review_decisions_are_append_only_and_latest_decision_wins():
    factory, engine = _database()
    values = _review_fixture(factory, second_asset=False)
    try:
        session = factory()
        try:
            user = session.query(User).filter_by(id=values["user_id"]).one()
            for decision, reason in (
                ("include", "Initially accepted after checking provider scope."),
                ("exclude", "Second review found a policy exception; do not include."),
            ):
                record_asset_review(
                    session,
                    program_id=values["program_id"],
                    scope_document_id=values["document_id"],
                    asset_id=values["first_asset_id"],
                    snapshot_hash=values["snapshot_hash"],
                    decision=decision,
                    reason=reason,
                    reviewer=user,
                )

            assert session.query(ScopeReviewDecision).count() == 2
            state = get_scope_review_state(session, values["program_id"], values["document_id"])
            review = state["assets"][0]["review"]
            assert review["decision"] == "exclude"
            assert review["reason"].startswith("Second review")
        finally:
            session.close()
    finally:
        engine.dispose()


def test_stale_snapshot_cannot_be_reviewed_after_new_document_arrives():
    factory, engine = _database()
    values = _review_fixture(factory, second_asset=False)
    session = factory()
    try:
        old_document = session.query(ScopeDocument).filter_by(id=values["document_id"]).one()
        program = session.query(Program).filter_by(id=values["program_id"]).one()
        now = datetime.now(UTC)
        new_hash = "c" * 64
        new_document = ScopeDocument(
            program_id=program.id,
            original_url=program.program_url,
            content_type="application/json",
            raw_text='{"source":"new-snapshot"}',
            summary="Newer scope snapshot",
            hash=new_hash,
            assets_extracted="[]",
            changes_from_previous="{}",
            source_type="authenticated_api",
            source_version="test-provider-v2",
            scope_state="imported_unverified",
            is_complete=True,
            fetched_at=now,
        )
        session.add(new_document)
        session.flush()
        program.last_scope_hash = new_hash
        session.commit()

        user = session.query(User).filter_by(id=values["user_id"]).one()
        with pytest.raises(ScopeReviewError, match="stale"):
            record_asset_review(
                session,
                program_id=program.id,
                scope_document_id=old_document.id,
                asset_id=values["first_asset_id"],
                snapshot_hash=values["snapshot_hash"],
                decision="include",
                reason="This decision belongs to an obsolete provider snapshot.",
                reviewer=user,
            )
    finally:
        session.close()
        engine.dispose()



def test_incomplete_snapshot_is_visible_but_cannot_be_reviewed(tmp_path):
    factory, engine = _database()
    values = _review_fixture(factory, second_asset=False)
    session = factory()
    try:
        document = session.query(ScopeDocument).filter_by(id=values["document_id"]).one()
        document.is_complete = False
        document.scope_state = "imported_incomplete"
        session.commit()

        state = get_scope_review_state(session, values["program_id"], values["document_id"])
        assert state["is_complete"] is False
        assert state["reviewable"] is False
        assert state["finalizable"] is False
        assert state["authorization_enabled"] is False

        user = session.query(User).filter_by(id=values["user_id"]).one()
        with pytest.raises(ScopeReviewError, match="incomplete"):
            record_asset_review(
                session,
                program_id=values["program_id"],
                scope_document_id=values["document_id"],
                asset_id=values["first_asset_id"],
                snapshot_hash=values["snapshot_hash"],
                decision="exclude",
                reason="This snapshot is incomplete and should not be approved.",
                reviewer=user,
            )
    finally:
        session.close()
        engine.dispose()



def test_new_human_decision_invalidates_compiled_policy_until_refinalized():
    factory, engine = _database()
    values = _review_fixture(factory)
    try:
        session = factory()
        try:
            user = session.query(User).filter_by(id=values["user_id"]).one()
            record_asset_review(
                session,
                program_id=values["program_id"],
                scope_document_id=values["document_id"],
                asset_id=values["first_asset_id"],
                snapshot_hash=values["snapshot_hash"],
                decision="include",
                reason="Provider explicitly marked this domain in scope.",
                reviewer=user,
            )
            record_asset_review(
                session,
                program_id=values["program_id"],
                scope_document_id=values["document_id"],
                asset_id=values["second_asset_id"],
                snapshot_hash=values["snapshot_hash"],
                decision="exclude",
                reason="This URL is excluded by the human reviewer.",
                reviewer=user,
            )
            first_policy = finalize_scope_policy(
                session,
                program_id=values["program_id"],
                scope_document_id=values["document_id"],
                snapshot_hash=values["snapshot_hash"],
                reviewer=user,
            )
            assert first_policy.status == "approved_not_enforced"

            record_asset_review(
                session,
                program_id=values["program_id"],
                scope_document_id=values["document_id"],
                asset_id=values["first_asset_id"],
                snapshot_hash=values["snapshot_hash"],
                decision="exclude",
                reason="Re-review withdrew the previous inclusion decision.",
                reviewer=user,
            )
            session.refresh(first_policy)
            assert first_policy.status == "invalidated"
            assert first_policy.invalidated_at is not None
            program = session.query(Program).filter_by(id=values["program_id"]).one()
            assert program.scope_state == "review_in_progress"

            # The latest decision excluded the only provider-in-scope asset.
            # A policy with zero inclusions must remain non-finalizable.
            with pytest.raises(ScopeReviewError, match="At least one provider-in-scope asset"):
                finalize_scope_policy(
                    session,
                    program_id=values["program_id"],
                    scope_document_id=values["document_id"],
                    snapshot_hash=values["snapshot_hash"],
                    reviewer=user,
                )
            session.refresh(first_policy)
            assert first_policy.status == "invalidated"
            assert program.scope_state == "review_in_progress"
        finally:
            session.close()
    finally:
        engine.dispose()



def test_materialize_policy_checks_digest_and_does_not_register_enforcer():
    from cores.scope_enforcement import ScopeEnforcer

    factory, engine = _database()
    values = _review_fixture(factory, second_asset=False)
    try:
        session = factory()
        try:
            user = session.query(User).filter_by(id=values["user_id"]).one()
            record_asset_review(
                session,
                program_id=values["program_id"],
                scope_document_id=values["document_id"],
                asset_id=values["first_asset_id"],
                snapshot_hash=values["snapshot_hash"],
                decision="include",
                reason="Provider explicitly marked this domain in scope.",
                reviewer=user,
            )
            policy = finalize_scope_policy(
                session,
                program_id=values["program_id"],
                scope_document_id=values["document_id"],
                snapshot_hash=values["snapshot_hash"],
                reviewer=user,
            )
            materialized = materialize_reviewed_policy(session, policy.id)
            assert materialized.program_id == str(values["program_id"])
            assert materialized.version == 1
            assert len(materialized.rules) == 1
            assert materialized.rules[0].is_in_scope is True

            # Materialization is a read/validation operation, not activation.
            isolated_enforcer = ScopeEnforcer()
            assert isolated_enforcer.get_policy(str(values["program_id"])) is None

            policy.policy_json += " "
            session.commit()
            with pytest.raises(ScopeReviewError, match="integrity check failed"):
                materialize_reviewed_policy(session, policy.id)
        finally:
            session.close()
    finally:
        engine.dispose()


def test_materialize_policy_rejects_policy_for_noncurrent_snapshot():
    factory, engine = _database()
    values = _review_fixture(factory, second_asset=False)
    session = factory()
    try:
        user = session.query(User).filter_by(id=values["user_id"]).one()
        record_asset_review(
            session,
            program_id=values["program_id"],
            scope_document_id=values["document_id"],
            asset_id=values["first_asset_id"],
            snapshot_hash=values["snapshot_hash"],
            decision="include",
            reason="Provider explicitly marked this domain in scope.",
            reviewer=user,
        )
        policy = finalize_scope_policy(
            session,
            program_id=values["program_id"],
            scope_document_id=values["document_id"],
            snapshot_hash=values["snapshot_hash"],
            reviewer=user,
        )
        program = session.query(Program).filter_by(id=values["program_id"]).one()
        now = datetime.now(UTC)
        new_hash = "d" * 64
        newer_document = ScopeDocument(
            program_id=program.id,
            original_url=program.program_url,
            content_type="application/json",
            raw_text='{"source":"newer-snapshot"}',
            summary="Newer scope snapshot",
            hash=new_hash,
            assets_extracted="[]",
            changes_from_previous="{}",
            source_type="authenticated_api",
            source_version="test-provider-v2",
            scope_state="imported_unverified",
            is_complete=True,
            fetched_at=now,
        )
        session.add(newer_document)
        session.flush()
        program.last_scope_hash = new_hash
        session.commit()

        with pytest.raises(ScopeReviewError, match="stale"):
            materialize_reviewed_policy(session, policy.id)
    finally:
        session.close()
        engine.dispose()


def test_service_rejects_inactive_reviewer_even_without_http_endpoint():
    factory, engine = _database()
    values = _review_fixture(factory, second_asset=False)
    session = factory()
    try:
        user = session.query(User).filter_by(id=values["user_id"]).one()
        user.is_active = False
        session.commit()

        with pytest.raises(ScopeReviewError, match="active, email-verified"):
            record_asset_review(
                session,
                program_id=values["program_id"],
                scope_document_id=values["document_id"],
                asset_id=values["first_asset_id"],
                snapshot_hash=values["snapshot_hash"],
                decision="include",
                reason="Provider explicitly marked this domain in scope.",
                reviewer=user,
            )
        assert session.query(ScopeReviewDecision).count() == 0
    finally:
        session.close()
        engine.dispose()


def test_service_rejects_unverified_reviewer_at_finalization_boundary():
    factory, engine = _database()
    values = _review_fixture(factory)
    session = factory()
    try:
        user = session.query(User).filter_by(id=values["user_id"]).one()
        user.email_verified = False
        session.commit()

        with pytest.raises(ScopeReviewError, match="active, email-verified"):
            finalize_scope_policy(
                session,
                program_id=values["program_id"],
                scope_document_id=values["document_id"],
                snapshot_hash=values["snapshot_hash"],
                reviewer=user,
            )
        assert session.query(ScopePolicyVersion).count() == 0
    finally:
        session.close()
        engine.dispose()



def test_policy_finalization_fails_when_an_exclusion_type_cannot_be_represented():
    factory, engine = _database()
    values = _review_fixture(factory)
    session = factory()
    try:
        user = session.query(User).filter_by(id=values["user_id"]).one()
        second_asset = session.query(Asset).filter_by(id=values["second_asset_id"]).one()
        second_asset.asset_type = "unrecognized_provider_asset"
        session.commit()

        record_asset_review(
            session,
            program_id=values["program_id"],
            scope_document_id=values["document_id"],
            asset_id=values["first_asset_id"],
            snapshot_hash=values["snapshot_hash"],
            decision="include",
            reason="Provider explicitly marked this domain in scope.",
            reviewer=user,
        )
        record_asset_review(
            session,
            program_id=values["program_id"],
            scope_document_id=values["document_id"],
            asset_id=values["second_asset_id"],
            snapshot_hash=values["snapshot_hash"],
            decision="exclude",
            reason="This unsupported asset is explicitly excluded by review.",
            reviewer=user,
        )

        with pytest.raises(ScopeReviewError, match="every decision must be representable"):
            finalize_scope_policy(
                session,
                program_id=values["program_id"],
                scope_document_id=values["document_id"],
                snapshot_hash=values["snapshot_hash"],
                reviewer=user,
            )
        assert session.query(ScopePolicyVersion).count() == 0
    finally:
        session.close()
        engine.dispose()
