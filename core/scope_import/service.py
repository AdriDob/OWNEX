"""Persistence boundary for read-only provider scope imports."""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import UTC, datetime
from typing import Any

from core.credentials.vault import get_platform_credentials, validate_scope_import_credentials
from core.scope_import.providers import ProgramScopeData, ScopeAssetData, ScopeProviderError, make_scope_provider
from database.db import SessionLocal
from database.models_assets import Asset
from database.models_economic import Program, ScopeDocument, ScopePolicyVersion

logger = logging.getLogger("ownex.scope_import")

MAX_IMPORT_PROGRAMS = 25


def _json_default(value: Any) -> str:
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat()
    return str(value)


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=_json_default)


def _asset_export(asset: ScopeAssetData) -> dict[str, Any]:
    return {
        "source_id": asset.source_id,
        "asset_type": asset.asset_type,
        "value": asset.value,
        "provider_in_scope": asset.provider_in_scope,
        "eligible_for_bounty": asset.eligible_for_bounty,
        "eligible_for_submission": asset.eligible_for_submission,
        "max_severity": asset.max_severity,
        "instruction": asset.instruction,
        "group_name": asset.group_name,
        "source_updated_at": asset.source_updated_at.isoformat() if asset.source_updated_at else None,
        "raw": asset.raw,
    }


def _signature(item: dict[str, Any]) -> tuple[Any, ...]:
    return (
        str(item.get("source_id") or ""),
        str(item.get("asset_type") or ""),
        str(item.get("value") or ""),
        item.get("provider_in_scope"),
        item.get("eligible_for_bounty"),
        item.get("eligible_for_submission"),
        str(item.get("max_severity") or ""),
        str(item.get("instruction") or ""),
        str(item.get("group_name") or ""),
    )


def _snapshot_diff(previous_json: str | None, current_assets: list[dict[str, Any]], previous_raw_text: str | None = None, current_raw_text: str = "") -> dict[str, Any]:
    previous: list[dict[str, Any]] = []
    if previous_json:
        try:
            parsed = json.loads(previous_json)
            if isinstance(parsed, list):
                previous = [item for item in parsed if isinstance(item, dict)]
        except (TypeError, json.JSONDecodeError):
            previous = []

    old_by_sig = {_signature(item): item for item in previous}
    new_by_sig = {_signature(item): item for item in current_assets}
    added_keys = sorted(new_by_sig.keys() - old_by_sig.keys(), key=repr)
    removed_keys = sorted(old_by_sig.keys() - new_by_sig.keys(), key=repr)
    added = [new_by_sig[key] for key in added_keys]
    removed = [old_by_sig[key] for key in removed_keys]
    previous_hash = hashlib.sha256(previous_raw_text.encode("utf-8")).hexdigest() if previous_raw_text else None
    current_hash = hashlib.sha256(current_raw_text.encode("utf-8")).hexdigest() if current_raw_text else None
    return {
        "added": added,
        "removed": removed,
        "previous_count": len(previous),
        "current_count": len(current_assets),
        "has_asset_changes": bool(added or removed),
        "previous_snapshot_hash": previous_hash,
        "current_snapshot_hash": current_hash,
        "has_changes": bool(added or removed or (previous_hash and current_hash and previous_hash != current_hash)),
    }


def _normalise_platform_status(value: str) -> str:
    status = value.strip().lower()
    if any(token in status for token in ("closed", "disabled", "archived", "paused", "suspended")):
        return "paused"
    if any(token in status for token in ("open", "public_mode", "active", "published")):
        return "active"
    return "unknown"


def _upsert_program(session: Any, data: ProgramScopeData) -> Program:
    if not data.platform_program_id:
        raise ScopeProviderError(f"{data.platform} response did not contain a stable program ID")

    program = (
        session.query(Program)
        .filter(
            Program.platform == data.platform,
            Program.platform_program_id == data.platform_program_id,
        )
        .first()
    )
    # Reuse a legacy discovery row only when its exact provider URL matches.
    # Never merge records by name: multiple programs can share a display name.
    if program is None and data.program_url:
        program = (
            session.query(Program)
            .filter(
                Program.platform == data.platform,
                Program.platform_program_id.is_(None),
                Program.program_url == data.program_url,
            )
            .first()
        )
    now = datetime.now(UTC)
    if program is None:
        program = Program(
            name=data.name,
            platform=data.platform,
            platform_program_id=data.platform_program_id,
            program_url=data.program_url or None,
            private=data.private,
            status=_normalise_platform_status(data.platform_status),
            created_at=now,
            updated_at=now,
            scope_state="imported_incomplete" if not data.complete else "imported_unverified",
            scope_source=f"{data.platform}_authenticated_api",
        )
        session.add(program)
        session.flush()
    else:
        program.platform_program_id = data.platform_program_id
        program.name = data.name or program.name
        program.program_url = data.program_url or program.program_url
        program.private = data.private
        mapped_status = _normalise_platform_status(data.platform_status)
        if mapped_status != "unknown":
            program.status = mapped_status
        program.updated_at = now
    return program


def _persist_program_snapshot(session: Any, data: ProgramScopeData) -> dict[str, Any]:
    program = _upsert_program(session, data)
    assets_json = [_asset_export(asset) for asset in data.assets]
    raw_snapshot = {
        "provider": data.platform,
        "source_version": data.source_version,
        "program": data.raw_program,
        "scope": data.raw_scope,
    }
    raw_text = _canonical_json(raw_snapshot)
    snapshot_hash = hashlib.sha256(raw_text.encode("utf-8")).hexdigest()

    # Legacy/manual/public-catalog Assets without a source snapshot cannot
    # inherit authorization from a newly imported provider scope. Retain them
    # for history, but explicitly revoke their old implicit in-scope flags.
    (
        session.query(Asset)
        .filter(
            Asset.program_id == program.id,
            Asset.scope_document_id.is_(None),
        )
        .update(
            {
                Asset.is_active: False,
                Asset.is_in_scope: False,
                Asset.provider_in_scope: None,
                Asset.authorization_state: "legacy_unverified",
            },
            synchronize_session=False,
        )
    )

    existing_snapshot = (
        session.query(ScopeDocument)
        .filter(
            ScopeDocument.program_id == program.id,
            ScopeDocument.hash == snapshot_hash,
            ScopeDocument.source_type == "authenticated_api",
        )
        .order_by(ScopeDocument.fetched_at.desc(), ScopeDocument.id.desc())
        .first()
    )
    if program.last_scope_hash == snapshot_hash and existing_snapshot is not None:
        return {
            "program_id": program.id,
            "program_name": program.name,
            "status": "unchanged",
            "assets": len(data.assets),
            "scope_state": program.scope_state,
            "snapshot_id": existing_snapshot.id,
            "snapshot_hash": existing_snapshot.hash,
        }

    # Any provider scope change invalidates compiled policy approvals tied
    # to an older snapshot. Review decisions remain append-only history.
    (
        session.query(ScopePolicyVersion)
        .filter(
            ScopePolicyVersion.program_id == program.id,
            ScopePolicyVersion.status == "approved_not_enforced",
            ScopePolicyVersion.snapshot_hash != snapshot_hash,
        )
        .update(
            {
                ScopePolicyVersion.status: "invalidated",
                ScopePolicyVersion.invalidated_at: datetime.now(UTC),
                ScopePolicyVersion.invalidation_reason: "Provider scope snapshot changed; re-review is required.",
            },
            synchronize_session=False,
        )
    )

    previous_doc = (
        session.query(ScopeDocument)
        .filter(ScopeDocument.program_id == program.id)
        .order_by(ScopeDocument.fetched_at.desc(), ScopeDocument.id.desc())
        .first()
    )
    diff = _snapshot_diff(
        previous_doc.assets_extracted if previous_doc else None,
        assets_json,
        previous_doc.raw_text if previous_doc else None,
        raw_text,
    )
    scope_state = "imported_unverified" if data.complete else "imported_incomplete"
    now = datetime.now(UTC)

    doc = ScopeDocument(
        program_id=program.id,
        original_url=data.program_url or None,
        content_type="application/json",
        raw_text=raw_text,
        summary=data.description[:4000] if data.description else None,
        hash=snapshot_hash,
        assets_extracted=_canonical_json(assets_json),
        changes_from_previous=_canonical_json(diff),
        fetched_at=now,
        source_type="authenticated_api",
        source_version=data.source_version,
        scope_state=scope_state,
        is_complete=data.complete,
        source_updated_at=data.source_updated_at,
    )
    session.add(doc)
    session.flush()

    # A changed provider snapshot invalidates all older imported assets.
    # They must be reviewed again against the newest source version.
    (
        session.query(Asset)
        .filter(
            Asset.program_id == program.id,
            Asset.scope_document_id.isnot(None),
            Asset.scope_document_id != doc.id,
        )
        .update(
            {
                Asset.is_active: False,
                Asset.is_in_scope: False,
                Asset.authorization_state: "superseded_by_new_snapshot",
            },
            synchronize_session=False,
        )
    )

    for item in data.assets:
        # Imported data is stored as evidence for review, never as an allow rule.
        session.add(
            Asset(
                program_id=program.id,
                scope_document_id=doc.id,
                external_asset_id=item.source_id or None,
                asset_type=item.asset_type,
                value=item.value[:512],
                protocol="",
                port=None,
                is_active=False,
                is_in_scope=False,
                provider_in_scope=item.provider_in_scope,
                eligible_for_bounty=item.eligible_for_bounty,
                eligible_for_submission=item.eligible_for_submission,
                max_severity=item.max_severity,
                instruction=item.instruction[:4000] if item.instruction else None,
                group_name=item.group_name[:255] if item.group_name else None,
                authorization_state="pending_review" if data.complete else "import_incomplete",
                tags="[]",
                source=f"{data.platform}_authenticated_api",
                confidence=0.0,
                discovered_at=now,
                last_verified_at=None,
            )
        )

    program.scope_state = scope_state
    program.scope_source = f"{data.platform}_authenticated_api"
    program.last_scope_fetch = now
    program.last_scope_hash = snapshot_hash
    if data.description:
        program.scope_summary = data.description[:4000]
    if data.policy_text:
        program.policy_text = data.policy_text[:20000]
    if data.platform == "hackerone":
        # These are HackerOne report/category exclusions, not asset-scope
        # exclusions. Keep the provenance label even when the provider
        # returned an empty exclusions collection.
        program.provider_exclusions_text = data.exclusions_text[:20000] if data.exclusions_text else (
            "HackerOne report/category exclusions (not out-of-scope assets):"
        )
    program.platform_data = _canonical_json(
        {
            "platform_status": data.platform_status,
            "private": data.private,
            "handle": data.handle,
            "source_version": data.source_version,
            "completeness_notes": list(data.completeness_notes),
        }
    )
    program.assets = _canonical_json(assets_json)

    return {
        "program_id": program.id,
        "program_name": program.name,
        "status": "imported",
        "assets": len(data.assets),
        "scope_state": scope_state,
        "snapshot_id": doc.id,
        "snapshot_hash": snapshot_hash,
        "changes": diff,
    }


async def sync_scope_provider(
    platform: str,
    *,
    limit: int = 100,
    credentials: dict[str, str] | None = None,
    client: Any | None = None,
    session_factory: Any = SessionLocal,
) -> dict[str, Any]:
    """Fetch authenticated scope data and persist complete snapshots atomically.

    No active scope policies are registered here. Each saved Asset is inactive,
    is_in_scope=False and authorization_state=pending_review (or incomplete).
    """
    normalized_platform = platform.strip().lower()
    if normalized_platform not in {"hackerone", "bugcrowd", "intigriti"}:
        raise ScopeProviderError(f"Unsupported scope import platform: {normalized_platform}")
    safe_limit = max(1, min(int(limit), MAX_IMPORT_PROGRAMS))
    creds = credentials if credentials is not None else get_platform_credentials(normalized_platform)
    credentials_valid, missing_credentials = validate_scope_import_credentials(
        normalized_platform,
        creds,
    )
    if not credentials_valid:
        env_names = ", ".join(
            f"{normalized_platform.upper()}_{field.upper()}"
            for field in missing_credentials
        )
        raise ScopeProviderError(
            f"{normalized_platform.title()} scope import requires researcher credentials: {env_names}"
        )
    provider = make_scope_provider(normalized_platform, creds, client=client)

    # Finish provider retrieval before opening a DB transaction. API failures
    # therefore cannot leave a partially updated program catalogue.
    programs = await provider.fetch_programs(limit=safe_limit)

    session = session_factory()
    try:
        results = [_persist_program_snapshot(session, item) for item in programs]
        session.commit()
    except Exception:
        session.rollback()
        logger.exception("Scope snapshot persistence failed for platform=%s", normalized_platform)
        raise
    finally:
        session.close()

    return {
        "platform": normalized_platform,
        "retrieved_programs": len(programs),
        "imported": sum(1 for item in results if item["status"] == "imported"),
        "unchanged": sum(1 for item in results if item["status"] == "unchanged"),
        "incomplete": sum(1 for item in results if item["scope_state"] == "imported_incomplete"),
        "assets_stored": sum(int(item["assets"]) for item in results),
        "authorization_enabled": False,
        "results": results,
    }
