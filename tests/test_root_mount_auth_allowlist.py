"""Regression guard: every root-mounted (non-/api) HTTP route must require auth.

Root cause (SECURITY_REGRESSION_REPORT.md NEW-1/2/5 + 2026-12-09 addendum):
AuthMiddleware only gates paths starting with ``/api/``. Routers mounted at
root bypassed it entirely — unauthenticated RCE via ``/remote/*`` and
``/devin/*``, unauthenticated approvals via ``/mobile/*``, and the same gap
existed across ``/voice``, ``/oar``, ``/career``, ``/version-backup``, etc.

This test inspects the *effective* route table of ``api.main.app`` and fails
if any HTTP route outside ``/api`` lacks ``require_session`` in its resolved
dependencies, unless its path is in PUBLIC_ROOT_PATHS. New root-mounted
routers therefore cannot silently reopen the hole — they must either gate
themselves or be explicitly allowlisted here.

WebSocket routes (empty ``methods``) are skipped: they authenticate in-handler
via ``validate_ws_token`` before ``accept()`` (see terminal_ws.py, remote
bridge) — router dependencies do not apply to them.
"""

from __future__ import annotations

# Intentionally public root paths:
# - "/" and the SPA catch-all serve the frontend shell (no data).
# - "/health" is the unauthenticated liveness probe (same contract as
#   PUBLIC_PATHS "/api/health" in AuthMiddleware).
PUBLIC_ROOT_PATHS = {"/", "/{full_path:path}", "/health"}


def _iter_http_routes(app):
    """Yield (path, dependant) for every effective HTTP route on the app."""
    for route in app.routes:
        kind = type(route).__name__
        if kind == "_IncludedRouter":
            for candidate in route.effective_candidates():
                methods = getattr(candidate, "methods", None) or set()
                if not methods or "WEBSOCKET" in methods:
                    continue
                yield candidate.path, getattr(candidate, "dependant", None)
        elif hasattr(route, "path") and hasattr(route, "dependant"):
            methods = getattr(route, "methods", None) or set()
            if methods:
                yield route.path, route.dependant


def _has_require_session(dependant) -> bool:
    if dependant is None:
        return False
    return any(getattr(dep.call, "__name__", "") == "require_session" for dep in dependant.dependencies)


def test_all_root_mounted_routes_require_session():
    from api.main import app

    offenders = []
    for path, dependant in _iter_http_routes(app):
        if path.startswith("/api") or path in PUBLIC_ROOT_PATHS:
            continue
        if not _has_require_session(dependant):
            offenders.append(path)

    assert not offenders, (
        "Root-mounted routes missing require_session (bypass AuthMiddleware): "
        + ", ".join(sorted(set(offenders)))
        + ". Gate the router with dependencies=[Depends(require_session)] "
        "or add the path to PUBLIC_ROOT_PATHS if it is intentionally public."
    )
