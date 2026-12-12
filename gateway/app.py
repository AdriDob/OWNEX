"""OWNEX Remote Gateway — FastAPI app.

Allowlisted endpoints only. Device auth via per-device bearer tokens
(``Authorization: Bearer <token>``); PC-side management via the regular
OWNEX session (``require_session``). Disabled by default — run explicitly
with ``python -m gateway`` after enabling in config.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections import defaultdict, deque
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from gateway import audit, devices, pairing
from gateway.certs import current_fingerprint
from gateway.config import (
    RATE_LIMIT_MUTATION_PER_MINUTE,
    RATE_LIMIT_PER_MINUTE,
    instance_id,
    lan_addresses,
    load_config,
)

logger = logging.getLogger("ownex.gateway")

# ── Rate limiting (per device id, sliding window) ────────────────────

_hits: dict[str, deque[float]] = defaultdict(deque)


def _rate_limit(key: str, limit: int) -> None:
    now = time.time()
    window = _hits[key]
    while window and window[0] < now - 60:
        window.popleft()
    if len(window) >= limit:
        raise HTTPException(status_code=429, detail="rate_limited")
    window.append(now)


# ── Device auth ──────────────────────────────────────────────────────


def require_device(scope: str):
    """Dependency factory: bearer device token + permission scope."""

    async def dep(request: Request) -> dict[str, Any]:
        token = ""
        auth = request.headers.get("authorization", "")
        if auth.startswith("Bearer "):
            token = auth.removeprefix("Bearer ").strip()
        device = devices.resolve_token(token)
        if device is None:
            raise HTTPException(status_code=401, detail="invalid_or_expired_device_token")
        if not devices.has_scope(device, scope):
            raise HTTPException(status_code=403, detail=f"missing_scope:{scope}")
        _rate_limit(f"dev:{device['id']}", RATE_LIMIT_PER_MINUTE)
        request.state.device = device
        # Read-side audit: mutations are audited by _audit_wrap/chat instead.
        if request.method in ("GET", "HEAD"):
            audit.record(device["id"], f"read {request.url.path}", scope)
        return device

    return dep


def require_device_write(scope: str):
    """Like require_device but with the stricter mutation rate limit."""
    base = require_device(scope)

    async def dep(request: Request) -> dict[str, Any]:
        device = await base(request)
        _rate_limit(f"devw:{device['id']}", RATE_LIMIT_MUTATION_PER_MINUTE)
        return device

    return dep


# ── Idempotency for mutations ────────────────────────────────────────

_idem_cache: dict[tuple[str, str], tuple[str, float]] = {}
_IDEM_TTL = 300


def idempotent(device_id: str, key: str | None, produce) -> Any:
    """Return cached result for a repeated (device, idempotency-key) pair."""
    if not key:
        return produce()
    cache_key = (device_id, key)
    hit = _idem_cache.get(cache_key)
    if hit and hit[1] > time.time():
        return JSONResponse(json.loads(hit[0]), status_code=200)
    result = produce()
    body = result if isinstance(result, dict) else {"result": result}
    _idem_cache[cache_key] = (json.dumps(body, default=str), time.time() + _IDEM_TTL)
    if len(_idem_cache) > 1000:
        for k, (_, exp) in list(_idem_cache.items()):
            if exp < time.time():
                _idem_cache.pop(k, None)
    return result


def _audit_wrap(device: dict, action: str, scope: str, params: dict | None, key: str | None, fn):
    t0 = time.time()
    try:
        result = fn()
        audit.record(device["id"], action, scope, params, key, "ok", (time.time() - t0) * 1000)
        return result
    except Exception as exc:
        audit.record(device["id"], action, scope, params, key, f"error:{type(exc).__name__}", (time.time() - t0) * 1000)
        raise


# ── PC-side management auth (OWNEX session) ──────────────────────────

from api.middleware.session_auth import require_session  # noqa: E402

manage_auth = Depends(require_session)


# ── Request models ───────────────────────────────────────────────────


class PairingComplete(BaseModel):
    pairing_id: str
    device_name: str = "device"
    public_key_pem: str
    signature: str = Field(description="base64 signature over the pairing challenge")
    permissions: list[str] | None = None


class ChatRequest(BaseModel):
    message: str
    history: list[dict[str, str]] = Field(default_factory=list)


class MuteRequest(BaseModel):
    category: str | None = None
    muted: bool = True


# ── App ──────────────────────────────────────────────────────────────


def create_app() -> FastAPI:
    app = FastAPI(title="OWNEX Remote Gateway", docs_url=None, redoc_url=None, openapi_url=None)

    # ── Public ──────────────────────────────────────────────────────

    @app.get("/v1/info")
    def info() -> dict[str, Any]:
        return {
            "service": "ownex-gateway",
            "instance": instance_id(),
            "cert_sha256": current_fingerprint(),
            "addresses": [{"host": ip, "port": load_config().get("port", 8443)} for ip in lan_addresses()],
            "tls": True,
        }

    @app.post("/v1/pairing/complete")
    def pairing_complete(body: PairingComplete, request: Request) -> dict[str, Any]:
        _rate_limit(f"pair:{request.client.host if request.client else 'x'}", 10)
        result = pairing.complete_pairing(
            body.pairing_id,
            body.device_name,
            body.public_key_pem,
            body.signature,
            body.permissions,
        )
        audit.record(
            result.get("device_id", body.pairing_id),
            "pairing.complete",
            "pairing",
            {"device_name": body.device_name},
            None,
            "ok" if result.get("ok") else f"error:{result.get('error')}",
        )
        return result

    # ── PC management (OWNEX session) ────────────────────────────────

    @app.post("/manage/pairing/start", dependencies=[manage_auth])
    def pairing_start() -> dict[str, Any]:
        return pairing.create_pairing()

    @app.get("/manage/devices", dependencies=[manage_auth])
    def devices_list() -> dict[str, Any]:
        return {"devices": devices.list_devices()}

    @app.post("/manage/devices/{device_id}/revoke", dependencies=[manage_auth])
    def devices_revoke(device_id: str) -> dict[str, Any]:
        ok = devices.revoke_device(device_id)
        if not ok:
            raise HTTPException(status_code=404, detail="device_not_found")
        return {"revoked": True, "device_id": device_id}

    @app.post("/manage/devices/{device_id}/permissions", dependencies=[manage_auth])
    async def devices_permissions(device_id: str, body: dict[str, Any]) -> dict[str, Any]:
        perms = body.get("permissions", [])
        if not isinstance(perms, list):
            raise HTTPException(status_code=422, detail="permissions must be a list")
        ok = devices.set_permissions(device_id, [str(p) for p in perms])
        if not ok:
            raise HTTPException(status_code=404, detail="device_not_found")
        return {"device_id": device_id, "permissions": perms}

    @app.post("/manage/devices/{device_id}/rotate-token", dependencies=[manage_auth])
    def devices_rotate(device_id: str) -> dict[str, Any]:
        rotated = devices.rotate_token(device_id)
        if rotated is None:
            raise HTTPException(status_code=404, detail="device_not_found_or_revoked")
        rec, token = rotated
        return {"device_id": device_id, "device_token": token, "token_expires_at": rec["token_expires_at"]}

    @app.get("/manage/audit", dependencies=[manage_auth])
    def audit_recent(limit: int = Query(100, ge=1, le=500)) -> dict[str, Any]:
        return {"entries": audit.recent(limit)}

    # ── Device: status ──────────────────────────────────────────────

    @app.get("/v1/status", dependencies=[Depends(require_device("status:read"))])
    def status() -> dict[str, Any]:
        out: dict[str, Any] = {"gateway": "ok", "instance": instance_id()}
        try:
            import httpx

            r = httpx.get("http://127.0.0.1:8000/api/health", timeout=2.0)
            out["backend"] = {"reachable": r.status_code == 200, "status_code": r.status_code}
        except Exception:
            out["backend"] = {"reachable": False}
        return out

    # ── Device: earn (read-only) ────────────────────────────────────

    @app.get("/v1/earn/next-action", dependencies=[Depends(require_device("earn:read"))])
    def earn_next_action() -> dict[str, Any]:
        from core.opportunity.guided_earning import next_best_action

        try:
            return {"ok": True, "action": next_best_action()}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    @app.get("/v1/earn/workbank", dependencies=[Depends(require_device("earn:read"))])
    def earn_workbank(limit: int = Query(100, ge=1, le=500)) -> dict[str, Any]:
        from cores.direct_work_engine.workbank import get_workbank

        data = get_workbank().to_dict()
        items = data.get("items", [])
        return {
            "total": len(items),
            "items": items[:limit],
            "items_truncated": len(items) > limit,
            "store_path": data.get("store_path"),
            "persistence_error": data.get("persistence_error"),
        }

    # ── Device: notifications tray ──────────────────────────────────

    def _notif_dict(n) -> dict[str, Any]:
        ts = n.created_at
        return {
            "id": n.id,
            "category": n.category or "sistema",
            "severity": n.severity or "info",
            "title": n.title,
            "body": n.message,
            "created_at": ts.isoformat() if ts else None,
            "read": n.is_read == "true",
            "archived": n.archived == "true",
            "pinned": n.pinned == "true",
            "link": n.link,
        }

    @app.get("/v1/notifications", dependencies=[Depends(require_device("notifications:read"))])
    def notifications_list(
        request: Request,
        since_id: int = Query(0, ge=0),
        unread: bool | None = Query(None),
        category: str | None = Query(None),
        include_muted: bool = Query(False),
        group: bool = Query(False),
        limit: int = Query(50, ge=1, le=200),
    ) -> dict[str, Any]:
        from database.db import SessionLocal
        from database.models import Notification

        device = request.state.device
        muted = set() if include_muted else devices.muted_categories(device["id"])
        session = SessionLocal()
        try:
            q = session.query(Notification).filter(Notification.archived != "true")
            if since_id:
                q = q.filter(Notification.id > since_id)
            if unread is True:
                q = q.filter(Notification.is_read != "true")
            if category:
                q = q.filter(Notification.category == category)
            rows = q.order_by(Notification.id.desc()).limit(limit).all()
            rows = [n for n in reversed(rows) if (n.category or "sistema") not in muted]
            items = [_notif_dict(n) for n in rows]
            if group:
                buckets: dict[tuple[str, str], dict[str, Any]] = {}
                for d in items:
                    key = (d["category"], d["title"])
                    if key not in buckets:
                        buckets[key] = {**d, "count": 0, "read": True, "ids": []}
                    b = buckets[key]
                    b["count"] += 1
                    b["read"] = b["read"] and d["read"]
                    b["ids"].append(d["id"])
                items = list(buckets.values())
            return {
                "notifications": items,
                "muted_categories": sorted(muted),
                "synced_at": time.time(),
            }
        finally:
            session.close()

    @app.put("/v1/notifications/mute", dependencies=[Depends(require_device_write("notifications:write"))])
    def notifications_mute(body: MuteRequest, request: Request) -> dict[str, Any]:
        device = request.state.device
        muted = devices.muted_categories(device["id"])
        if body.category is None:
            muted = set() if not body.muted else muted
        elif body.muted:
            muted.add(body.category[:40])
        else:
            muted.discard(body.category[:40])
        devices.set_muted_categories(device["id"], sorted(muted))
        audit.record(device["id"], "notifications.mute", "notifications:write", {"category": body.category, "muted": body.muted})
        return {"muted_categories": sorted(muted)}

    @app.get("/v1/notifications/stream", dependencies=[Depends(require_device("notifications:read"))])
    async def notifications_stream(request: Request, since_id: int = Query(0, ge=0)) -> StreamingResponse:
        from database.db import SessionLocal
        from database.models import Notification

        muted = devices.muted_categories(request.state.device["id"])

        async def event_stream():
            last_id = since_id
            idle = 0
            while True:
                session = SessionLocal()
                try:
                    rows = (
                        session.query(Notification)
                        .filter(Notification.id > last_id, Notification.archived != "true")
                        .order_by(Notification.id)
                        .limit(100)
                        .all()
                    )
                    for n in rows:
                        last_id = n.id
                        if (n.category or "sistema") in muted:
                            continue
                        yield f"id: {n.id}\ndata: {json.dumps(_notif_dict(n), default=str)}\n\n"
                    idle = 0 if rows else idle + 1
                finally:
                    session.close()
                if idle and idle % 8 == 0:
                    yield ": keepalive\n\n"
                await asyncio.sleep(2)

        return StreamingResponse(
            event_stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
        )

    @app.post("/v1/notifications/{notification_id}/{action}", dependencies=[Depends(require_device_write("notifications:write"))])
    def notifications_action(
        notification_id: int,
        action: str,
        request: Request,
        x_idempotency_key: str | None = Header(None),
    ) -> dict[str, Any]:
        if action not in ("read", "archive", "pin"):
            raise HTTPException(status_code=404, detail="unknown_action")
        device = request.state.device if hasattr(request.state, "device") else {"id": "unknown"}

        def _do():
            from database.db import SessionLocal
            from database.models import Notification

            session = SessionLocal()
            try:
                row = session.query(Notification).filter(Notification.id == notification_id).first()
                if row is None:
                    raise HTTPException(status_code=404, detail="not_found")
                if action == "read":
                    row.is_read = "true"
                elif action == "archive":
                    row.archived = "false" if row.archived == "true" else "true"
                else:
                    row.pinned = "false" if row.pinned == "true" else "true"
                session.commit()
                return _notif_dict(row)
            finally:
                session.close()

        return _audit_wrap(
            device,
            f"notification.{action}",
            "notifications:write",
            {"id": notification_id},
            x_idempotency_key,
            lambda: idempotent(device["id"], x_idempotency_key, _do),
        )

    # ── Device: approvals (canonical MobileApproval store) ──────────

    def _approval_dict(a) -> dict[str, Any]:
        return {
            "id": a.id,
            "entity_type": a.entity_type,
            "entity_id": a.entity_id,
            "title": a.title,
            "description": a.description,
            "status": a.status,
            "priority": a.priority,
            "created_at": a.created_at.isoformat() if a.created_at else None,
        }

    @app.get("/v1/approvals/pending", dependencies=[Depends(require_device("approvals:read"))])
    def approvals_pending(limit: int = Query(50, ge=1, le=200)) -> dict[str, Any]:
        from database.db import SessionLocal
        from database.models import MobileApproval

        session = SessionLocal()
        try:
            rows = session.query(MobileApproval).filter(MobileApproval.status == "pending").order_by(MobileApproval.created_at.desc()).limit(limit).all()
            return {"approvals": [_approval_dict(a) for a in rows], "synced_at": time.time()}
        finally:
            session.close()

    @app.post("/v1/approvals/{approval_id}/{decision}", dependencies=[Depends(require_device_write("approvals:write"))])
    def approvals_decide(
        approval_id: int,
        decision: str,
        request: Request,
        body: dict[str, Any] | None = None,
        x_idempotency_key: str | None = Header(None),
    ) -> dict[str, Any]:
        if decision not in ("approve", "reject"):
            raise HTTPException(status_code=404, detail="unknown_decision")
        device = getattr(request.state, "device", None) or {"id": "unknown"}

        def _do():
            from datetime import UTC, datetime

            from database.db import SessionLocal
            from database.models import MobileApproval

            session = SessionLocal()
            try:
                a = session.query(MobileApproval).filter(MobileApproval.id == approval_id).first()
                if a is None:
                    raise HTTPException(status_code=404, detail="approval_not_found")
                if a.status != "pending":
                    raise HTTPException(status_code=409, detail=f"already_{a.status}")
                a.status = "approved" if decision == "approve" else "rejected"
                a.approved_by = f"gateway:{device['id']}"
                a.approved_at = datetime.now(UTC)
                if decision == "reject" and body:
                    a.rejection_reason = str(body.get("reason", ""))[:500]
                session.commit()
                return _approval_dict(a)
            finally:
                session.close()

        return _audit_wrap(
            device,
            f"approval.{decision}",
            "approvals:write",
            {"approval_id": approval_id},
            x_idempotency_key,
            lambda: idempotent(device["id"], x_idempotency_key, _do),
        )

    # ── Device: chat (COPILOT provider router) ──────────────────────

    @app.post("/v1/chat", dependencies=[Depends(require_device_write("chat:use"))])
    async def chat(body: ChatRequest, request: Request) -> dict[str, Any]:
        device = getattr(request.state, "device", None) or {"id": "unknown"}
        t0 = time.time()
        try:
            from core.copilot.providers.router import TASK_CHAT, get_provider_router

            messages = list(body.history) + [{"role": "user", "content": body.message}]
            response = await get_provider_router().route(task_type=TASK_CHAT, messages=messages)
            audit.record(device["id"], "chat", "chat:use", {"message": body.message[:200]}, None, "ok", (time.time() - t0) * 1000)
            return {
                "content": response.content,
                "provider": response.provider,
                "model": response.model,
                "error": response.error,
                "duration_ms": response.duration_ms,
            }
        except Exception as exc:
            audit.record(device["id"], "chat", "chat:use", None, None, f"error:{type(exc).__name__}", (time.time() - t0) * 1000)
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    return app


app = create_app()
