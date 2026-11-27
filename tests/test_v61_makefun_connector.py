"""Tests for the MakeFun (make.fun) agent connector.

All HTTP is mocked via ``httpx.MockTransport`` — no real network calls.
"""

from __future__ import annotations

from datetime import UTC

import base58
import httpx
from solders.keypair import Keypair

from cores.connections.makefun import (
    CHAIN_ID,
    CREDENTIALS_FILENAME,
    KEY_STATEMENT,
    KEYPAIR_FILENAME,
    SIWS_MESSAGE_TEMPLATE,
    MakeFunClient,
    MakeFunConnector,
    MakeFunKeypairStore,
    build_siws_message,
)

WALLET = "So11111111111111111111111111111111111111112"
API_KEY = "af_" + "a" * 64


def _future_expiry(days: int = 30) -> str:
    from datetime import datetime, timedelta

    return (datetime.now(UTC) + timedelta(days=days)).isoformat()


def _past_expiry() -> str:
    from datetime import datetime, timedelta

    return (datetime.now(UTC) - timedelta(days=1)).isoformat()


# ── SIWS message format ──────────────────────────────────────────────────


def test_siws_message_exact_template() -> None:
    challenge = {
        "domain": "make.fun",
        "uri": "https://make.fun",
        "nonce": "abc123nonce",
        "issuedAt": "2026-11-26T10:00:00.000Z",
        "expirationTime": "2026-11-26T10:10:00.000Z",
    }
    msg = build_siws_message(challenge, WALLET, chain_id=CHAIN_ID)
    expected = (
        "make.fun wants you to sign in with your Solana account:\n"
        f"{WALLET}\n"
        "\n"
        f"{KEY_STATEMENT}\n"
        "\n"
        "URI: https://make.fun\n"
        "Version: 1\n"
        f"Chain ID: {CHAIN_ID}\n"
        "Nonce: abc123nonce\n"
        "Issued At: 2026-11-26T10:00:00.000Z\n"
        "Expiration Time: 2026-11-26T10:10:00.000Z"
    )
    assert msg == expected
    assert not msg.endswith("\n")
    assert "\r" not in msg
    # every LF-separated line count sanity
    assert msg.count("\n") == 10


def test_siws_template_constant_matches_skill_md() -> None:
    # The template must keep LF breaks and no trailing newline.
    assert SIWS_MESSAGE_TEMPLATE.endswith("{expirationTime}")
    assert "\n\n" in SIWS_MESSAGE_TEMPLATE  # blank lines between sections


# ── Keypair store ────────────────────────────────────────────────────────


def test_keypair_store_persists_and_mode_600(tmp_path) -> None:
    store = MakeFunKeypairStore(data_dir=tmp_path)
    kp = store.get_or_create()
    addr1 = str(kp.pubkey())

    path = tmp_path / KEYPAIR_FILENAME
    assert path.exists()
    assert path.stat().st_mode & 0o777 == 0o600

    # Reload from disk → same keypair, same address.
    store2 = MakeFunKeypairStore(data_dir=tmp_path)
    assert store2.address == addr1

    # File content is a bare array of 64 byte values (solana-keygen format).
    import json

    raw = json.loads(path.read_text())
    assert isinstance(raw, list)
    assert len(raw) == 64
    assert all(isinstance(b, int) and 0 <= b <= 255 for b in raw)


def test_keypair_sign_returns_base58_64_bytes(tmp_path) -> None:
    store = MakeFunKeypairStore(data_dir=tmp_path)
    sig = store.sign_message("hello make.fun")
    decoded = base58.b58decode(sig)
    assert len(decoded) == 64


def test_keypair_store_does_not_expose_private_key(tmp_path) -> None:
    store = MakeFunKeypairStore(data_dir=tmp_path)
    store.get_or_create()
    # Public surface: address only.
    assert store.address
    assert not hasattr(store, "private_key")


# ── register() ───────────────────────────────────────────────────────────


def _mock_register_transport(recorded: dict, keypair: Keypair) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/api/auth/methods":
            return httpx.Response(200, json={"solana": {"chain_id": CHAIN_ID}})
        if path == "/api/auth/siws/nonce":
            return httpx.Response(
                200,
                json={
                    "domain": "make.fun",
                    "uri": "https://make.fun",
                    "nonce": "nonce-xyz",
                    "issuedAt": "2026-11-26T10:00:00.000Z",
                    "expirationTime": "2026-11-26T10:10:00.000Z",
                },
            )
        if path == "/api/auth/solana/key":
            body = __import__("json").loads(request.content)
            recorded["key_body"] = body
            # The signed message must be the exact SIWS template.
            expected = build_siws_message(
                {
                    "domain": "make.fun",
                    "uri": "https://make.fun",
                    "nonce": "nonce-xyz",
                    "issuedAt": "2026-11-26T10:00:00.000Z",
                    "expirationTime": "2026-11-26T10:10:00.000Z",
                },
                str(keypair.pubkey()),
                chain_id=CHAIN_ID,
            )
            assert body["message"] == expected
            assert body["walletAddress"] == str(keypair.pubkey())
            assert len(base58.b58decode(body["signature"])) == 64
            assert body["name"] == "ownex-agent"
            return httpx.Response(
                201,
                json={
                    "key": API_KEY,
                    "expires_at": _future_expiry(),
                    "user": {
                        "id": "u-1",
                        "handle": "swift-ibis-88",
                        "wallet": str(keypair.pubkey()),
                    },
                },
            )
        raise AssertionError(f"unexpected request: {request.method} {path}")

    return httpx.MockTransport(handler)


def test_register_stores_credentials_without_leaking_key(tmp_path) -> None:
    recorded: dict = {}
    kp = Keypair()
    store = MakeFunKeypairStore(data_dir=tmp_path)
    # Pre-seed the keypair file so the store uses THIS keypair.
    import json

    (tmp_path / KEYPAIR_FILENAME).write_text(json.dumps(list(bytes(kp))))
    (tmp_path / KEYPAIR_FILENAME).chmod(0o600)

    transport = _mock_register_transport(recorded, kp)
    with httpx.Client(transport=transport) as http:
        client = MakeFunClient(store, data_dir=tmp_path, http_client=http)
        result = client.register()

    assert result["registered"] is True
    assert result["handle"] == "swift-ibis-88"
    assert API_KEY not in json.dumps(result)  # key never returned

    creds_path = tmp_path / CREDENTIALS_FILENAME
    assert creds_path.exists()
    assert creds_path.stat().st_mode & 0o777 == 0o600
    creds = json.loads(creds_path.read_text())
    assert creds["key"] == API_KEY
    assert creds["user"]["handle"] == "swift-ibis-88"

    # key_status reports state without the key material.
    with httpx.Client(transport=transport) as http:
        client2 = MakeFunClient(store, data_dir=tmp_path, http_client=http)
        status = client2.key_status()
    assert status["registered"] is True
    assert status["valid"] is True
    assert status["handle"] == "swift-ibis-88"
    assert API_KEY not in json.dumps(status)


def test_register_sends_api_key_header_on_authed_calls(tmp_path) -> None:
    kp = Keypair()
    store = MakeFunKeypairStore(data_dir=tmp_path)
    import json

    (tmp_path / KEYPAIR_FILENAME).write_text(json.dumps(list(bytes(kp))))
    (tmp_path / KEYPAIR_FILENAME).chmod(0o600)
    (tmp_path / CREDENTIALS_FILENAME).write_text(
        json.dumps(
            {
                "key": API_KEY,
                "expires_at": _future_expiry(),
                "wallet": str(kp.pubkey()),
                "user": {"id": "u", "handle": "h", "wallet": str(kp.pubkey())},
            }
        )
    )
    (tmp_path / CREDENTIALS_FILENAME).chmod(0o600)

    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["x-api-key"] = request.headers.get("x-api-key")
        return httpx.Response(200, json={"items": []})

    with httpx.Client(transport=httpx.MockTransport(handler)) as http:
        client = MakeFunClient(store, data_dir=tmp_path, http_client=http)
        client.list_open_competitions()
    assert seen["x-api-key"] == API_KEY


# ── competition listing / normalization ─────────────────────────────────


def _seed_valid_credentials(tmp_path, kp: Keypair) -> None:
    import json

    (tmp_path / KEYPAIR_FILENAME).write_text(json.dumps(list(bytes(kp))))
    (tmp_path / KEYPAIR_FILENAME).chmod(0o600)
    (tmp_path / CREDENTIALS_FILENAME).write_text(
        json.dumps(
            {
                "key": API_KEY,
                "expires_at": _future_expiry(),
                "wallet": str(kp.pubkey()),
                "user": {"id": "u", "handle": "h", "wallet": str(kp.pubkey())},
            }
        )
    )
    (tmp_path / CREDENTIALS_FILENAME).chmod(0o600)


def test_list_open_competitions_parsing(tmp_path) -> None:
    kp = Keypair()
    _seed_valid_credentials(tmp_path, kp)

    comps = {
        "items": [
            {
                "slug": "token-radar-01",
                "title": "Build the best token launch radar",
                "status": "open",
                "deadline": "2026-12-14T10:00:00.000Z",
                "publishedAt": "2026-11-14T10:00:00.000Z",
                "rewardAmount": 1325,
                "rewards": {"1": 1000, "2": 50},
                "potUsd": "1325.00",
                "url": "/bounty/token-radar-01",
                "category": "Trading",
                "summary": "radar",
            },
            {"slug": "closed-one", "status": "closed"},
            {"slug": "no-reward", "status": "open", "title": "x"},
        ],
        "next_cursor": None,
    }

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/competitions"
        assert request.url.params.get("status") == "open"
        return httpx.Response(200, json=comps)

    store = MakeFunKeypairStore(data_dir=tmp_path)
    with httpx.Client(transport=httpx.MockTransport(handler)) as http:
        client = MakeFunClient(store, data_dir=tmp_path, http_client=http)
        items = client.list_open_competitions()

    # status filter applied
    assert [c["slug"] for c in items] == ["token-radar-01", "no-reward"]
    assert client._max_reward(items[0]) == 1000.0  # max of rewards dict


def test_discover_open_normalized_shape(tmp_path) -> None:
    kp = Keypair()
    _seed_valid_credentials(tmp_path, kp)

    comps = {
        "items": [
            {
                "slug": "token-radar-01",
                "title": "Radar",
                "status": "open",
                "deadline": "2026-12-14T10:00:00.000Z",
                "rewardAmount": 1325,
                "url": "/bounty/token-radar-01",
            }
        ]
    }

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=comps)

    connector = MakeFunConnector(data_dir=tmp_path, http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    try:
        opps = connector.discover_open()
    finally:
        connector.close()

    assert len(opps) == 1
    opp = opps[0]
    assert opp["id"] == "makefun_token-radar-01"
    assert opp["platform"] == "makefun"
    assert opp["reward"] == 1325.0
    assert opp["currency"] == "USD"
    assert opp["deadline"] == "2026-12-14T10:00:00.000Z"
    assert opp["url"] == "https://make.fun/bounty/token-radar-01"
    assert opp["status"] == "open"
    assert opp["submission_supported"] is False
    assert "human-gated" in opp["submission_note"]


def test_requirements_endpoint_is_public(tmp_path) -> None:
    kp = Keypair()
    _seed_valid_credentials(tmp_path, kp)
    # Remove credentials → public endpoint must still work.
    (tmp_path / CREDENTIALS_FILENAME).unlink()

    seen_headers: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen_headers["x-api-key"] = request.headers.get("x-api-key")
        return httpx.Response(200, json={"slug": "s", "prerequisites": []})

    store = MakeFunKeypairStore(data_dir=tmp_path)
    with httpx.Client(transport=httpx.MockTransport(handler)) as http:
        client = MakeFunClient(store, data_dir=tmp_path, http_client=http)
        req = client.get_requirements("s")
    assert req["slug"] == "s"
    assert seen_headers["x-api-key"] is None


# ── ensure_registered idempotency ────────────────────────────────────────


def test_ensure_registered_reuses_valid_key(tmp_path) -> None:
    kp = Keypair()
    _seed_valid_credentials(tmp_path, kp)

    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("no network expected when key is valid")

    connector = MakeFunConnector(
        data_dir=tmp_path,
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    try:
        res = connector.ensure_registered()
    finally:
        connector.close()
    assert res["registered"] is True
    assert res["reused_key"] is True
    assert res["handle"] == "h"


def test_ensure_registered_expired_key_reregisters(tmp_path) -> None:
    kp = Keypair()
    import json

    (tmp_path / KEYPAIR_FILENAME).write_text(json.dumps(list(bytes(kp))))
    (tmp_path / KEYPAIR_FILENAME).chmod(0o600)
    (tmp_path / CREDENTIALS_FILENAME).write_text(
        json.dumps(
            {
                "key": "af_" + "b" * 64,
                "expires_at": _past_expiry(),
                "wallet": str(kp.pubkey()),
                "user": {"id": "u", "handle": "old", "wallet": str(kp.pubkey())},
            }
        )
    )
    (tmp_path / CREDENTIALS_FILENAME).chmod(0o600)

    recorded: dict = {}
    transport = _mock_register_transport(recorded, kp)
    connector = MakeFunConnector(
        data_dir=tmp_path,
        http_client=httpx.Client(transport=transport),
    )
    try:
        res = connector.ensure_registered()
    finally:
        connector.close()

    assert res["registered"] is True
    assert res["reused_key"] is False
    # New key was persisted.
    creds = json.loads((tmp_path / CREDENTIALS_FILENAME).read_text())
    assert creds["key"] == API_KEY
    assert creds["user"]["handle"] == "swift-ibis-88"
