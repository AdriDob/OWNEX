"""Port 8000 = API + official OWNEX Workspace SPA (owner directive, 2026-12-17).

The legacy ``frontend/dist`` Vue build stays on disk as a backup and is never
served. Browsers hitting any non-API path are redirected to the official
Workspace SPA under ``/workspace/``; API clients keep receiving JSON.
"""

from __future__ import annotations

from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def test_app_serves_workspace_spa_not_legacy() -> None:
    """No Mount, no legacy catch-all; '/' JSON for API and redirect for browsers."""
    from fastapi.testclient import TestClient

    import api.main as api_main  # noqa: PLC0415

    for route in api_main.app.routes:
        name = type(route).__name__
        path = getattr(route, "path", "")
        assert name not in ("Mount",), f"static mount detected: {path}"
        assert path != "/{path:path}", "legacy catch-all route detected"

    client = TestClient(api_main.app)

    # API clients keep receiving the JSON owner directive.
    res = client.get("/")
    assert res.status_code == 200
    assert "text/html" not in res.headers.get("content-type", "")
    body = res.json()
    assert body.get("service") == "OWNEX API"
    assert "OWNEX Workspace at /workspace/" in body.get("ui", "")

    # Browsers are redirected to the official Workspace SPA.
    res_html = client.get("/", headers={"Accept": "text/html"}, follow_redirects=False)
    assert res_html.status_code in (307, 308)
    assert res_html.headers.get("location") == "/workspace/"

    # The Workspace SPA is served under /workspace/.
    ws = client.get("/workspace/", headers={"Accept": "text/html"})
    assert ws.status_code == 200
    assert "text/html" in ws.headers.get("content-type", "")
    assert "OWNEX Workspace" in ws.text

    # Legacy client-side routes are redirected to the Workspace, never served
    # from frontend/dist.
    legacy = client.get("/inversiones/trades", headers={"Accept": "text/html"}, follow_redirects=False)
    assert legacy.status_code in (307, 308)
    assert legacy.headers.get("location") == "/workspace/"


def test_recommend_exposes_expected_cash() -> None:
    """Regresión: expected_cash calculado pero omitido del payload (F841)."""
    from pathlib import Path

    src = (Path(__file__).resolve().parent.parent / "api" / "routers" / "direct_work.py").read_text(encoding="utf-8")
    assert '"expected_cash": expected_cash' in src, "expected_cash debe incluirse en el dict de salida de _ranked_to_dict"
    # y el bloque de cálculo existe antes
    calc = src.find("expected_cash_date(rail)")
    use = src.find('"expected_cash": expected_cash')
    assert 0 < calc < use


def test_runpy_never_serves_frontend_again() -> None:
    """Source guard on the historical offender."""
    src = (REPO / "run.py").read_text(encoding="utf-8")
    assert "StaticFiles" not in src, "run.py must not mount static files"
    assert "index.html" not in src, "run.py must not serve the SPA"
    assert "frontend/dist" not in src, "run.py must not reference the dist build"
