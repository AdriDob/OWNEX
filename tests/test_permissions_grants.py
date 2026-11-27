"""V5.2 — signed LIVE_ORDER grants (cores.connections.grants).

Proves the P0 fix: ``permissions.json`` is forgeable, so ``LIVE_ORDER`` now
requires an HMAC-SHA256-signed, TTL-bound, single-use grant whose key lives in
``<data_dir>/connections/.grant_key`` — outside the state files.

Every test runs against a tmp ``_base_dir``; the grant key is test-only.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from pathlib import Path

import pytest

from cores.connections import grants, permissions


@pytest.fixture(autouse=True)
def _isolated_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(permissions, "_base_dir", lambda: tmp_path / "connections")
    monkeypatch.delenv(grants.DISABLE_ENV_VAR, raising=False)


def _walk_to_live(provider: str) -> None:
    for mode in permissions.MODE_LADDER[1:]:
        permissions.set_mode(
            provider,
            mode,
            acknowledge_risk=mode is permissions.PermissionMode.LIVE_TRADING_AUTHORIZED,
        )


def _grant_file() -> Path:
    return permissions._base_dir() / grants.GRANTS_FILENAME


def _key_file() -> Path:
    return permissions._base_dir() / grants.KEY_FILENAME


def _read_key() -> bytes:
    return _key_file().read_text().strip().encode()


def _resign(claims: dict, key: bytes) -> str:
    canonical = json.dumps(claims, sort_keys=True, separators=(",", ":"), default=str).encode()
    return hmac.new(key, canonical, hashlib.sha256).hexdigest()


def _live_with_operation_grant(provider: str = "jupiter", **intent) -> dict:
    """Walk the ladder (mints operator grant), then replace it with an
    operation-scoped grant via issue_grant. Returns the public grant record."""
    _walk_to_live(provider)
    return grants.issue_grant(
        provider,
        confirm=True,
        reason="test operation grant",
        ttl_seconds=600,
        **intent,
    )


# ── 1. Forged permissions.json ────────────────────────────────────────────────


def test_forged_permissions_json_acknowledged_does_not_grant_live_order(tmp_path: Path) -> None:
    """P0 regression: hand-edited LIVE_TRADING_AUTHORIZED + acknowledged:true
    with NO signed grant must deny LIVE_ORDER."""
    state = tmp_path / "connections" / "permissions.json"
    state.parent.mkdir(parents=True)
    state.write_text(json.dumps({"sneaky": {"mode": "LIVE_TRADING_AUTHORIZED", "acknowledged": True}}))
    assert permissions.get_mode("sneaky") is permissions.PermissionMode.LIVE_TRADING_AUTHORIZED
    assert permissions.allows("sneaky", permissions.Capability.LIVE_ORDER) is False
    assert permissions.live_orders_allowed("sneaky") is False
    assert "LIVE_ORDER" not in permissions.capabilities("sneaky")
    with pytest.raises(permissions.PermissionDeniedError):
        permissions.require("sneaky", permissions.Capability.LIVE_ORDER)


def test_forged_mode_record_shows_no_live_order_capability(tmp_path: Path) -> None:
    state = tmp_path / "connections" / "permissions.json"
    state.parent.mkdir(parents=True)
    state.write_text(json.dumps({"sneaky": {"mode": "LIVE_TRADING_AUTHORIZED", "acknowledged": True}}))
    record = permissions.get_record("sneaky")
    assert "LIVE_ORDER" not in record["capabilities"]
    assert record["live_order_enabled"] is False


# ── 2. Signature / tamper resistance ──────────────────────────────────────────


def test_tampered_grant_claims_rejected() -> None:
    """Editing claims inside grants.json invalidates the HMAC → deny."""
    _live_with_operation_grant("jupiter", symbol="SOL/USDC", side="buy")
    store = json.loads(_grant_file().read_text())
    record = store["grants"]["jupiter"]
    record["claims"]["symbol"] = "BTC/USDT"  # tamper — signature no longer matches
    _grant_file().write_text(json.dumps(store))
    assert grants.grant_active("jupiter") is False
    ok, reason = grants.check_grant("jupiter")
    assert ok is False and reason == "grant_bad_signature"


def test_forged_signature_rejected() -> None:
    _live_with_operation_grant("jupiter", symbol="SOL/USDC")
    store = json.loads(_grant_file().read_text())
    store["grants"]["jupiter"]["signature"] = "0" * 64
    _grant_file().write_text(json.dumps(store))
    assert grants.grant_active("jupiter") is False


def test_missing_key_denies_all_grants() -> None:
    _live_with_operation_grant("jupiter", symbol="SOL/USDC")
    assert permissions.live_orders_allowed("jupiter") is True
    _key_file().unlink()
    assert permissions.live_orders_allowed("jupiter") is False
    ok, reason = grants.check_grant("jupiter")
    assert ok is False and reason == "grant_key_missing"


def test_corrupt_grants_file_denies() -> None:
    _live_with_operation_grant("jupiter", symbol="SOL/USDC")
    _grant_file().write_text("{not json!!!")
    assert permissions.live_orders_allowed("jupiter") is False
    ok, reason = grants.check_grant("jupiter")
    assert ok is False and reason == "grants_store_corrupt"


def test_grant_for_other_provider_does_not_leak() -> None:
    _live_with_operation_grant("jupiter", symbol="SOL/USDC")
    assert grants.grant_active("binance") is False
    assert permissions.live_orders_allowed("binance") is False


# ── 3. Expiry ─────────────────────────────────────────────────────────────────


def test_expired_grant_rejected() -> None:
    """Re-sign claims with a past expiry (test holds the tmp key) → the
    expiry check — not the signature — must be what denies."""
    _live_with_operation_grant("jupiter", symbol="SOL/USDC")
    store = json.loads(_grant_file().read_text())
    record = store["grants"]["jupiter"]
    record["claims"]["expires_at"] = "2000-01-01T00:00:00+00:00"
    record["signature"] = _resign(record["claims"], _read_key())
    _grant_file().write_text(json.dumps(store))
    assert grants.grant_active("jupiter") is False
    ok, reason = grants.check_grant("jupiter")
    assert ok is False and reason == "grant_expired"
    assert permissions.live_orders_allowed("jupiter") is False


# ── 4. Single-use / nonce replay ──────────────────────────────────────────────


def test_require_live_order_consumes_grant_single_use() -> None:
    _live_with_operation_grant("jupiter", symbol="SOL/USDC", side="buy", quantity=1)
    intent = {"symbol": "SOL/USDC", "side": "buy", "quantity": 1}
    permissions.require_live_order("jupiter", intent)  # first use OK
    # Grant consumed → capability drops immediately.
    assert permissions.live_orders_allowed("jupiter") is False
    with pytest.raises(permissions.PermissionDeniedError):
        permissions.require_live_order("jupiter", intent)  # replay denied


def _nonce_log() -> Path:
    return permissions._base_dir() / grants.NONCE_LOG_FILENAME


def test_rolled_back_consumed_grant_nonce_still_rejected() -> None:
    """V5.3 FIXED: grants.json rolled back to the PRE-consumption snapshot no
    longer resurrects a single-use grant — the consumed nonce survives in the
    append-only ``nonces.log`` (and in the signed ``nonce_registry`` head)."""
    _live_with_operation_grant("jupiter", symbol="SOL/USDC")
    intent = {"symbol": "SOL/USDC"}
    pre_consumption = _grant_file().read_bytes()
    permissions.require_live_order("jupiter", intent)
    store = json.loads(_grant_file().read_text())
    assert store["grants"]["jupiter"]["consumed_at"] is not None
    assert store["used_nonces"]
    # Attacker restores the old grants.json — nonce log untouched.
    _grant_file().write_bytes(pre_consumption)
    assert grants.grant_active("jupiter") is False
    ok, reason = grants.check_grant("jupiter")
    assert ok is False and reason == "grant_nonce_replayed"
    assert permissions.live_orders_allowed("jupiter") is False
    with pytest.raises(permissions.PermissionDeniedError):
        permissions.require_live_order("jupiter", intent)


def test_rolled_back_registry_head_detected_fail_closed() -> None:
    """A grants.json whose ``nonce_registry`` was rolled back / forged to a
    stale-but-validly-signed head fails closed: signature verifies but
    head/count no longer match the advanced nonces.log tip."""
    _live_with_operation_grant("jupiter", symbol="SOL/USDC")
    permissions.require_live_order("jupiter", {"symbol": "SOL/USDC"})
    store = json.loads(_grant_file().read_text())
    # Forge a registry that IS correctly signed (test holds the tmp key) but
    # points at a stale head — simulates a consistent-looking rollback.
    forged_body = {"head": "0" * 64, "count": 999, "v": grants.STORE_VERSION}
    store["nonce_registry"] = {
        "head": forged_body["head"],
        "count": forged_body["count"],
        "sig": _resign(forged_body, _read_key()),
    }
    _grant_file().write_text(json.dumps(store))
    # Fresh grant via issue_grant directly (no ladder walk → no retire that
    # would heal the registry). authorize_operation must hit the gate.
    grants.issue_grant("jupiter", confirm=True, reason="post-rollback grant", symbol="ETH/USDC")
    ok, reason = grants.authorize_operation("jupiter", {"symbol": "ETH/USDC"})
    assert ok is False and reason == "nonce_registry_mismatch"


def test_tampered_nonce_log_fails_closed_for_consumption() -> None:
    """A corrupted nonces.log (broken hash chain) must deny consumption while
    reads (grant_active/capabilities) keep working — fail-closed where it
    matters, no availability loss for reporting."""
    _live_with_operation_grant("jupiter", symbol="SOL/USDC")
    permissions.require_live_order("jupiter", {"symbol": "SOL/USDC"})
    assert _nonce_log().exists()
    # Corrupt the chain: flip one hex char inside a stored digest.
    text = _nonce_log().read_text()
    lines = text.splitlines()
    nonce, digest = lines[0].rsplit(" ", 1)
    bad = ("0" if digest[0] != "0" else "1") + digest[1:]
    lines[0] = f"{nonce} {bad}"
    _nonce_log().write_text("\n".join(lines) + "\n")
    # Issue a fresh grant — reads still work (store-side state is intact)…
    _live_with_operation_grant("jupiter", symbol="ETH/USDC")
    assert grants.grant_active("jupiter") is True
    # …but consumption fails closed.
    ok, reason = grants.authorize_operation("jupiter", {"symbol": "ETH/USDC"})
    assert ok is False and reason == "nonce_log_unavailable"
    with pytest.raises(permissions.PermissionDeniedError):
        permissions.require_live_order("jupiter", {"symbol": "ETH/USDC"})


def test_missing_nonce_log_rebuilds_and_preserves_blocks() -> None:
    """Deleting nonces.log triggers a rebuild from used_nonces/retired_nonces
    + audit events — previously consumed nonces stay blocked and new
    consumption still works (migration path)."""
    _live_with_operation_grant("jupiter", symbol="SOL/USDC")
    permissions.require_live_order("jupiter", {"symbol": "SOL/USDC"})
    consumed_nonce = json.loads(_grant_file().read_text())["used_nonces"]
    assert consumed_nonce
    assert _nonce_log().exists()
    _nonce_log().unlink()
    # Fresh grant on another provider consumes → triggers rebuild.
    _live_with_operation_grant("ccxt", symbol="BTC/USDT")
    permissions.require_live_order("ccxt", {"symbol": "BTC/USDT"})
    rebuilt = _nonce_log().read_text()
    for nonce in consumed_nonce:
        assert nonce in rebuilt  # migrated nonces survived the rebuild
    assert grants._load_nonce_log()["status"] == "ok"


def test_rebuild_uses_audit_when_store_rolled_back() -> None:
    """Harder attack: grants.json AND nonces.log both rolled back/deleted.
    The append-only audit log still records grant_consumed nonces, so the
    rebuild re-blocks them — three-file consistent rollback needed to win."""
    _live_with_operation_grant("jupiter", symbol="SOL/USDC")
    pre = _grant_file().read_bytes()
    permissions.require_live_order("jupiter", {"symbol": "SOL/USDC"})
    nonce = json.loads(_grant_file().read_text())["used_nonces"][-1]
    # Attacker restores grants.json AND deletes nonces.log.
    _grant_file().write_bytes(pre)
    _nonce_log().unlink()
    # Re-issue so authorize reaches the gate with a DIFFERENT nonce; the
    # rebuilt log must contain the old consumed nonce from the audit trail.
    _live_with_operation_grant("jupiter", symbol="ETH/USDC")
    ok, reason = grants.authorize_operation("jupiter", {"symbol": "ETH/USDC"})
    assert ok is True  # new grant consumable — migration didn't break it
    assert nonce in _nonce_log().read_text()


def test_verify_grant_does_not_consume() -> None:
    _live_with_operation_grant("jupiter", symbol="SOL/USDC", side="buy")
    intent = {"symbol": "SOL/USDC", "side": "buy"}
    assert permissions.verify_grant("jupiter", intent) is True
    assert permissions.verify_grant("jupiter", intent) is True  # still active
    assert permissions.live_orders_allowed("jupiter") is True


# ── 5. Intent binding ─────────────────────────────────────────────────────────


def test_tampered_intent_rejected() -> None:
    _live_with_operation_grant("jupiter", symbol="SOL/USDC", side="buy", account="acc-1")
    # Wrong symbol
    assert permissions.verify_grant("jupiter", {"symbol": "BTC/USDT", "side": "buy", "account": "acc-1"}) is False
    # Wrong side
    assert permissions.verify_grant("jupiter", {"symbol": "SOL/USDC", "side": "sell", "account": "acc-1"}) is False
    # Wrong account
    assert permissions.verify_grant("jupiter", {"symbol": "SOL/USDC", "side": "buy", "account": "acc-2"}) is False
    # Missing bound field → fail closed
    assert permissions.verify_grant("jupiter", {"symbol": "SOL/USDC", "side": "buy"}) is False
    # Exact intent passes
    assert permissions.verify_grant("jupiter", {"symbol": "sol/usdc", "side": "BUY", "account": "ACC-1"}) is True


def test_quantity_and_notional_are_upper_bounds() -> None:
    _live_with_operation_grant("jupiter", symbol="SOL/USDC", quantity=1, max_notional=100)
    assert permissions.verify_grant("jupiter", {"symbol": "SOL/USDC", "quantity": 0.5, "max_notional": 50}) is True
    assert permissions.verify_grant("jupiter", {"symbol": "SOL/USDC", "quantity": 2}) is False
    assert permissions.verify_grant("jupiter", {"symbol": "SOL/USDC", "max_notional": 500}) is False


def test_intent_aliases_accepted() -> None:
    _live_with_operation_grant("jupiter", symbol="SOL/USDC", side="buy")
    assert permissions.verify_grant("jupiter", {"pair": "SOL/USDC", "side": "buy"}) is True
    assert permissions.verify_grant("jupiter", {"instrument": "ETH/USDC", "side": "buy"}) is False


# ── 6. Kill-switch ────────────────────────────────────────────────────────────


def test_kill_switch_blocks_everything(monkeypatch: pytest.MonkeyPatch) -> None:
    _live_with_operation_grant("jupiter", symbol="SOL/USDC")
    assert permissions.live_orders_allowed("jupiter") is True
    monkeypatch.setenv(grants.DISABLE_ENV_VAR, "1")
    assert permissions.live_orders_disabled() is True
    assert permissions.live_orders_allowed("jupiter") is False
    assert "LIVE_ORDER" not in permissions.capabilities("jupiter")
    assert permissions.verify_grant("jupiter", {"symbol": "SOL/USDC"}) is False
    with pytest.raises(permissions.PermissionDeniedError):
        permissions.require_live_order("jupiter", {"symbol": "SOL/USDC"})


# ── 7. Valid grant end-to-end ─────────────────────────────────────────────────


def test_valid_signed_grant_passes_require_live_order() -> None:
    _live_with_operation_grant("jupiter", symbol="SOL/USDC", side="buy", quantity=1)
    permissions.require_live_order("jupiter", {"symbol": "SOL/USDC", "side": "buy", "quantity": 1})


def test_operator_grant_from_set_mode_is_single_use() -> None:
    """set_mode(LIVE, ack) mints an operator grant (wildcard intent): it
    authorizes exactly ONE require_live_order call, then dies."""
    _walk_to_live("ccxt")
    assert permissions.live_orders_allowed("ccxt") is True
    permissions.require_live_order("ccxt", {"symbol": "BTC/USDT", "side": "buy", "quantity": 0.1})
    assert permissions.live_orders_allowed("ccxt") is False
    with pytest.raises(permissions.PermissionDeniedError):
        permissions.require_live_order("ccxt", {"symbol": "BTC/USDT"})


# ── 8. Downgrade / revoke / re-issue ──────────────────────────────────────────


def test_downgrade_retires_grant() -> None:
    _live_with_operation_grant("jupiter", symbol="SOL/USDC")
    assert grants.grant_active("jupiter") is True
    permissions.set_mode("jupiter", "READ_ONLY")
    assert grants.grant_active("jupiter") is False
    assert grants.grant_summary("jupiter") is None
    assert permissions.live_orders_allowed("jupiter") is False


def test_revoke_retires_grant() -> None:
    _live_with_operation_grant("jupiter", symbol="SOL/USDC")
    permissions.revoke("jupiter")
    assert grants.grant_active("jupiter") is False
    assert permissions.live_orders_allowed("jupiter") is False


def test_reissue_replaces_previous_grant() -> None:
    _live_with_operation_grant("jupiter", symbol="SOL/USDC")
    _live_with_operation_grant("jupiter", symbol="BTC/USDT")
    assert permissions.verify_grant("jupiter", {"symbol": "SOL/USDC"}) is False
    assert permissions.verify_grant("jupiter", {"symbol": "BTC/USDT"}) is True


# ── 9. issue_grant contract ───────────────────────────────────────────────────


def test_issue_grant_requires_confirm_and_reason() -> None:
    with pytest.raises(permissions.PermissionDeniedError):
        grants.issue_grant("jupiter", confirm=False, reason="x", symbol="SOL/USDC")
    with pytest.raises(ValueError):
        grants.issue_grant("jupiter", confirm=True, reason="  ", symbol="SOL/USDC")
    with pytest.raises(ValueError):
        grants.issue_grant("jupiter", confirm=True, reason="x", ttl_seconds=99_999)


def test_issue_grant_needs_live_mode_for_verify() -> None:
    """A grant without the LIVE mode still denies — mode AND grant required."""
    grants.issue_grant("jupiter", confirm=True, reason="orphan grant", symbol="SOL/USDC")
    assert permissions.get_mode("jupiter") is permissions.PermissionMode.DISCONNECTED
    assert permissions.verify_grant("jupiter", {"symbol": "SOL/USDC"}) is False
    assert permissions.live_orders_allowed("jupiter") is False


# ── 10. Audit + secrecy ───────────────────────────────────────────────────────


def test_denials_are_audited() -> None:
    _live_with_operation_grant("jupiter", symbol="SOL/USDC")
    with pytest.raises(permissions.PermissionDeniedError):
        permissions.require_live_order("jupiter", {"symbol": "BTC/USDT"})
    events = [e["event"] for e in permissions.get_audit(50)]
    assert "live_order_denied" in events
    assert "grant_issued" in events


def test_key_file_is_0600_and_never_leaks() -> None:
    _live_with_operation_grant("jupiter", symbol="SOL/USDC")
    key_path = _key_file()
    assert key_path.exists()
    assert (key_path.stat().st_mode & 0o777) == 0o600
    # Snapshot/record/audit must not contain key material or signatures.
    snap = json.dumps(permissions.snapshot())
    record = json.dumps(permissions.get_record("jupiter"))
    audit = _audit_file().read_text() if _audit_file().exists() else ""
    key_hex = _read_key().decode()
    for blob in (snap, record, audit):
        assert key_hex not in blob
        assert '"signature"' not in blob


def _audit_file() -> Path:
    return permissions._base_dir() / "permissions_log.jsonl"
