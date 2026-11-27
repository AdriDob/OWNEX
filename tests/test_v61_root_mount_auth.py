"""V6.1 Phase-2 security regression: root-mounted routers must require auth.

Root cause (SECURITY_REGRESSION_REPORT.md NEW-1/2/5): AuthMiddleware only
gates paths starting with /api/; routers mounted at root (/remote, /devin,
/mobile) bypassed it entirely — unauthenticated RCE via /devin/run and
/remote/*, and unauthenticated approval mutations via /mobile/*.

Also covers NEW-3/NEW-4: refresh tokens must not validate as session tokens,
and SessionValidator's max-age check must see the outer iat claim.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    from api.main import app

    return TestClient(app)


@pytest.fixture()
def auth_headers():
    from cores.auth.auth import create_session_token

    return {"Authorization": f"Bearer {create_session_token('test-device')}"}


class TestRootMountedRequireAuth:
    """Every dangerous root-mounted endpoint must 401 without a token."""

    @pytest.mark.parametrize(
        "method,path,payload",
        [
            ("post", "/remote/session", {"device_id": "x", "user_id": "y"}),
            ("post", "/remote/chat", {"session_id": "x", "message": "hi"}),
            ("post", "/remote/approve", {"session_id": "x", "command_id": "c"}),
            ("get", "/remote/session/abc", None),
            ("get", "/remote/history/abc", None),
            ("post", "/devin/run", {"prompt": "id"}),
            ("post", "/devin/refactor", {"file_path": "x.py"}),
            ("post", "/devin/implement", {"feature_description": "x"}),
            ("post", "/devin/debug", {"error_description": "x"}),
            ("post", "/devin/test", {"file_path": "x.py"}),
            ("post", "/devin/optimize", {"file_path": "x.py"}),
            ("post", "/devin/review", {"file_path": "x.py"}),
            ("post", "/devin/plan", {"feature_description": "x"}),
            ("get", "/devin/status", None),
            ("get", "/devin/tasks", None),
            ("get", "/mobile/pending-approvals", None),
            ("post", "/mobile/create-approval", {"title": "x"}),
            ("post", "/mobile/approve/1", None),
            ("post", "/mobile/reject/1", None),
            ("get", "/mobile/approval/1", None),
            ("get", "/mobile/approvals/count", None),
            ("post", "/mobile/copilot/chat", {"messages": []}),
            ("get", "/mobile/status", None),
        ],
    )
    def test_anonymous_gets_401(self, client, method, path, payload):
        kwargs = {"json": payload} if payload is not None else {}
        resp = getattr(client, method)(path, **kwargs)
        assert resp.status_code == 401, f"{method.upper()} {path} → {resp.status_code} (expected 401)"

    def test_bogus_token_gets_401(self, client):
        resp = client.post(
            "/devin/run",
            json={"prompt": "id"},
            headers={"Authorization": "Bearer not-a-real-token"},
        )
        assert resp.status_code == 401

    def test_valid_token_passes_auth_gate(self, client, auth_headers):
        # /devin/status is a safe read endpoint — proves the gate admits
        # authenticated callers (route may still fail downstream, but NOT 401).
        resp = client.get("/devin/status", headers=auth_headers)
        assert resp.status_code != 401


class TestRefreshTokenRejected:
    """NEW-3: refresh tokens must never validate as session tokens."""

    def test_refresh_token_fails_verify_session(self):
        from cores.auth.auth import create_refresh_token, verify_session

        valid, data = verify_session(create_refresh_token("dev-1"))
        assert valid is False
        assert data is None

    def test_refresh_token_gets_401_on_root_mount(self, client):
        from cores.auth.auth import create_refresh_token

        resp = client.get(
            "/mobile/status",
            headers={"Authorization": f"Bearer {create_refresh_token('dev-1')}"},
        )
        assert resp.status_code == 401


class TestSessionValidatorIat:
    """NEW-4: outer iat must reach SessionValidator (max-age check)."""

    def test_verify_session_surfaces_iat(self):
        import time

        from cores.auth.auth import create_session_token, verify_session

        token = create_session_token("dev-iat")
        valid, data = verify_session(token)
        assert valid is True
        assert data is not None
        assert abs(data["iat"] - int(time.time())) < 60

    def test_expired_max_age_rejected(self):
        import json
        import time

        from cores.auth.auth import _b64, _sign, verify_session

        # Hand-craft a token whose outer iat is older than MAX_SESSION_AGE
        # but whose exp is still in the future (isolates the iat check).
        from cores.auth.session_validator import SessionValidator

        old_iat = int(time.time()) - (SessionValidator.MAX_SESSION_AGE + 3600)
        payload = {
            "data": {"sub": "dev-old"},
            "exp": int(time.time()) + 3600,
            "iat": old_iat,
        }
        body = json.dumps(payload, separators=(",", ":"), sort_keys=True)
        token = f"{_b64(body)}.{_sign(body)}"

        valid, data = verify_session(token)
        assert valid is True  # token itself is valid; age check lives in validator
        assert data is not None and data["iat"] == old_iat

        result = SessionValidator().validate(token)
        assert result.valid is False
        assert "maximum age" in (result.reason or "")
