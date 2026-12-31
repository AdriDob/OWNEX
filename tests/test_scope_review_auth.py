"""Verified account identity is mandatory for human scope review endpoints."""

from __future__ import annotations

from fastapi import Request
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from api.routers.scope_import import _reviewer_from_request
from cores.auth.auth import create_session_token
from database.db import Base
from database.models import User


def _request_for_token(token: str) -> Request:
    return Request(
        {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/api/scope-import/programs/1/review",
            "raw_path": b"/api/scope-import/programs/1/review",
            "query_string": b"",
            "headers": [(b"authorization", f"Bearer {token}".encode("ascii"))],
            "client": ("test-client", 12345),
            "server": ("test-server", 80),
        }
    )


def _db():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False), engine


def test_verified_user_account_is_used_as_reviewer():
    factory, engine = _db()
    session = factory()
    try:
        user = User(
            username="scope-reviewer",
            email="scope-reviewer@example.test",
            password_hash="not-a-real-login-hash",
            is_active=True,
            email_verified=True,
        )
        session.add(user)
        session.commit()
        session.refresh(user)

        reviewer = _reviewer_from_request(
            _request_for_token(create_session_token(str(user.id))),
            session,
        )
        assert reviewer.id == user.id
        assert reviewer.username == "scope-reviewer"
    finally:
        session.close()
        engine.dispose()


def test_local_device_session_cannot_be_used_as_human_reviewer():
    factory, engine = _db()
    session = factory()
    try:
        try:
            _reviewer_from_request(_request_for_token(create_session_token("local")), session)
        except Exception as exc:
            assert getattr(exc, "status_code", None) == 403
            assert "Device-only/local sessions" in str(exc.detail)
        else:
            raise AssertionError("device-only session must not be accepted as a reviewer")
    finally:
        session.close()
        engine.dispose()


def test_unverified_or_inactive_account_cannot_review_scope():
    factory, engine = _db()
    session = factory()
    try:
        user = User(
            username="unverified-reviewer",
            email="unverified@example.test",
            password_hash="not-a-real-login-hash",
            is_active=False,
            email_verified=False,
        )
        session.add(user)
        session.commit()
        session.refresh(user)

        try:
            _reviewer_from_request(
                _request_for_token(create_session_token(str(user.id))),
                session,
            )
        except Exception as exc:
            assert getattr(exc, "status_code", None) == 403
            assert "active, email-verified" in str(exc.detail)
        else:
            raise AssertionError("inactive account must not be accepted as a reviewer")
    finally:
        session.close()
        engine.dispose()
