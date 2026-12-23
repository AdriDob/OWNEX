"""Auth contract tests for the /api/workspace facade router.

Unlike tests/test_workspace_api.py (which overrides require_session), these
tests exercise the REAL ``require_session`` dependency so the 401 behaviour
stays honest: valid token passes, missing/invalid/expired tokens are rejected.
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.routers.workspace import router
from cores.auth.auth import create_token

app = FastAPI()
app.include_router(router)
client = TestClient(app)

_PATH = "/api/workspace/health"


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_valid_token_is_accepted() -> None:
    token = create_token({"sub": "contract-test-device", "meta": {"raw": "ownex-workspace"}})
    r = client.get(_PATH, headers=_bearer(token))
    assert r.status_code == 200
    assert r.json()["api"] == "ok"


def test_missing_token_is_rejected() -> None:
    r = client.get(_PATH)
    assert r.status_code == 401


def test_invalid_token_is_rejected() -> None:
    r = client.get(_PATH, headers=_bearer("not-a-real-token"))
    assert r.status_code == 401


def test_tampered_token_is_rejected() -> None:
    token = create_token({"sub": "contract-test-device"})
    body, sig = token.rsplit(".", 1)
    tampered = f"{body}.{'0' * len(sig)}"
    r = client.get(_PATH, headers=_bearer(tampered))
    assert r.status_code == 401


def test_expired_token_is_rejected() -> None:
    token = create_token({"sub": "contract-test-device"}, ttl=-60)
    r = client.get(_PATH, headers=_bearer(token))
    assert r.status_code == 401
    assert "expired" in r.json()["detail"].lower()
