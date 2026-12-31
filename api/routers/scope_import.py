"""Authenticated, read-only program scope import endpoints."""

from __future__ import annotations

import logging
from typing import Literal

from fastapi import APIRouter, HTTPException, Query

from core.scope_import.providers import ScopeProviderError
from core.scope_import.service import sync_scope_provider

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
        if "Company Admin credentials" in detail or "disabled" in detail.lower():
            status_code = 501
        else:
            status_code = 400 if "requires " in detail or "Unsupported" in detail else 502
        raise HTTPException(status_code=status_code, detail=detail) from exc
    except Exception as exc:
        logger.exception("Scope import failed for platform=%s", platform)
        raise HTTPException(
            status_code=500,
            detail="Scope import failed before a complete snapshot could be persisted.",
        ) from exc
