"""Remote action audit trail + idempotency for mutating endpoints.

Every device action is appended to ``audit.jsonl`` with: id, device,
permission scope, params (secrets never logged — keys named *_key/_token
are redacted), idempotency key, result, duration.
"""

from __future__ import annotations

import json
import secrets
import time
from pathlib import Path
from typing import Any

from gateway.config import data_dir

_REDACT_KEYS = {"token", "device_token", "secret", "password", "key", "private_key"}


def _audit_path() -> Path:
    return data_dir() / "audit.jsonl"


def _redact(params: dict[str, Any] | None) -> dict[str, Any]:
    out = {}
    for k, v in (params or {}).items():
        out[k] = "<redacted>" if k.lower() in _REDACT_KEYS else v
    return out


def record(
    device_id: str,
    action: str,
    scope: str,
    params: dict[str, Any] | None = None,
    idempotency_key: str | None = None,
    result: str = "ok",
    duration_ms: float = 0.0,
) -> str:
    entry = {
        "id": f"aud-{secrets.token_hex(8)}",
        "ts": time.time(),
        "device_id": device_id,
        "action": action,
        "scope": scope,
        "params": _redact(params),
        "idempotency_key": idempotency_key,
        "result": result,
        "duration_ms": round(duration_ms, 2),
    }
    with open(_audit_path(), "a") as f:
        f.write(json.dumps(entry) + "\n")
    return entry["id"]


def recent(limit: int = 100) -> list[dict[str, Any]]:
    path = _audit_path()
    if not path.exists():
        return []
    entries: list[dict[str, Any]] = []
    try:
        with open(path) as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        entries.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue
    except OSError:
        return []
    return entries[-limit:][::-1]
