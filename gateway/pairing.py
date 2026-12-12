"""QR pairing: one-time, short-lived challenges with proof-of-possession.

Flow:
1. PC (authenticated session) calls ``create_pairing`` → gets payload for QR.
2. Device scans QR → generates a keypair → signs the challenge → calls
   ``complete_pairing`` with (pairing_id, name, public_key, signature).
3. Gateway verifies signature over the challenge, consumes the pairing
   (single use), issues a device token.
"""

from __future__ import annotations

import base64
import json
import secrets
import time
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, padding, rsa

from gateway.certs import current_fingerprint
from gateway.config import PAIRING_TTL_SECONDS, data_dir, instance_id, lan_addresses, load_config
from gateway.devices import SCOPES, create_device


def _store_path() -> Path:
    return data_dir() / "pairings.json"


def _load() -> dict[str, Any]:
    try:
        return json.loads(_store_path().read_text())
    except (OSError, json.JSONDecodeError):
        return {"pairings": {}}


def _save(data: dict[str, Any]) -> None:
    _store_path().write_text(json.dumps(data, indent=2))


def create_pairing() -> dict[str, Any]:
    """Create a one-time pairing offer (called from the authenticated PC side)."""
    data = _load()
    now = time.time()
    # Opportunistic cleanup of expired offers.
    data["pairings"] = {k: v for k, v in data["pairings"].items() if v.get("expires_at", 0) > now}

    pairing_id = f"pair-{secrets.token_hex(8)}"
    challenge = secrets.token_urlsafe(24)
    addrs = lan_addresses()
    port = int(load_config().get("port", 8443))
    record = {
        "id": pairing_id,
        "challenge": challenge,
        "created_at": now,
        "expires_at": now + PAIRING_TTL_SECONDS,
        "used": False,
    }
    data["pairings"][pairing_id] = record
    _save(data)

    primary = addrs[0] if addrs else "127.0.0.1"
    qr_payload = {
        "v": 1,
        "type": "ownex-gateway-pair",
        "instance": instance_id(),
        "pairing_id": pairing_id,
        "challenge": challenge,
        "host": primary,
        "port": port,
        "cert_sha256": current_fingerprint(),
        "tls": True,
    }
    return {
        "pairing_id": pairing_id,
        "expires_at": record["expires_at"],
        "qr_payload": qr_payload,
        "qr_json": json.dumps(qr_payload, separators=(",", ":")),
        "addresses": [{"host": ip, "port": port} for ip in addrs] or [{"host": "127.0.0.1", "port": port}],
    }


def _verify_signature(public_key_pem: str, challenge: str, signature_b64: str) -> bool:
    """Verify the device proves possession of the private key for public_key_pem.

    Signature input is exactly the pairing challenge string. Supports
    Ed25519, ECDSA (P-256) and RSA-PSS keys.
    """
    try:
        pub = serialization.load_pem_public_key(public_key_pem.encode())
        sig = base64.b64decode(signature_b64)
        message = challenge.encode()
        if isinstance(pub, ed25519.Ed25519PublicKey):
            pub.verify(sig, message)
            return True
        if isinstance(pub, ec.EllipticCurvePublicKey):
            pub.verify(sig, message, ec.ECDSA(hashes.SHA256()))
            return True
        if isinstance(pub, rsa.RSAPublicKey):
            pub.verify(sig, message, padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=padding.PSS.MAX_LENGTH), hashes.SHA256())
            return True
    except (InvalidSignature, ValueError, TypeError):
        return False
    return False


def complete_pairing(
    pairing_id: str,
    device_name: str,
    public_key_pem: str,
    signature_b64: str,
    permissions: list[str] | None = None,
) -> dict[str, Any]:
    """Consume a pairing offer and issue a device token."""
    data = _load()
    record = data["pairings"].get(pairing_id)
    if not record:
        return {"ok": False, "error": "unknown_pairing"}
    if record.get("used"):
        return {"ok": False, "error": "pairing_already_used"}
    if record.get("expires_at", 0) < time.time():
        return {"ok": False, "error": "pairing_expired"}

    if not _verify_signature(public_key_pem, record["challenge"], signature_b64):
        return {"ok": False, "error": "bad_signature"}

    record["used"] = True
    record["used_at"] = time.time()
    _save(data)

    perms = sorted(set(permissions or []) & SCOPES) if permissions else None
    device, token = create_device(device_name or "device", public_key_pem, perms)
    return {
        "ok": True,
        "device_id": device["id"],
        "device_token": token,
        "permissions": device["permissions"],
        "token_expires_at": device["token_expires_at"],
    }
