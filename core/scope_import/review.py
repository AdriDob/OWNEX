"""Human review and deterministic policy compilation for imported scope snapshots.

This module persists review decisions and creates approved policy records only.
It does not register policies in ScopeEnforcer or activate network testing.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from cores.scope_enforcement import AssetType, ProgramScopePolicy, ScopeRule
from database.models import User
from database.models_assets import Asset
from database.models_economic import Program, ScopeDocument, ScopePolicyVersion, ScopeReviewDecision


class ScopeReviewError(Exception):
    """A fail-closed error in scope review or policy compilation."""

    def __init__(self, detail: str, status_code: int = 400):
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code


_ASSET_TYPE_MAP = {
    "domain": "domain",
    "subdomain": "subdomain",
    "url": "url",
    "ip": "ip",
    "ip_range": "cidr",
    "cidr": "cidr",
    "wildcard": "wildcard",
    "mobile_app": "mobile_app",
    "mobile_app_id": "mobile_app_id",
    "api_endpoint": "api_endpoint",
}

_SUPPORTED_POLICY_ASSET_TYPES = frozenset(_ASSET_TYPE_MAP)


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )


def _require_verified_reviewer(session: Session, reviewer: User) -> User:
    """Enforce human-account requirements at the service boundary as well as the API."""
    if reviewer is None or reviewer.id is None:
        raise ScopeReviewError("A verified user account is required for scope decisions.", 403)
    persisted = session.query(User).filter(User.id == reviewer.id).first()
    if persisted is None or not persisted.is_active or not persisted.email_verified:
        raise ScopeReviewError("An active, email-verified user account is required for scope decisions.", 403)
    return persisted

def _latest_scope_document(
    session: Session,
    program_id: int,
    scope_document_id: int,
    *,
    require_complete: bool = True,
) -> tuple[Program, ScopeDocument]:
    program = session.query(Program).filter(Program.id == program_id).first()
    if program is None:
        raise ScopeReviewError("Program not found.", 404)

    document = (
        session.query(ScopeDocument)
        .filter(
            ScopeDocument.id == scope_document_id,
            ScopeDocument.program_id == program_id,
        )
        .first()
    )
    if document is None:
        raise ScopeReviewError("Scope snapshot not found for this program.", 404)

    latest = (
        session.query(ScopeDocument)
        .filter(ScopeDocument.program_id == program_id)
        .order_by(ScopeDocument.fetched_at.desc(), ScopeDocument.id.desc())
        .first()
    )
    if latest is None or latest.id != document.id:
        raise ScopeReviewError("This scope snapshot is stale; review the latest imported snapshot.", 409)
    if not document.hash or program.last_scope_hash != document.hash:
        raise ScopeReviewError("Program and snapshot hashes do not match; re-import the provider scope.", 409)
    if document.source_type != "authenticated_api":
        raise ScopeReviewError("Only authenticated provider snapshots can be reviewed for authorization.", 409)
    if require_complete and (not document.is_complete or document.scope_state != "imported_unverified"):
        raise ScopeReviewError("The provider snapshot is incomplete or not in a reviewable state.", 409)
    return program, document


def get_scope_review_state(
    session: Session,
    program_id: int,
    scope_document_id: int,
) -> dict[str, Any]:
    program, document = _latest_scope_document(
        session,
        program_id,
        scope_document_id,
        require_complete=False,
    )
    assets = (
        session.query(Asset)
        .filter(
            Asset.program_id == program.id,
            Asset.scope_document_id == document.id,
        )
        .order_by(Asset.id.asc())
        .all()
    )
    decisions = (
        session.query(ScopeReviewDecision)
        .filter(
            ScopeReviewDecision.program_id == program.id,
            ScopeReviewDecision.scope_document_id == document.id,
            ScopeReviewDecision.snapshot_hash == document.hash,
        )
        .order_by(ScopeReviewDecision.reviewed_at.desc(), ScopeReviewDecision.id.desc())
        .all()
    )
    latest_by_asset: dict[int, ScopeReviewDecision] = {}
    for decision in decisions:
        latest_by_asset.setdefault(decision.asset_id, decision)

    reviewed = 0
    result_assets: list[dict[str, Any]] = []
    for asset in assets:
        decision = latest_by_asset.get(asset.id)
        if decision:
            reviewed += 1
        result_assets.append(
            {
                "id": asset.id,
                "asset_type": asset.asset_type,
                "value": asset.value,
                "provider_in_scope": asset.provider_in_scope,
                "eligible_for_bounty": asset.eligible_for_bounty,
                "eligible_for_submission": asset.eligible_for_submission,
                "max_severity": asset.max_severity,
                "instruction": asset.instruction,
                "group_name": asset.group_name,
                "authorization_state": asset.authorization_state,
                "review": (
                    {
                        "decision": decision.decision,
                        "reason": decision.reason,
                        "reviewer_user_id": decision.reviewer_user_id,
                        "reviewer_username": decision.reviewer_username,
                        "reviewed_at": decision.reviewed_at.isoformat() if decision.reviewed_at else None,
                    }
                    if decision
                    else None
                ),
            }
        )

    latest_policy = (
        session.query(ScopePolicyVersion)
        .filter(ScopePolicyVersion.program_id == program.id)
        .order_by(ScopePolicyVersion.version.desc(), ScopePolicyVersion.id.desc())
        .first()
    )
    platform_data: dict[str, Any] = {}
    try:
        parsed_platform_data = json.loads(program.platform_data or "{}")
        if isinstance(parsed_platform_data, dict):
            platform_data = parsed_platform_data
    except (TypeError, json.JSONDecodeError):
        platform_data = {}

    reviewable = bool(document.is_complete) and document.scope_state == "imported_unverified"
    return {
        "program_id": program.id,
        "program_name": program.name,
        "platform": program.platform,
        "program_scope_state": program.scope_state,
        "scope_document_id": document.id,
        "snapshot_hash": document.hash,
        "source_version": document.source_version,
        "source_updated_at": document.source_updated_at.isoformat() if document.source_updated_at else None,
        "is_complete": bool(document.is_complete),
        "completeness_notes": platform_data.get("completeness_notes", []),
        "reviewable": reviewable,
        "asset_count": len(assets),
        "reviewed_count": reviewed,
        "pending_count": len(assets) - reviewed,
        "finalizable": reviewable and bool(assets) and reviewed == len(assets),
        "latest_policy": (
            {
                "id": latest_policy.id,
                "version": latest_policy.version,
                "status": latest_policy.status,
                "policy_hash": latest_policy.policy_hash,
                "created_at": latest_policy.created_at.isoformat() if latest_policy.created_at else None,
                "enforcement_loaded": False,
            }
            if latest_policy
            else None
        ),
        "authorization_enabled": False,
        "assets": result_assets,
    }


def record_asset_review(
    session: Session,
    *,
    program_id: int,
    scope_document_id: int,
    asset_id: int,
    snapshot_hash: str,
    decision: str,
    reason: str,
    reviewer: User,
) -> ScopeReviewDecision:
    reviewer = _require_verified_reviewer(session, reviewer)
    program, document = _latest_scope_document(session, program_id, scope_document_id)
    if snapshot_hash != document.hash:
        raise ScopeReviewError("Snapshot hash mismatch; refresh the review before deciding.", 409)
    if decision not in {"include", "exclude"}:
        raise ScopeReviewError("Decision must be include or exclude.")
    clean_reason = reason.strip()
    if len(clean_reason) < 10:
        raise ScopeReviewError("A review reason of at least 10 characters is required.")
    if len(clean_reason) > 2000:
        raise ScopeReviewError("Review reason exceeds 2000 characters.")

    asset = (
        session.query(Asset)
        .filter(
            Asset.id == asset_id,
            Asset.program_id == program_id,
            Asset.scope_document_id == scope_document_id,
        )
        .first()
    )
    if asset is None:
        raise ScopeReviewError("Asset is not part of this exact scope snapshot.", 404)

    if decision == "include":
        if asset.provider_in_scope is not True:
            raise ScopeReviewError(
                "An asset without an explicit provider in-scope flag cannot be approved for inclusion.",
                409,
            )
        if asset.asset_type not in _SUPPORTED_POLICY_ASSET_TYPES:
            raise ScopeReviewError(
                f"Asset type '{asset.asset_type}' is not representable by the current scope enforcer.",
                409,
            )

    row = ScopeReviewDecision(
        program_id=program.id,
        scope_document_id=document.id,
        asset_id=asset.id,
        snapshot_hash=document.hash,
        decision=decision,
        reason=clean_reason,
        reviewer_user_id=reviewer.id,
        reviewer_username=reviewer.username,
    )
    session.add(row)
    now = datetime.now(UTC)
    # Any new decision after compilation changes the human-reviewed state.
    # Invalidate the old compiled version until the reviewer finalizes again.
    (
        session.query(ScopePolicyVersion)
        .filter(
            ScopePolicyVersion.program_id == program.id,
            ScopePolicyVersion.scope_document_id == document.id,
            ScopePolicyVersion.snapshot_hash == document.hash,
            ScopePolicyVersion.status == "approved_not_enforced",
        )
        .update(
            {
                ScopePolicyVersion.status: "invalidated",
                ScopePolicyVersion.invalidated_at: now,
                ScopePolicyVersion.invalidation_reason: "A newer human review decision was recorded; re-finalization is required.",
            },
            synchronize_session=False,
        )
    )
    program.scope_state = "review_in_progress"
    session.commit()
    session.refresh(row)
    return row


def finalize_scope_policy(
    session: Session,
    *,
    program_id: int,
    scope_document_id: int,
    snapshot_hash: str,
    reviewer: User,
) -> ScopePolicyVersion:
    reviewer = _require_verified_reviewer(session, reviewer)
    program, document = _latest_scope_document(session, program_id, scope_document_id)
    if snapshot_hash != document.hash:
        raise ScopeReviewError("Snapshot hash mismatch; refresh before finalizing.", 409)

    assets = (
        session.query(Asset)
        .filter(
            Asset.program_id == program.id,
            Asset.scope_document_id == document.id,
        )
        .order_by(Asset.id.asc())
        .all()
    )
    if not assets:
        raise ScopeReviewError("A scope policy cannot be finalized without assets.", 409)

    decisions = (
        session.query(ScopeReviewDecision)
        .filter(
            ScopeReviewDecision.program_id == program.id,
            ScopeReviewDecision.scope_document_id == document.id,
            ScopeReviewDecision.snapshot_hash == document.hash,
        )
        .order_by(ScopeReviewDecision.reviewed_at.desc(), ScopeReviewDecision.id.desc())
        .all()
    )
    latest_by_asset: dict[int, ScopeReviewDecision] = {}
    for decision in decisions:
        latest_by_asset.setdefault(decision.asset_id, decision)

    missing = [asset.id for asset in assets if asset.id not in latest_by_asset]
    if missing:
        raise ScopeReviewError(
            f"All assets require a current human decision before finalization; pending asset IDs: {missing[:50]}",
            409,
        )

    rules: list[dict[str, Any]] = []
    included_count = 0
    for asset in assets:
        review = latest_by_asset[asset.id]
        is_in_scope = review.decision == "include"
        asset_type = _ASSET_TYPE_MAP.get(asset.asset_type)
        if is_in_scope:
            if asset.provider_in_scope is not True:
                raise ScopeReviewError(
                    f"Asset {asset.id} cannot be included because the provider did not explicitly mark it in scope.",
                    409,
                )
            if asset_type is None:
                raise ScopeReviewError(
                    f"Asset {asset.id} has unsupported type '{asset.asset_type}' and cannot be included.",
                    409,
                )
            included_count += 1
        elif asset_type is None:
            continue

        rules.append(
            {
                "asset_type": asset_type,
                "pattern": asset.value,
                "is_in_scope": is_in_scope,
                "description": review.reason,
                "asset_id": asset.id,
                "provider_in_scope": asset.provider_in_scope,
            }
        )

    if included_count == 0:
        raise ScopeReviewError("At least one provider-in-scope asset must be explicitly approved.", 409)

    version = (
        session.query(func.max(ScopePolicyVersion.version))
        .filter(ScopePolicyVersion.program_id == program.id)
        .scalar()
        or 0
    ) + 1
    rules.sort(key=lambda item: (item["asset_type"], item["pattern"].casefold(), not item["is_in_scope"]))
    policy_payload = {
        "schema_version": 1,
        "program_id": program.id,
        "platform": program.platform,
        "platform_program_id": program.platform_program_id,
        "program_name": program.name,
        "scope_document_id": document.id,
        "snapshot_hash": document.hash,
        "source_version": document.source_version,
        "version": version,
        "rules": rules,
    }
    policy_json = _canonical_json(policy_payload)
    policy_hash = hashlib.sha256(policy_json.encode("utf-8")).hexdigest()
    now = datetime.now(UTC)

    (
        session.query(ScopePolicyVersion)
        .filter(
            ScopePolicyVersion.program_id == program.id,
            ScopePolicyVersion.status == "approved_not_enforced",
        )
        .update(
            {
                ScopePolicyVersion.status: "superseded",
                ScopePolicyVersion.invalidated_at: now,
                ScopePolicyVersion.invalidation_reason: "A newer human-reviewed policy version was finalized.",
            },
            synchronize_session=False,
        )
    )

    policy = ScopePolicyVersion(
        program_id=program.id,
        scope_document_id=document.id,
        snapshot_hash=document.hash,
        version=version,
        status="approved_not_enforced",
        policy_json=policy_json,
        policy_hash=policy_hash,
        created_by_user_id=reviewer.id,
        created_by_username=reviewer.username,
    )
    session.add(policy)
    program.scope_state = "reviewed_not_enforced"
    session.commit()
    session.refresh(policy)
    return policy



def materialize_reviewed_policy(session: Session, policy_version_id: int) -> ProgramScopePolicy:
    """Deserialize a current approved policy without registering or activating it.

    The record is rejected unless its own digest, source snapshot, program
    pointer and latest provider document still agree.
    """
    policy = (
        session.query(ScopePolicyVersion)
        .filter(ScopePolicyVersion.id == policy_version_id)
        .first()
    )
    if policy is None:
        raise ScopeReviewError("Scope policy version not found.", 404)
    if policy.status != "approved_not_enforced":
        raise ScopeReviewError("Scope policy is not in an approved, review-complete state.", 409)

    program = session.query(Program).filter(Program.id == policy.program_id).first()
    document = (
        session.query(ScopeDocument)
        .filter(
            ScopeDocument.id == policy.scope_document_id,
            ScopeDocument.program_id == policy.program_id,
        )
        .first()
    )
    latest_document = (
        session.query(ScopeDocument)
        .filter(ScopeDocument.program_id == policy.program_id)
        .order_by(ScopeDocument.fetched_at.desc(), ScopeDocument.id.desc())
        .first()
    )
    if (
        program is None
        or document is None
        or latest_document is None
        or latest_document.id != document.id
        or not document.is_complete
        or document.scope_state != "imported_unverified"
        or document.hash != policy.snapshot_hash
        or program.last_scope_hash != policy.snapshot_hash
    ):
        raise ScopeReviewError("Scope policy is stale or no longer matches the current provider snapshot.", 409)

    actual_hash = hashlib.sha256(policy.policy_json.encode("utf-8")).hexdigest()
    if actual_hash != policy.policy_hash:
        raise ScopeReviewError("Scope policy integrity check failed; compiled policy digest does not match.", 409)

    try:
        payload = json.loads(policy.policy_json)
    except (TypeError, json.JSONDecodeError) as exc:
        raise ScopeReviewError("Stored scope policy is not valid JSON.", 409) from exc
    if (
        not isinstance(payload, dict)
        or payload.get("schema_version") != 1
        or payload.get("program_id") != program.id
        or payload.get("scope_document_id") != document.id
        or payload.get("snapshot_hash") != document.hash
        or payload.get("version") != policy.version
    ):
        raise ScopeReviewError("Stored scope policy metadata does not match its database record.", 409)

    raw_rules = payload.get("rules")
    if not isinstance(raw_rules, list) or not raw_rules:
        raise ScopeReviewError("Stored scope policy has no valid rules.", 409)

    rules: list[ScopeRule] = []
    for raw_rule in raw_rules:
        if not isinstance(raw_rule, dict):
            raise ScopeReviewError("Stored scope policy contains a malformed rule.", 409)
        try:
            asset_type = AssetType(str(raw_rule.get("asset_type", "")))
        except ValueError as exc:
            raise ScopeReviewError("Stored scope policy contains an unsupported asset type.", 409) from exc
        pattern = raw_rule.get("pattern")
        is_in_scope = raw_rule.get("is_in_scope")
        if not isinstance(pattern, str) or not pattern.strip() or not isinstance(is_in_scope, bool):
            raise ScopeReviewError("Stored scope policy contains an invalid pattern or decision.", 409)
        if is_in_scope and raw_rule.get("provider_in_scope") is not True:
            raise ScopeReviewError("Stored policy attempts to include an asset not explicitly in provider scope.", 409)
        rules.append(
            ScopeRule(
                asset_type=asset_type,
                pattern=pattern,
                is_in_scope=is_in_scope,
                description=str(raw_rule.get("description") or ""),
            )
        )

    return ProgramScopePolicy(
        program_id=str(program.id),
        program_name=program.name,
        platform=program.platform,
        rules=rules,
        raw_policy_text=document.raw_text or "",
        last_updated=policy.created_at or datetime.now(UTC),
        version=policy.version,
    )
