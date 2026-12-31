"""Fail-closed, persistent scope preflight for a single intended HTTP request.

This module deliberately does not perform or authorize network I/O. A result of
preflight_allowed means only that the intended URL matched a current,
human-reviewed provider snapshot. All transports remain disabled until a
separate, reviewed transport-enforcement change is implemented.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

from sqlalchemy.orm import Session

from core.scope_import.review import ScopeReviewError, materialize_reviewed_policy
from cores.scope_enforcement import ScopeDecision
from database.models_economic import Program, ScopeDocument, ScopePolicyVersion, ScopeRequestAudit

PreflightDecision = Literal["preflight_allowed", "denied"]
_SAFE_PREFLIGHT_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
_MAX_REDIRECT_CHAIN = 10
_METHOD_RE = re.compile(r"^[A-Z][A-Z0-9_-]{0,15}$")


@dataclass(frozen=True, slots=True)
class ScopePreflightResult:
    """Auditable scope result; it is never permission to send network traffic."""

    audit_id: int
    decision: PreflightDecision
    reason: str
    program_id: int
    policy_version_id: int
    target_url: str
    method: str
    network_authorized: Literal[False] = False


def _utc(value: datetime) -> datetime:
    """Normalize database datetimes, including SQLite naive values, to UTC."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _redirect_parent_error(
    session: Session,
    *,
    parent_audit_id: int | None,
    program_id: int,
    policy_version_id: int,
    policy_hash: str,
) -> str | None:
    """Require a redirect chain rooted in the same current, allowed preflight."""
    if parent_audit_id is None:
        return None

    visited: set[int] = set()
    current_id: int | None = parent_audit_id
    depth = 0
    while current_id is not None:
        if current_id in visited:
            return "Redirect audit chain contains a cycle."
        visited.add(current_id)
        depth += 1
        if depth > _MAX_REDIRECT_CHAIN:
            return "Redirect chain exceeds the configured safety limit."

        parent = session.query(ScopeRequestAudit).filter_by(id=current_id).one_or_none()
        if parent is None:
            return "Redirect parent audit record does not exist."
        if (
            parent.program_id != program_id
            or parent.policy_version_id != policy_version_id
            or parent.policy_hash != policy_hash
            or parent.decision != "preflight_allowed"
        ):
            return "Redirect parent does not belong to the same current approved scope policy."
        current_id = parent.redirect_from_audit_id
    return None


def evaluate_request_preflight(
    session: Session,
    *,
    program_id: int,
    policy_version_id: int,
    target_url: str,
    method: str = "GET",
    redirect_from_audit_id: int | None = None,
    max_snapshot_age: timedelta = timedelta(hours=24),
    now: datetime | None = None,
) -> ScopePreflightResult:
    """Persist a fail-closed preflight decision for one intended HTTP request.

    The caller owns the SQLAlchemy transaction and must commit the session to
    make the audit row durable. The function never opens a socket, calls a
    transport, follows redirects, or enables a scanner.
    """
    checked_at = _utc(now or datetime.now(UTC))
    normalized_method = method.upper() if isinstance(method, str) else ""
    raw_url = target_url if isinstance(target_url, str) else ""
    url_too_long = len(raw_url) > 2048
    normalized_url = raw_url[:2048]
    reason = ""

    policy_record = (
        session.query(ScopePolicyVersion)
        .filter(
            ScopePolicyVersion.id == policy_version_id,
            ScopePolicyVersion.program_id == program_id,
        )
        .one_or_none()
    )
    program = session.query(Program).filter(Program.id == program_id).one_or_none()
    document = None
    if policy_record is not None:
        document = (
            session.query(ScopeDocument)
            .filter(
                ScopeDocument.id == policy_record.scope_document_id,
                ScopeDocument.program_id == program_id,
            )
            .one_or_none()
        )

    if not normalized_url or url_too_long:
        reason = "Target URL is missing or exceeds the supported length."
    elif not _METHOD_RE.fullmatch(normalized_method):
        reason = "HTTP method is malformed."
    elif normalized_method not in _SAFE_PREFLIGHT_METHODS:
        reason = "Method is not in the non-mutating preflight allowlist."
    elif program is None:
        reason = "Program does not exist."
    elif program.status != "active":
        reason = "Program is not active."
    elif program.scope_state != "reviewed_not_enforced":
        reason = "Program has no completed human scope review."
    elif policy_record is None:
        reason = "Policy version does not exist for this program."
    elif policy_record.status != "approved_not_enforced":
        reason = "Policy version is not current and review-approved."
    elif document is None or document.source_type != "authenticated_api":
        reason = "Policy is not backed by an authenticated provider snapshot."
    elif not document.is_complete or document.scope_state != "imported_unverified":
        reason = "Provider snapshot is incomplete or no longer reviewable."
    elif max_snapshot_age <= timedelta(0):
        reason = "Snapshot freshness limit must be positive."
    elif document.fetched_at is None:
        reason = "Provider snapshot has no trustworthy fetch timestamp."
    else:
        fetched_at = _utc(document.fetched_at)
        age = checked_at - fetched_at
        if age < timedelta(minutes=-5):
            reason = "Provider snapshot timestamp is unexpectedly in the future."
        elif age > max_snapshot_age:
            reason = "Provider snapshot has expired and must be revalidated."
        else:
            try:
                reviewed_policy = materialize_reviewed_policy(session, policy_version_id)
            except ScopeReviewError as exc:
                reason = f"Reviewed policy validation failed: {exc.detail}"
            else:
                if reviewed_policy.program_id != str(program_id):
                    reason = "Materialized policy program identity does not match."
                elif reviewed_policy.is_endpoint_in_scope(normalized_url) != ScopeDecision.IN_SCOPE:
                    reason = "Target URL is out of scope or its scope could not be established."
                else:
                    parent_error = _redirect_parent_error(
                        session,
                        parent_audit_id=redirect_from_audit_id,
                        program_id=program_id,
                        policy_version_id=policy_version_id,
                        policy_hash=policy_record.policy_hash,
                    )
                    if parent_error:
                        reason = parent_error

    decision: PreflightDecision = "denied" if reason else "preflight_allowed"
    canonical_request = json.dumps(
        {
            "program_id": program_id,
            "policy_version_id": policy_version_id,
            "policy_hash": policy_record.policy_hash if policy_record else None,
            "method": normalized_method,
            "target_url": normalized_url,
            "redirect_from_audit_id": redirect_from_audit_id,
            "checked_at": checked_at.isoformat(),
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    request_fingerprint = hashlib.sha256(canonical_request.encode("utf-8")).hexdigest()
    stored_redirect_parent_id = None
    if redirect_from_audit_id is not None:
        parent_record = session.query(ScopeRequestAudit).filter_by(id=redirect_from_audit_id).one_or_none()
        if parent_record is not None:
            stored_redirect_parent_id = parent_record.id
    audit = ScopeRequestAudit(
        requested_program_id=program_id,
        requested_policy_version_id=policy_version_id,
        program_id=program_id if program is not None else None,
        scope_document_id=policy_record.scope_document_id if policy_record else None,
        policy_version_id=policy_record.id if policy_record else None,
        snapshot_hash=policy_record.snapshot_hash if policy_record else None,
        policy_hash=policy_record.policy_hash if policy_record else None,
        target_url=normalized_url or "<empty>",
        method=normalized_method or "INVALID",
        decision=decision,
        reason=reason or "Current reviewed policy matches the intended target; no network permission is granted.",
        redirect_from_audit_id=stored_redirect_parent_id,
        request_fingerprint=request_fingerprint,
    )
    session.add(audit)
    session.flush()

    return ScopePreflightResult(
        audit_id=audit.id,
        decision=decision,
        reason=audit.reason,
        program_id=program_id,
        policy_version_id=policy_version_id,
        target_url=normalized_url,
        method=normalized_method or "INVALID",
    )
