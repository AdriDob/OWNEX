"""Paired device registry: tokens, permissions, revocation.

Tokens are random 256-bit values stored as SHA-256 hashes only — the raw
token is returned once at pairing completion and never persisted.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import time
from pathlib import Path
from typing import Any

from gateway.config import DEVICE_TOKEN_TTL_SECONDS, data_dir

# Scopes a device token can carry. Anything not listed is denied.
SCOPES = {
    "status:read",
    "earn:read",
    "notifications:read",
    "notifications:write",
    "approvals:read",
    "approvals:write",
    "chat:use",
}

DEFAULT_SCOPES = ["status:read", "earn:read", "notifications:read", "approvals:read"]


def _store_path() -> Path:
    return data_dir() / "devices.json"


def _load() -> dict[str, Any]:
    try:
        return json.loads(_store_path().read_text())
    except (OSError, json.JSONDecodeError):
        return {"devices": {}}


def _save(data: dict[str, Any]) -> None:
    _store_path().write_text(json.dumps(data, indent=2))


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_device(name: str, public_key_pem: str, permissions: list[str] | None = None) -> tuple[dict, str]:
    """Register a paired device. Returns (device_record, raw_token)."""
    data = _load()
    device_id = f"dev-{secrets.token_hex(6)}"
    token = secrets.token_urlsafe(32)
    now = time.time()
    record = {
        "id": device_id,
        "name": name[:80],
        "public_key_pem": public_key_pem,
        "permissions": sorted(set(permissions or DEFAULT_SCOPES) & SCOPES),
        "token_hash": _hash_token(token),
        "token_expires_at": now + DEVICE_TOKEN_TTL_SECONDS,
        "created_at": now,
        "last_seen_at": None,
        "revoked": False,
        "muted_categories": [],
    }
    data["devices"][device_id] = record
    _save(data)
    return record, token


def resolve_token(token: str) -> dict | None:
    """Return the device record for a valid, unexpired, unrevoked token."""
    if not token:
        return None
    data = _load()
    th = _hash_token(token)
    for rec in data["devices"].values():
        if rec.get("token_hash") == th:
            if rec.get("revoked"):
                return None
            if rec.get("token_expires_at", 0) < time.time():
                return None
            rec["last_seen_at"] = time.time()
            _save(data)
            return rec
    return None


def has_scope(device: dict, scope: str) -> bool:
    return scope in (device.get("permissions") or [])


def get_device(device_id: str) -> dict | None:
    return _load()["devices"].get(device_id)


def set_muted_categories(device_id: str, categories: list[str]) -> bool:
    """Replace the device's muted notification categories ([] unmutes all)."""
    data = _load()
    rec = data["devices"].get(device_id)
    if not rec:
        return False
    rec["muted_categories"] = sorted({c[:40] for c in categories if c})
    _save(data)
    return True


def muted_categories(device_id: str) -> set[str]:
    rec = _load()["devices"].get(device_id) or {}
    return set(rec.get("muted_categories") or [])


def list_devices() -> list[dict]:
    data = _load()
    out = []
    for rec in data["devices"].values():
        out.append(
            {
                "id": rec["id"],
                "name": rec.get("name"),
                "permissions": rec.get("permissions", []),
                "created_at": rec.get("created_at"),
                "last_seen_at": rec.get("last_seen_at"),
                "revoked": rec.get("revoked", False),
                "token_expires_at": rec.get("token_expires_at"),
            }
        )
    return sorted(out, key=lambda d: d.get("created_at") or 0)


def revoke_device(device_id: str) -> bool:
    data = _load()
    rec = data["devices"].get(device_id)
    if not rec:
        return False
    rec["revoked"] = True
    _save(data)
    return True


def set_permissions(device_id: str, permissions: list[str]) -> bool:
    data = _load()
    rec = data["devices"].get(device_id)
    if not rec:
        return False
    rec["permissions"] = sorted(set(permissions) & SCOPES)
    _save(data)
    return True


def rotate_token(device_id: str) -> tuple[dict, str] | None:
    """Issue a fresh token for a device (old hash replaced → old token dies)."""
    data = _load()
    rec = data["devices"].get(device_id)
    if not rec or rec.get("revoked"):
        return None
    token = secrets.token_urlsafe(32)
    rec["token_hash"] = _hash_token(token)
    rec["token_expires_at"] = time.time() + DEVICE_TOKEN_TTL_SECONDS
    _save(data)
    return rec, token
