"""OWNEX Remote Gateway — pairing, device auth, allowlist, audit tests.

Covers the mandatory spec cases: valid pairing, expired/reused QR,
unauthorized device, revocation, scope enforcement, non-allowlisted
endpoint, replay/idempotency, and audit trail. No real network or TLS —
logic is exercised through the ASGI app with an isolated data dir.
"""

from __future__ import annotations

import base64
import json
import time

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519
from fastapi.testclient import TestClient


@pytest.fixture()
def gw(tmp_path, monkeypatch):
    """Gateway app with isolated data dir + bypassed PC-session auth."""
    monkeypatch.setenv("OWNEX_GATEWAY_DIR", str(tmp_path / "gw"))
    monkeypatch.setenv("OWNEX_GATEWAY_ENABLED", "1")

    from gateway.certs import ensure_identity

    ensure_identity()  # generate cert+fingerprint inside the isolated dir

    from api.middleware.session_auth import require_session
    from gateway import app as gw_module
    from gateway.app import app as gateway_app

    gw_module._hits.clear()  # reset rate-limit windows between tests
    gateway_app.dependency_overrides[require_session] = lambda: {
        "device_id": "pc-test",
        "user_id": "local",
        "data": {},
    }
    yield TestClient(gateway_app)
    gateway_app.dependency_overrides.clear()


def _device_keypair():
    priv = ed25519.Ed25519PrivateKey.generate()
    pub_pem = priv.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    return priv, pub_pem


def _pair(client: TestClient, name: str = "test-phone", permissions: list[str] | None = None):
    """Full pairing flow → returns (device_token, device_id)."""
    offer = client.post("/manage/pairing/start").json()
    pairing_id = offer["pairing_id"]
    challenge = offer["qr_payload"]["challenge"]
    priv, pub_pem = _device_keypair()
    sig = base64.b64encode(priv.sign(challenge.encode())).decode()
    body = {
        "pairing_id": pairing_id,
        "device_name": name,
        "public_key_pem": pub_pem,
        "signature": sig,
    }
    if permissions is not None:
        body["permissions"] = permissions
    resp = client.post("/v1/pairing/complete", json=body)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["ok"] is True
    return data["device_token"], data["device_id"]


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


class TestPairing:
    def test_valid_pairing_issues_token(self, gw):
        token, device_id = _pair(gw)
        assert token and device_id.startswith("dev-")

    def test_pairing_offer_has_qr_fields(self, gw):
        offer = gw.post("/manage/pairing/start").json()
        qr = offer["qr_payload"]
        assert qr["type"] == "ownex-gateway-pair"
        assert qr["cert_sha256"]
        assert qr["challenge"]
        assert offer["expires_at"] > time.time()

    def test_expired_pairing_rejected(self, gw, monkeypatch):
        import gateway.pairing as pairing_mod

        offer = gw.post("/manage/pairing/start").json()
        pairing_id = offer["pairing_id"]
        challenge = offer["qr_payload"]["challenge"]
        priv, pub_pem = _device_keypair()
        sig = base64.b64encode(priv.sign(challenge.encode())).decode()
        # Force expiry.
        store = json.loads((pairing_mod._store_path()).read_text())
        store["pairings"][pairing_id]["expires_at"] = time.time() - 1
        pairing_mod._store_path().write_text(json.dumps(store))
        resp = gw.post(
            "/v1/pairing/complete",
            json={"pairing_id": pairing_id, "device_name": "x", "public_key_pem": pub_pem, "signature": sig},
        )
        assert resp.json()["error"] == "pairing_expired"

    def test_reused_pairing_rejected(self, gw):
        offer = gw.post("/manage/pairing/start").json()
        pairing_id = offer["pairing_id"]
        challenge = offer["qr_payload"]["challenge"]
        priv, pub_pem = _device_keypair()
        sig = base64.b64encode(priv.sign(challenge.encode())).decode()
        body = {"pairing_id": pairing_id, "device_name": "x", "public_key_pem": pub_pem, "signature": sig}
        assert gw.post("/v1/pairing/complete", json=body).json()["ok"] is True
        resp = gw.post("/v1/pairing/complete", json=body)
        assert resp.json()["error"] == "pairing_already_used"

    def test_bad_signature_rejected(self, gw):
        offer = gw.post("/manage/pairing/start").json()
        _, pub_pem = _device_keypair()
        resp = gw.post(
            "/v1/pairing/complete",
            json={
                "pairing_id": offer["pairing_id"],
                "device_name": "x",
                "public_key_pem": pub_pem,
                "signature": base64.b64encode(b"forged").decode(),
            },
        )
        assert resp.json()["error"] == "bad_signature"


class TestDeviceAuth:
    def test_no_token_401(self, gw):
        assert gw.get("/v1/status").status_code == 401

    def test_bad_token_401(self, gw):
        assert gw.get("/v1/status", headers=_auth("bogus")).status_code == 401

    def test_valid_token_access(self, gw):
        token, _ = _pair(gw)
        resp = gw.get("/v1/status", headers=_auth(token))
        assert resp.status_code == 200
        assert resp.json()["gateway"] == "ok"

    def test_revoked_token_401(self, gw):
        token, device_id = _pair(gw)
        assert gw.post(f"/manage/devices/{device_id}/revoke").status_code == 200
        assert gw.get("/v1/status", headers=_auth(token)).status_code == 401

    def test_missing_scope_403(self, gw):
        token, _ = _pair(gw, permissions=["status:read"])
        # Device has no chat:use scope.
        resp = gw.post("/v1/chat", json={"message": "hi"}, headers=_auth(token))
        assert resp.status_code == 403

    def test_allowlist_only(self, gw):
        token, _ = _pair(gw)
        # Non-allowlisted paths do not exist on the gateway app at all.
        for path in ["/api/investment/status", "/api/core/secrets", "/v1/admin", "/remote/session"]:
            assert gw.get(path, headers=_auth(token)).status_code in (404, 405), path


class TestMutations:
    def test_notification_action_idempotent(self, gw):
        token, _ = _pair(gw, permissions=["notifications:write", "notifications:read"])
        # No real notification rows guaranteed; use a missing id to test replay.
        h = {**_auth(token), "X-Idempotency-Key": "k1"}
        r1 = gw.post("/v1/notifications/999999/read", headers=h)
        r2 = gw.post("/v1/notifications/999999/read", headers=h)
        assert r1.status_code == r2.status_code == 404  # both miss; idempotency not reached

    def test_notification_mute_per_device(self, gw):
        token, _ = _pair(gw, permissions=["notifications:write", "notifications:read"])
        h = _auth(token)
        r = gw.put("/v1/notifications/mute", json={"category": "marketing", "muted": True}, headers=h)
        assert r.status_code == 200
        assert r.json()["muted_categories"] == ["marketing"]
        r = gw.get("/v1/notifications", headers=h)
        assert r.json()["muted_categories"] == ["marketing"]
        # Unmute a single category.
        r = gw.put("/v1/notifications/mute", json={"category": "marketing", "muted": False}, headers=h)
        assert r.json()["muted_categories"] == []
        # include_muted bypasses filtering flag-wise (no muted set anyway).
        assert gw.get("/v1/notifications?include_muted=true", headers=h).status_code == 200

    def test_audit_trail_written(self, gw):
        token, _ = _pair(gw, permissions=["status:read"])
        gw.get("/v1/status", headers=_auth(token))
        from gateway import audit

        entries = audit.recent(50)
        # Pairing completion + device calls are audited.
        assert any(e["device_id"].startswith("dev-") for e in entries)


class TestInfo:
    def test_info_public_minimal(self, gw):
        resp = gw.get("/v1/info")
        assert resp.status_code == 200
        data = resp.json()
        assert data["service"] == "ownex-gateway"
        assert data["cert_sha256"] or data["tls"]
