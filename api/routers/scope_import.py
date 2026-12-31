"""Authenticated, read-only program scope import endpoints."""

from __future__ import annotations

import logging
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from core.scope_import.providers import ScopeProviderError
from core.scope_import.review import (
    ScopeReviewError,
    finalize_scope_policy,
    get_scope_review_state,
    materialize_reviewed_policy,
    record_asset_review,
)
from core.scope_import.service import sync_scope_provider
from cores.auth.auth import verify_session
from database.db import SessionLocal
from database.models import User

logger = logging.getLogger("ownex.api.scope_import")

router = APIRouter(prefix="/api/scope-import", tags=["scope-import"])

ScopePlatform = Literal["hackerone", "bugcrowd", "intigriti"]


@router.post("/{platform}/sync")
async def sync_program_scopes(
    platform: ScopePlatform,
    limit: int = Query(default=10, ge=1, le=25),
) -> dict:
    """Fetch the signed-in researcher's accessible programs and persist snapshots.

    The operation performs GET requests only. It does not submit reports, probe
    assets, register ScopeEnforcer policies, or activate imported Asset rows.
    """
    try:
        return await sync_scope_provider(platform, limit=limit)
    except ScopeProviderError as exc:
        detail = str(exc)
        status_code = 400 if "requires " in detail or "Unsupported" in detail else 502
        raise HTTPException(status_code=status_code, detail=detail) from exc
    except Exception as exc:
        logger.exception("Scope import failed for platform=%s", platform)
        raise HTTPException(
            status_code=500,
            detail="Scope import failed before a complete snapshot could be persisted.",
        ) from exc



class AssetReviewRequest(BaseModel):
    snapshot_hash: str = Field(min_length=64, max_length=64)
    decision: Literal["include", "exclude"]
    reason: str = Field(min_length=10, max_length=2000)


class FinalizeScopeRequest(BaseModel):
    snapshot_hash: str = Field(min_length=64, max_length=64)


def _reviewer_from_request(request: Request, session) -> User:
    """Require a verified account, not a local/device-only session subject."""
    from api.middleware.auth_middleware import SESSION_COOKIE

    auth_header = request.headers.get("Authorization", "")
    token = auth_header.removeprefix("Bearer ").strip()
    if not token:
        token = request.cookies.get(SESSION_COOKIE, "").strip()
    if not token:
        raise HTTPException(status_code=401, detail="An authenticated user account is required for scope review.")

    valid, data = verify_session(token)
    if not valid or not isinstance(data, dict):
        raise HTTPException(status_code=401, detail="Invalid or expired user session.")
    subject = str(data.get("sub") or "")
    try:
        user_id = int(subject)
    except (TypeError, ValueError):
        raise HTTPException(
            status_code=403,
            detail="Device-only/local sessions cannot approve scope; sign in with a verified user account.",
        ) from None

    user = session.query(User).filter(User.id == user_id).first()
    if user is None or not user.is_active or not user.email_verified:
        raise HTTPException(status_code=403, detail="An active, email-verified user account is required.")
    return user


@router.get("/programs/{program_id}/snapshots/{scope_document_id}/review")
def get_snapshot_review(program_id: int, scope_document_id: int, request: Request) -> dict:
    """Read current provider assets and their append-only human review history."""
    session = SessionLocal()
    try:
        reviewer = _reviewer_from_request(request, session)
        state = get_scope_review_state(session, program_id, scope_document_id)
        state["viewer_user_id"] = reviewer.id
        return state
    except ScopeReviewError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    finally:
        session.close()


@router.post("/programs/{program_id}/snapshots/{scope_document_id}/assets/{asset_id}/review")
def review_snapshot_asset(
    program_id: int,
    scope_document_id: int,
    asset_id: int,
    body: AssetReviewRequest,
    request: Request,
) -> dict:
    """Append one include/exclude decision tied to the exact source hash."""
    session = SessionLocal()
    try:
        reviewer = _reviewer_from_request(request, session)
        row = record_asset_review(
            session,
            program_id=program_id,
            scope_document_id=scope_document_id,
            asset_id=asset_id,
            snapshot_hash=body.snapshot_hash,
            decision=body.decision,
            reason=body.reason,
            reviewer=reviewer,
        )
        return {
            "id": row.id,
            "program_id": row.program_id,
            "scope_document_id": row.scope_document_id,
            "asset_id": row.asset_id,
            "snapshot_hash": row.snapshot_hash,
            "decision": row.decision,
            "reason": row.reason,
            "reviewer_user_id": row.reviewer_user_id,
            "reviewer_username": row.reviewer_username,
            "reviewed_at": row.reviewed_at.isoformat() if row.reviewed_at else None,
            "authorization_enabled": False,
        }
    except ScopeReviewError as exc:
        session.rollback()
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    finally:
        session.close()


@router.post("/programs/{program_id}/snapshots/{scope_document_id}/finalize")
def finalize_snapshot_review(
    program_id: int,
    scope_document_id: int,
    body: FinalizeScopeRequest,
    request: Request,
) -> dict:
    """Compile a deterministic, versioned policy; this does not enable enforcement."""
    session = SessionLocal()
    try:
        reviewer = _reviewer_from_request(request, session)
        policy = finalize_scope_policy(
            session,
            program_id=program_id,
            scope_document_id=scope_document_id,
            snapshot_hash=body.snapshot_hash,
            reviewer=reviewer,
        )
        return {
            "policy_id": policy.id,
            "program_id": policy.program_id,
            "scope_document_id": policy.scope_document_id,
            "snapshot_hash": policy.snapshot_hash,
            "version": policy.version,
            "status": policy.status,
            "policy_hash": policy.policy_hash,
            "created_by_user_id": policy.created_by_user_id,
            "created_by_username": policy.created_by_username,
            "created_at": policy.created_at.isoformat() if policy.created_at else None,
            "enforcement_loaded": False,
            "authorization_enabled": False,
        }
    except ScopeReviewError as exc:
        session.rollback()
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    finally:
        session.close()



@router.get("/programs/{program_id}/policies/{policy_version_id}")
def read_reviewed_policy(program_id: int, policy_version_id: int, request: Request) -> dict:
    """Inspect a current approved policy without registering it in ScopeEnforcer."""
    session = SessionLocal()
    try:
        _reviewer_from_request(request, session)
        policy = (
            session.query(__import__("database.models_economic", fromlist=["ScopePolicyVersion"]).ScopePolicyVersion)
            .filter_by(id=policy_version_id, program_id=program_id)
            .first()
        )
        if policy is None:
            raise HTTPException(status_code=404, detail="Scope policy version not found.")
        materialized = materialize_reviewed_policy(session, policy_version_id)
        return {
            "policy_id": policy.id,
            "program_id": policy.program_id,
            "scope_document_id": policy.scope_document_id,
            "snapshot_hash": policy.snapshot_hash,
            "version": policy.version,
            "status": policy.status,
            "policy_hash": policy.policy_hash,
            "created_by_user_id": policy.created_by_user_id,
            "created_by_username": policy.created_by_username,
            "created_at": policy.created_at.isoformat() if policy.created_at else None,
            "rules": [
                {
                    "asset_type": rule.asset_type.value,
                    "pattern": rule.pattern,
                    "is_in_scope": rule.is_in_scope,
                    "description": rule.description,
                }
                for rule in materialized.rules
            ],
            "enforcement_loaded": False,
            "authorization_enabled": False,
        }
    except ScopeReviewError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    finally:
        session.close()
