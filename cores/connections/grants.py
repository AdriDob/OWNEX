"""Signed operation grants for ``LIVE_ORDER`` — cryptographic authorization.

V5.2 closes the P0 defect where a hand-edited ``permissions.json`` with
``{"mode": "LIVE_TRADING_AUTHORIZED", "acknowledged": true}`` granted
``LIVE_ORDER``. The mode file remains the autonomy ladder SSOT, but the
``LIVE_ORDER`` capability now additionally requires a grant that only the
holder of a local HMAC key can mint.

Trust model:
  - Signing key: ``<data_dir>/connections/.grant_key`` — generated once with
    ``secrets.token_hex(32)``, stored mode ``0600``, never logged, never
    returned by any API or snapshot. It lives NEXT TO (not inside)
    ``permissions.json``/``grants.json`` so editing the state files cannot
    forge a signature.
  - Grants: ``<data_dir>/connections/grants.json`` — one active grant per
    provider. Each grant is an HMAC-SHA256 signature over canonical claims:
    provider, scope, account, symbol, side, quantity, max_notional,
    issued_at, expires_at (TTL), nonce.
  - Policy: grants are **single-use** — the first successful
    ``authorize_operation`` consumes the nonce; ``allows()``/``live_orders_allowed``
    only report that a valid unconsumed grant exists (they cannot bind an
    intent). TTL-bound: default 1h, hard max 24h.
  - Anti-rollback (V5.3): consumed/retired nonces are ALSO appended to
    ``nonces.log`` — an append-only, hash-chained file OUTSIDE grants.json.
    Rolling grants.json back to a pre-consumption snapshot cannot resurrect
    a single-use grant: the nonce is still in the log. ``grants.json``
    carries a signed ``nonce_registry`` {head,count,sig} binding it to the
    log tip, so partial rollbacks/truncations are detected and fail closed.
    A missing log is rebuilt from ``used_nonces``/``retired_nonces`` plus
    ``grant_consumed``/``grant_revoked`` audit events; a corrupt log fails
    closed for consumption (reads keep working).
  - Kill-switch: ``OWNEX_DISABLE_LIVE_ORDERS`` env var (1/true/yes/on)
    disables live orders globally regardless of grants.

Fail-closed everywhere: corrupt grants file, missing key, bad signature,
expired grant, replayed/retired nonce, tampered claims, inconsistent nonce
registry → deny. Verification never raises to callers.

Residual risk (documented in docs/v5.3/GRANT_HARDENING.md): an attacker
with write access to the whole ``connections/`` dir can still roll back
``grants.json`` + ``nonces.log`` + ``permissions_log.jsonl`` TOGETHER to a
fully consistent pre-consumption snapshot and replay a grant within its
TTL. The key file itself is only protected by filesystem permissions
(same-uid attacker can read it; an OS-keychain copy is kept as recovery
when a backend exists). The crypto boundary protects against *state-file
forgery* and *partial* rollback, which were the P0/P1; full protection
needs an external/HSM-backed signer or WORM storage.
"""

from __future__ import annotations

import contextlib
import hashlib
import hmac
import json
import logging
import os
import secrets
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, TypeGuard

logger = logging.getLogger("ownex.connections.grants")

KEY_FILENAME = ".grant_key"
GRANTS_FILENAME = "grants.json"
NONCE_LOG_FILENAME = "nonces.log"
STORE_VERSION = 1

# OS keychain (keyring) is used as a best-effort SECOND copy / recovery
# source for the grant key — the 0600 file remains canonical. No keyring
# backend is required; every call is wrapped and degrades to file-only.
KEYRING_SERVICE = "ownex.grant_signing_key"

# Global kill-switch — live orders OFF for every provider when set.
DISABLE_ENV_VAR = "OWNEX_DISABLE_LIVE_ORDERS"
_DISABLE_TRUTHY = {"1", "true", "yes", "on"}

# TTL policy: operator grants (issued by set_mode ack) default to 1h;
# issue_grant() may request up to MAX (24h). Short TTL bounds rollback replay.
DEFAULT_GRANT_TTL_SECONDS = 3600
MAX_GRANT_TTL_SECONDS = 24 * 3600

# Nonce registries are bounded; oldest entries are dropped first.
MAX_NONCE_HISTORY = 5000

# Claims that bind a grant to a concrete operation. ``None`` = wildcard
# (only used by operator-scope grants issued via the mode ladder).
INTENT_FIELDS: tuple[str, ...] = ("account", "symbol", "side", "quantity", "max_notional")

# Accepted aliases in caller-supplied intent dicts -> canonical claim field.
_INTENT_ALIASES: dict[str, tuple[str, ...]] = {
    "account": ("account", "account_id", "broker", "broker_id", "accountId"),
    "symbol": ("symbol", "instrument", "pair", "market", "ticker"),
    "side": ("side",),
    "quantity": ("quantity", "qty", "amount", "size"),
    "max_notional": ("max_notional", "notional", "max_notional_usd", "max_amount"),
}


# ── Paths / key management ────────────────────────────────────────────────────


def _base_dir() -> Path:
    """Connections state dir — delegates to permissions so test monkeypatching
    of ``permissions._base_dir`` isolates grants too."""
    from cores.connections import permissions as _permissions

    return _permissions._base_dir()


def _key_path() -> Path:
    return _base_dir() / KEY_FILENAME


def _store_path() -> Path:
    return _base_dir() / GRANTS_FILENAME


def _nonce_log_path() -> Path:
    return _base_dir() / NONCE_LOG_FILENAME


def _audit(provider: str, event: str, payload: dict[str, Any]) -> None:
    """Reuse the permissions audit log — single append-only trail."""
    from cores.connections import permissions as _permissions

    _permissions._audit(provider, event, payload)


def live_orders_disabled() -> bool:
    """Global kill-switch: ``OWNEX_DISABLE_LIVE_ORDERS`` truthy → all live orders off."""
    return os.environ.get(DISABLE_ENV_VAR, "").strip().lower() in _DISABLE_TRUTHY


def _keyring_username() -> str:
    """Per-install keychain account — isolates OWNEX data dirs from each other."""
    digest = hashlib.sha256(str(_base_dir()).encode()).hexdigest()[:16]
    return f"grant-key-{digest}"


def _keyring_backend() -> Any | None:
    """Return the ``keyring`` module only when a real backend exists.

    ``keyring.get_keyring()`` may return the fail backend (no DBus/Secret
    Service, no Windows/macOS vault) — treat that as 'no keychain' so the
    file path stays canonical everywhere it must.
    """
    try:
        import keyring
    except Exception:
        return None
    try:
        backend = keyring.get_keyring()
    except Exception:
        return None
    if backend.__class__.__module__.startswith("keyring.backends.fail"):
        return None
    return keyring


def _keyring_get() -> str | None:
    """Best-effort OS-keychain read of the grant key. Never raises."""
    keyring = _keyring_backend()
    if keyring is None:
        return None
    try:
        value = keyring.get_password(KEYRING_SERVICE, _keyring_username())
    except Exception as exc:
        logger.debug("keyring get_password falló (se usa archivo): %s", exc)
        return None
    return value.strip() if isinstance(value, str) and value.strip() else None


def _keyring_set(key: str) -> bool:
    """Best-effort OS-keychain mirror of the grant key. Never raises."""
    keyring = _keyring_backend()
    if keyring is None:
        return False
    try:
        keyring.set_password(KEYRING_SERVICE, _keyring_username(), key)
        return True
    except Exception as exc:
        logger.debug("keyring set_password falló (queda solo archivo): %s", exc)
        return False


def _write_key_file(key: str) -> bool:
    """Persist the grant key with O_EXCL + 0600. Returns True when written."""
    path = _key_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        # O_EXCL + 0o600: never overwrite an existing key, never world-readable.
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return False
    except OSError as exc:
        logger.warning("no se pudo crear grant key: %s", exc)
        return False
    with os.fdopen(fd, "w") as f:
        f.write(key + "\n")
    with contextlib.suppress(OSError):
        os.chmod(path, 0o600)
    return True


def _load_key(*, create: bool) -> bytes | None:
    """Return the grant signing key bytes, or None when absent (verify path).

    The key is created lazily on first *issuance* with ``secrets.token_hex(32)``
    and mode 0600. It is never logged and never returned to callers.

    V5.3: the 0600 file stays CANONICAL. When a real OS-keychain backend
    exists (``keyring``), the key is mirrored there on creation and can
    recover the file if it is lost — a second protected copy, not a
    replacement. Same-uid attackers can still read both; see
    docs/v5.3/GRANT_HARDENING.md for residual risk.
    """
    path = _key_path()
    if path.exists():
        try:
            raw = path.read_text().strip()
        except OSError as exc:
            logger.warning("grant key ilegible: %s", exc)
            return None
        if not raw:
            return None
        return raw.encode()
    # File absent → OS-keychain recovery before giving up / creating anew.
    recovered = _keyring_get()
    if recovered:
        if _write_key_file(recovered):
            return recovered.encode()
        if path.exists():
            # File appeared concurrently — re-read it (it wins over keychain).
            return _load_key(create=False)
        # Unpersistable but still usable for this process.
        return recovered.encode()
    if not create:
        return None
    key = secrets.token_hex(32)
    if not _write_key_file(key):
        if path.exists():
            # Lost an O_EXCL race — the existing file wins.
            return _load_key(create=False)
        # File backend unavailable → keychain-only fallback keeps grants usable.
        if _keyring_set(key):
            return key.encode()
        return _load_key(create=False)
    _keyring_set(key)  # best-effort mirror; file remains canonical
    return key.encode()


# ── Store ─────────────────────────────────────────────────────────────────────


def _empty_store() -> dict[str, Any]:
    return {
        "version": STORE_VERSION,
        "grants": {},
        "used_nonces": [],
        "retired_nonces": [],
        "nonce_registry": None,
    }


def _load_store() -> tuple[dict[str, Any], bool]:
    """Load grants.json. Returns (store, ok) — corrupt file → ok=False."""
    path = _store_path()
    if not path.exists():
        return _empty_store(), True
    try:
        data = json.loads(path.read_text())
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning("grants.json ilegible (%s) — deny all live grants", exc)
        return _empty_store(), False
    if not isinstance(data, dict) or not isinstance(data.get("grants"), dict):
        logger.warning("grants.json con estructura inválida — deny all live grants")
        return _empty_store(), False
    store = _empty_store()
    store.update({k: v for k, v in data.items() if k in store})
    for list_key in ("used_nonces", "retired_nonces"):
        if isinstance(data.get(list_key), list):
            store[list_key] = [str(n) for n in data[list_key] if isinstance(n, str)]
    return store, True


def _save_store(store: dict[str, Any]) -> None:
    path = _store_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(store, indent=2, sort_keys=True))


def _trim_nonces(store: dict[str, Any]) -> None:
    for key in ("used_nonces", "retired_nonces"):
        store[key] = store[key][-MAX_NONCE_HISTORY:]


# ── Anti-rollback nonce log (V5.3) ────────────────────────────────────────────
#
# ``nonces.log`` is an append-only, hash-chained registry of every nonce that
# has been consumed or retired. It lives NEXT TO grants.json but is never
# rewritten by it: rolling grants.json back cannot erase it. Each line is
# ``<nonce> <chain_digest>`` where chain_digest = sha256(prev_digest|nonce)
# chained from _NONCE_GENESIS — any mid-file edit breaks the chain.
#
# grants.json stores ``nonce_registry = {head, count, sig}`` where sig is an
# HMAC (grant key) over {head,count}: it binds the store to the exact log tip.
# A rolled-back grants.json carries a stale head → mismatch → fail closed;
# a truncated log → head mismatch → fail closed. Only a CONSISTENT rollback
# of every state file (grants.json + nonces.log + audit) can resurrect a
# nonce — documented residual risk.

_NONCE_GENESIS = hashlib.sha256(b"ownex-grant-nonce-log-v1").hexdigest()


def _nonce_digest(prev: str, nonce: str) -> str:
    return hashlib.sha256(f"{prev}|{nonce}".encode()).hexdigest()


def _valid_nonce(nonce: Any) -> TypeGuard[str]:
    return isinstance(nonce, str) and bool(nonce) and not any(c.isspace() for c in nonce)


def _empty_nonce_log(status: str = "missing") -> dict[str, Any]:
    return {"status": status, "nonces": set(), "head": None, "count": 0}


def _load_nonce_log() -> dict[str, Any]:
    """Load + verify the hash chain. Status: ok | missing | corrupt | error.

    Only ``ok`` results are trusted for consumption; reads may still use the
    store-side nonce lists when the log is absent/corrupt.
    """
    path = _nonce_log_path()
    if not path.exists():
        return _empty_nonce_log("missing")
    try:
        text = path.read_text()
    except OSError as exc:
        logger.warning("nonces.log ilegible: %s", exc)
        return _empty_nonce_log("error")
    nonces: set[str] = set()
    prev = _NONCE_GENESIS
    count = 0
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        parts = line.rsplit(" ", 1)
        if len(parts) != 2 or not parts[0] or not parts[1]:
            logger.warning("nonces.log línea malformada — registry no confiable")
            return _empty_nonce_log("corrupt")
        nonce, digest = parts
        if _nonce_digest(prev, nonce) != digest:
            logger.warning("nonces.log cadena de hash rota — registry no confiable")
            return _empty_nonce_log("corrupt")
        nonces.add(nonce)
        prev = digest
        count += 1
    return {"status": "ok", "nonces": nonces, "head": prev, "count": count}


def _store_blocked_nonces(store: dict[str, Any]) -> set[str]:
    return {n for n in (*store.get("used_nonces", []), *store.get("retired_nonces", [])) if _valid_nonce(n)}


def _audit_blocked_nonces() -> list[str]:
    """Third source for log rebuild: grant_consumed/grant_revoked audit events."""
    try:
        from cores.connections import permissions as _permissions

        path = _permissions._audit_path()
        if not path.exists():
            return []
        out: list[str] = []
        for line in path.read_text().splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if entry.get("event") in ("grant_consumed", "grant_revoked"):
                nonce = entry.get("nonce")
                if _valid_nonce(nonce):
                    out.append(nonce)
        return out
    except Exception as exc:
        logger.debug("no se pudo leer audit para rebuild de nonces.log: %s", exc)
        return []


def _write_nonce_log_lines(nonces: list[str]) -> None:
    """Atomically (tmp + os.replace) rewrite the whole log from ``nonces``."""
    path = _nonce_log_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    prev = _NONCE_GENESIS
    lines: list[str] = []
    for nonce in nonces:
        digest = _nonce_digest(prev, nonce)
        lines.append(f"{nonce} {digest}\n")
        prev = digest
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w") as f:
        f.writelines(lines)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def _rebuild_nonce_log(store: dict[str, Any]) -> dict[str, Any]:
    """Rebuild nonces.log when missing: store nonce lists + audit events.

    Migration path for pre-V5.3 installs: used/retired nonces recorded in
    grants.json (and the append-only audit trail) are re-chained into the
    log so single-use guarantees survive the upgrade.
    """
    ordered: list[str] = []
    seen: set[str] = set()
    for nonce in (
        *store.get("used_nonces", []),
        *store.get("retired_nonces", []),
        *_audit_blocked_nonces(),
    ):
        if _valid_nonce(nonce) and nonce not in seen:
            seen.add(nonce)
            ordered.append(nonce)
    try:
        _write_nonce_log_lines(ordered)
    except OSError as exc:
        logger.warning("no se pudo reconstruir nonces.log: %s", exc)
        return _empty_nonce_log("error")
    return _load_nonce_log()


def _append_nonce(nonce: str, log: dict[str, Any]) -> dict[str, Any] | None:
    """Durably append ``nonce`` to nonces.log (fsync). Returns new log state."""
    if not _valid_nonce(nonce):
        return None
    if nonce in log["nonces"]:
        return log
    digest = _nonce_digest(log["head"], nonce)
    path = _nonce_log_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a") as f:
            f.write(f"{nonce} {digest}\n")
            f.flush()
            os.fsync(f.fileno())
    except OSError as exc:
        logger.warning("no se pudo anexar nonce a nonces.log: %s", exc)
        return None
    nonces = set(log["nonces"])
    nonces.add(nonce)
    return {"status": "ok", "nonces": nonces, "head": digest, "count": log["count"] + 1}


def _registry_make(log: dict[str, Any], key: bytes | None) -> dict[str, Any] | None:
    """Signed {head,count} binding grants.json to the exact nonce-log tip."""
    if key is None or log.get("head") is None:
        return None
    body = {"head": log["head"], "count": log["count"], "v": STORE_VERSION}
    return {"head": log["head"], "count": log["count"], "sig": _sign(body, key)}


def _registry_verify(registry: Any, key: bytes | None) -> bool:
    if not isinstance(registry, dict) or key is None:
        return False
    head = registry.get("head")
    count = registry.get("count")
    sig = registry.get("sig")
    if not isinstance(head, str) or not isinstance(count, int) or not isinstance(sig, str):
        return False
    expected = _sign({"head": head, "count": count, "v": STORE_VERSION}, key)
    return hmac.compare_digest(expected, sig)


def _nonce_append_gate(store: dict[str, Any], nonce: str, key: bytes | None) -> tuple[dict[str, Any] | None, str]:
    """Anti-rollback gate for consumption. Returns (new_log, "") or (None, reason).

    Fail-closed rules:
      - log missing  → rebuild from store+audit, then proceed;
      - log corrupt/error → deny (consumption only; reads unaffected);
      - nonce already in log → replayed;
      - store registry present → signature must verify AND head/count must
        equal the log tip (detects grants.json rollback / log truncation);
      - store registry absent (legacy) → every store-claimed nonce must be
        covered by the log, else the log is stale → deny.
    """
    log = _load_nonce_log()
    if log["status"] == "missing":
        log = _rebuild_nonce_log(store)
    if log["status"] != "ok":
        return None, "nonce_log_unavailable"
    if nonce in log["nonces"]:
        return None, "grant_nonce_replayed"
    registry = store.get("nonce_registry")
    if isinstance(registry, dict):
        if not _registry_verify(registry, key):
            return None, "nonce_registry_tampered"
        if registry.get("head") != log["head"] or registry.get("count") != log["count"]:
            return None, "nonce_registry_mismatch"
    elif _store_blocked_nonces(store) - log["nonces"]:
        return None, "nonce_registry_inconsistent"
    new_log = _append_nonce(nonce, log)
    if new_log is None or new_log["status"] != "ok":
        return None, "nonce_log_unavailable"
    return new_log, ""


def _record_blocked_nonce(store: dict[str, Any], nonce: Any) -> None:
    """Best-effort durable record of a retired nonce in nonces.log.

    Used by ``retire_grant``: keeps the anti-rollback guarantee for revoked
    grants without ever blocking a downgrade. Only mutates
    ``store['nonce_registry']`` when log + signature stay consistent.
    """
    try:
        if not _valid_nonce(nonce):
            return
        key = _load_key(create=False)
        log = _load_nonce_log()
        if log["status"] == "missing":
            log = _rebuild_nonce_log(store)
        if log["status"] != "ok":
            return
        registry = store.get("nonce_registry")
        if isinstance(registry, dict) and not _registry_verify(registry, key):
            return  # registry already inconsistent — don't paper over it
        if nonce not in log["nonces"]:
            new_log = _append_nonce(nonce, log)
            if new_log is None:
                return
            log = new_log
        if key is not None:
            store["nonce_registry"] = _registry_make(log, key)
    except Exception as exc:
        logger.warning("no se pudo registrar nonce en nonces.log: %s", exc)


# ── Claims / signature ────────────────────────────────────────────────────────


def _canonical(claims: dict[str, Any]) -> bytes:
    return json.dumps(claims, sort_keys=True, separators=(",", ":"), default=str).encode()


def _sign(claims: dict[str, Any], key: bytes) -> str:
    return hmac.new(key, _canonical(claims), hashlib.sha256).hexdigest()


def _now() -> datetime:
    return datetime.now(UTC)


def _parse_ts(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _to_decimal(value: Any) -> Decimal | None:
    if value is None:
        return None
    try:
        d = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return d if d.is_finite() else None


def _normalize_intent(intent: dict[str, Any] | None) -> dict[str, Any]:
    """Map caller intent aliases to canonical claim fields."""
    out: dict[str, Any] = {}
    if not isinstance(intent, dict):
        return out
    for canonical, aliases in _INTENT_ALIASES.items():
        for alias in aliases:
            if alias in intent and intent[alias] is not None:
                out[canonical] = intent[alias]
                break
    return out


# ── Issuance ──────────────────────────────────────────────────────────────────


def _build_claims(
    provider: str,
    *,
    scope: str,
    reason: str,
    ttl_seconds: int,
    account: Any = None,
    symbol: Any = None,
    side: Any = None,
    quantity: Any = None,
    max_notional: Any = None,
) -> dict[str, Any]:
    issued = _now()
    expires = issued + timedelta(seconds=ttl_seconds)
    qty = _to_decimal(quantity)
    notional = _to_decimal(max_notional)
    claims: dict[str, Any] = {
        "version": STORE_VERSION,
        "provider": provider,
        "scope": scope,
        "account": str(account) if account is not None else None,
        "symbol": str(symbol) if symbol is not None else None,
        "side": str(side).strip().lower() if side is not None else None,
        "quantity": str(qty) if qty is not None else None,
        "max_notional": str(notional) if notional is not None else None,
        "reason": str(reason)[:200],
        "nonce": secrets.token_hex(16),
        "issued_at": issued.isoformat(),
        "expires_at": expires.isoformat(),
    }
    return claims


def _issue(
    provider: str,
    *,
    scope: str,
    reason: str,
    ttl_seconds: int,
    actor: str,
    account: Any = None,
    symbol: Any = None,
    side: Any = None,
    quantity: Any = None,
    max_notional: Any = None,
) -> dict[str, Any]:
    """Sign and store a grant. Returns the public record (no key material)."""
    key = _load_key(create=True)
    if key is None:
        _audit(provider, "grant_denied", {"reason": "key_unavailable", "actor": actor})
        raise PermissionError("No se pudo inicializar la clave de grants LIVE_ORDER")

    claims = _build_claims(
        provider,
        scope=scope,
        reason=reason,
        ttl_seconds=ttl_seconds,
        account=account,
        symbol=symbol,
        side=side,
        quantity=quantity,
        max_notional=max_notional,
    )
    signature = _sign(claims, key)

    store, _ok = _load_store()
    store["grants"][provider] = {
        "claims": claims,
        "signature": signature,
        "consumed_at": None,
    }
    _trim_nonces(store)
    _save_store(store)
    _audit(
        provider,
        "grant_issued",
        {
            "scope": scope,
            "actor": actor,
            "expires_at": claims["expires_at"],
            "nonce": claims["nonce"],
            "reason": reason[:200],
        },
    )
    logger.info("Grant LIVE_ORDER emitido para %s (scope=%s, expira %s)", provider, scope, claims["expires_at"])
    return {"claims": claims, "signature": signature}


def issue_grant(
    provider: str,
    *,
    confirm: bool = False,
    reason: str = "",
    account: str | None = None,
    symbol: str | None = None,
    side: str | None = None,
    quantity: Any = None,
    max_notional: Any = None,
    ttl_seconds: int | None = None,
) -> dict[str, Any]:
    """Human issuance of an operation-scoped LIVE_ORDER grant.

    Requires ``confirm=True`` AND a non-empty ``reason`` — this is the
    deliberate human act that arms real-order capability for one concrete
    operation intent. ``ttl_seconds`` defaults to 1h, capped at 24h.
    Returns the public grant record (claims + expiry; never key material).
    """
    if confirm is not True:
        from cores.connections.permissions import PermissionDeniedError

        raise PermissionDeniedError("issue_grant requiere confirm=True (acción humana explícita)")
    if not str(reason).strip():
        raise ValueError("issue_grant requiere un reason no vacío")
    ttl = DEFAULT_GRANT_TTL_SECONDS if ttl_seconds is None else int(ttl_seconds)
    if ttl <= 0 or ttl > MAX_GRANT_TTL_SECONDS:
        raise ValueError(f"ttl_seconds fuera de rango (1..{MAX_GRANT_TTL_SECONDS})")
    issued = _issue(
        str(provider).strip().lower(),
        scope="operation",
        reason=reason,
        ttl_seconds=ttl,
        actor="issue_grant",
        account=account,
        symbol=symbol,
        side=side,
        quantity=quantity,
        max_notional=max_notional,
    )
    claims = issued["claims"]
    return {
        "provider": claims["provider"],
        "scope": claims["scope"],
        "account": claims["account"],
        "symbol": claims["symbol"],
        "side": claims["side"],
        "quantity": claims["quantity"],
        "max_notional": claims["max_notional"],
        "nonce": claims["nonce"],
        "issued_at": claims["issued_at"],
        "expires_at": claims["expires_at"],
        "reason": claims["reason"],
    }


def issue_operator_grant(provider: str, *, reason: str, actor: str = "set_mode") -> dict[str, Any]:
    """Internal: provider-scoped (wildcard intent) grant minted by the mode
    ladder when a human acknowledges LIVE_TRADING_AUTHORIZED. Single-use,
    default TTL. Called by ``permissions.set_mode`` — not part of the public
    issuance API."""
    return _issue(
        str(provider).strip().lower(),
        scope="operator",
        reason=reason,
        ttl_seconds=DEFAULT_GRANT_TTL_SECONDS,
        actor=actor,
    )


# ── Verification ──────────────────────────────────────────────────────────────


def _verify_record(provider: str, record: Any, key: bytes | None) -> tuple[dict[str, Any] | None, str]:
    """Static checks on a stored grant record. Returns (claims, "") or (None, reason)."""
    if not isinstance(record, dict):
        return None, "grant_missing"
    claims = record.get("claims")
    signature = record.get("signature")
    if not isinstance(claims, dict) or not isinstance(signature, str):
        return None, "grant_malformed"
    if str(claims.get("provider", "")).strip().lower() != provider:
        return None, "grant_provider_mismatch"
    if key is None:
        return None, "grant_key_missing"
    expected = _sign(claims, key)
    if not hmac.compare_digest(expected, signature):
        return None, "grant_bad_signature"
    expires = _parse_ts(claims.get("expires_at"))
    if expires is None:
        return None, "grant_bad_expiry"
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=UTC)
    if _now() >= expires:
        return None, "grant_expired"
    if record.get("consumed_at") is not None:
        return None, "grant_consumed"
    return claims, ""


def _nonce_blocked(store: dict[str, Any], nonce: Any) -> bool:
    return isinstance(nonce, str) and (
        nonce in store.get("used_nonces", []) or nonce in store.get("retired_nonces", [])
    )


def _intent_matches(claims: dict[str, Any], intent: dict[str, Any]) -> tuple[bool, str]:
    """Every non-None claim field must be satisfied by the request intent.

    Strings compare case-insensitively; quantity/max_notional are upper
    bounds (request value must be present and <= the granted limit).
    """
    norm = _normalize_intent(intent)
    for field in INTENT_FIELDS:
        limit = claims.get(field)
        if limit is None:
            continue  # wildcard — operator-scope grants match any operation
        requested = norm.get(field)
        if requested is None:
            return False, f"intent_missing_{field}"
        if field in ("quantity", "max_notional"):
            req_d = _to_decimal(requested)
            lim_d = _to_decimal(limit)
            if req_d is None or lim_d is None:
                return False, f"intent_bad_{field}"
            if req_d > lim_d:
                return False, f"intent_exceeds_{field}"
        else:
            if str(requested).strip().casefold() != str(limit).strip().casefold():
                return False, f"intent_mismatch_{field}"
    return True, ""


def check_grant(provider: str, intent: dict[str, Any] | None = None) -> tuple[bool, str]:
    """Non-consuming verification: signature, expiry, consumption state,
    nonce registry and (when ``intent`` given) operation binding.
    Returns (ok, reason). Never raises."""
    provider = str(provider).strip().lower()
    try:
        store, store_ok = _load_store()
        if not store_ok:
            return False, "grants_store_corrupt"
        record = store["grants"].get(provider)
        key = _load_key(create=False)
        claims, reason = _verify_record(provider, record, key)
        if claims is None:
            return False, reason
        nonce = claims.get("nonce")
        if _nonce_blocked(store, nonce):
            return False, "grant_nonce_replayed"
        # Anti-rollback: the durable log also blocks nonces whose in-store
        # record was rolled back. Read path stays lenient — a missing/corrupt
        # log never breaks capability reporting; consumption fails closed.
        log = _load_nonce_log()
        if log["status"] == "ok" and _valid_nonce(nonce) and nonce in log["nonces"]:
            return False, "grant_nonce_replayed"
        if intent is not None:
            ok, ireason = _intent_matches(claims, intent)
            if not ok:
                return False, ireason
        return True, ""
    except Exception as exc:  # fail-closed: never propagate to allows()/require()
        logger.warning("check_grant(%s) falló cerrado: %s", provider, exc)
        return False, "grant_check_error"


def grant_active(provider: str) -> bool:
    """True when an unconsumed, unexpired, correctly-signed grant exists.
    Used by ``allows()``/``capabilities()`` — no intent, no consumption."""
    ok, _reason = check_grant(provider)
    return ok


def grant_summary(provider: str) -> dict[str, Any] | None:
    """Public, secret-free view of the provider's grant (for get_record/UI)."""
    provider = str(provider).strip().lower()
    store, store_ok = _load_store()
    if not store_ok:
        return None
    record = store["grants"].get(provider)
    if not isinstance(record, dict):
        return None
    claims = record.get("claims")
    if not isinstance(claims, dict):
        return None
    return {
        "scope": claims.get("scope"),
        "expires_at": claims.get("expires_at"),
        "consumed": record.get("consumed_at") is not None,
        "active": grant_active(provider),
    }


def authorize_operation(provider: str, intent: dict[str, Any]) -> tuple[bool, str]:
    """Verify AND consume: the grant's nonce is marked used on success,
    making the grant single-use. Returns (ok, reason). Never raises."""
    provider = str(provider).strip().lower()
    try:
        store, store_ok = _load_store()
        if not store_ok:
            return False, "grants_store_corrupt"
        record = store["grants"].get(provider)
        key = _load_key(create=False)
        claims, reason = _verify_record(provider, record, key)
        if claims is None:
            return False, reason
        nonce = claims.get("nonce")
        if not _valid_nonce(nonce):
            return False, "grant_nonce_invalid"
        if _nonce_blocked(store, nonce):
            return False, "grant_nonce_replayed"
        log = _load_nonce_log()
        if log["status"] == "ok" and nonce in log["nonces"]:
            return False, "grant_nonce_replayed"
        ok, ireason = _intent_matches(claims, intent)
        if not ok:
            return False, ireason
        # Anti-rollback gate: verify log integrity + store↔log registry
        # consistency, then durably append the nonce BEFORE marking the
        # store consumed. Any inconsistency → deny, nothing persisted.
        new_log, gate_reason = _nonce_append_gate(store, nonce, key)
        if new_log is None:
            return False, gate_reason
        # Consume: mark record + register nonce as used (single-use).
        record["consumed_at"] = _now().isoformat()
        if nonce not in store["used_nonces"]:
            store["used_nonces"].append(nonce)
        store["nonce_registry"] = _registry_make(new_log, key)
        _trim_nonces(store)
        _save_store(store)
        _audit(
            provider,
            "grant_consumed",
            {"nonce": nonce, "scope": claims.get("scope"), "expires_at": claims.get("expires_at")},
        )
        return True, ""
    except Exception as exc:  # fail-closed
        logger.warning("authorize_operation(%s) falló cerrado: %s", provider, exc)
        return False, "grant_check_error"


def retire_grant(provider: str, *, reason: str = "") -> None:
    """Invalidate a provider's grant on downgrade/revoke. The nonce moves to
    ``retired_nonces`` so a rolled-back grants.json cannot resurrect it."""
    provider = str(provider).strip().lower()
    try:
        store, store_ok = _load_store()
        if not store_ok:
            return
        record = store["grants"].pop(provider, None)
        if record is None:
            return
        claims = record.get("claims") if isinstance(record, dict) else None
        nonce = claims.get("nonce") if isinstance(claims, dict) else None
        if isinstance(nonce, str) and nonce not in store["retired_nonces"]:
            store["retired_nonces"].append(nonce)
            store["used_nonces"] = [n for n in store["used_nonces"] if n != nonce]
        _record_blocked_nonce(store, nonce)
        _trim_nonces(store)
        _save_store(store)
        _audit(provider, "grant_revoked", {"reason": reason[:200], "nonce": nonce})
    except Exception as exc:
        logger.warning("retire_grant(%s) falló: %s", provider, exc)


def reset_for_tests() -> None:
    """Remove grant key + store + nonce log (test helper, mirrors permissions.reset_state_for_tests)."""
    for path in (_store_path(), _key_path(), _nonce_log_path()):
        try:
            if path.exists():
                path.unlink()
        except OSError:
            pass
