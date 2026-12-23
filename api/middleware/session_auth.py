"""Session-auth dependency for routers mounted OUTSIDE the /api/ prefix.

`AuthMiddleware` only gates paths starting with `/api/`; root-mounted routers
(`/remote`, `/devin`, `/mobile`, ...) bypass it by design. Routers with
security-sensitive endpoints MUST opt in via `require_session` (REST) or
`validate_ws_token` (WebSocket) — see docs/v6.1/PHASE_2/SECURITY_REGRESSION_REPORT.md.
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException, Request, WebSocket

from api.middleware.auth_middleware import SESSION_COOKIE
from cores.auth.session_validator import get_session_validator


def extract_session_token(request: Request) -> str:
    """Bearer header first, then the httpOnly session cookie, then the
    ``?token=`` query param (same contract as WebSocket auth — needed by
    EventSource/SSE clients that cannot set headers)."""
    auth_header = request.headers.get("Authorization", "")
    token = auth_header.removeprefix("Bearer ").strip()
    if not token:
        token = request.cookies.get(SESSION_COOKIE, "").strip()
    if not token:
        token = request.query_params.get("token", "").strip()
    return token


async def require_session(request: Request) -> dict[str, Any]:
    """FastAPI dependency: require a valid session token or raise 401."""
    token = extract_session_token(request)
    if not token:
        raise HTTPException(status_code=401, detail="Authorization header required")

    result = get_session_validator().validate(token)
    if not result.valid:
        raise HTTPException(status_code=401, detail=result.reason or "Invalid or expired token")

    return {
        "device_id": result.device_id,
        "user_id": result.user_id,
        "data": result.data,
    }


def extract_ws_token(websocket: WebSocket) -> str:
    """WS clients authenticate via `?token=` (same contract as /api/ws/terminal
    and the frontend `wsUrl(path, token)` helper)."""
    return websocket.query_params.get("token", "").strip()


async def validate_ws_token(websocket: WebSocket) -> bool:
    """Validate the `?token=` query param. Caller must close the socket itself
    on False (before accept())."""
    token = extract_ws_token(websocket)
    if not token:
        return False
    return get_session_validator().validate(token).valid
