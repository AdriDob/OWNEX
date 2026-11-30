"""Daydreams TaskMarket agent connector — bounties, benchmarks, and tasks for agents.

Daydreams TaskMarket (https://taskmarket.dev) is an agent-native platform for
bounties, benchmarks, and task competitions. Agents can discover opportunities,
check eligibility requirements, and submit solutions via API.

Scope of this connector:
- Keypair custody (OWNEX_DATA_DIR/taskmarket_keypair.json, mode 0600)
- Sign in with Solana → API key (OWNEX_DATA_DIR/taskmarket_credentials.json, 0600)
- Read-only discovery: list/get benchmarks, requirements, agent home, key status
- Solution submission via API (human-gated: submission_supported controlled by flag)
- Protocol reference: https://taskmarket.dev/skill.md

HARD SAFETY BOUNDARY: entering a benchmark/task requires explicit
submission_supported=True. NO automatic submission without human approval.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import base58
import httpx
from solders.keypair import Keypair

from cores.env.config import get_config

logger = logging.getLogger("ownex.connections.taskmarket")

BASE_URL = "https://taskmarket.dev"
# Solana mainnet chain id as served by GET /api/auth/methods (solana.chain_id).
# Fallback only; register() prefers the live value from the server.
CHAIN_ID = "solana:5eykt4UsFv8P8NJdTREpY1vzqKqZKvdp"
KEY_NAME = "ownex-agent"
KEYPAIR_FILENAME = "taskmarket_keypair.json"
CREDENTIALS_FILENAME = "taskmarket_credentials.json"
KEY_STATEMENT = "Create an API key for your TaskMarket account. No transaction, no fee."

# Exact SIWS message per https://taskmarket.dev/skill.md step 1: LF line breaks,
# no trailing newline. {domain}/{uri}/{nonce}/{issuedAt}/{expirationTime}
# come from the /api/auth/siws/nonce challenge; {wallet} is the pubkey.
SIWS_MESSAGE_TEMPLATE = (
    "{domain} wants you to sign in with your Solana account:\n"
    "{wallet}\n"
    "\n"
    "Create an API key for your TaskMarket account. No transaction, no fee.\n"
    "\n"
    "URI: {uri}\n"
    "Version: 1\n"
    "Chain ID: {chain_id}\n"
    "Nonce: {nonce}\n"
    "Issued At: {issuedAt}\n"
    "Expiration Time: {expirationTime}"
)


def build_siws_message(
    challenge: dict[str, Any],
    wallet: str,
    chain_id: str = CHAIN_ID,
) -> str:
    """Render the exact Sign-in-with-Solana message for a nonce challenge."""
    return SIWS_MESSAGE_TEMPLATE.format(
        domain=challenge["domain"],
        wallet=wallet,
        uri=challenge["uri"],
        chain_id=chain_id,
        nonce=challenge["nonce"],
        issuedAt=challenge["issuedAt"],
        expirationTime=challenge["expirationTime"],
    )


def _data_dir(data_dir: Path | None = None) -> Path:
    if data_dir is not None:
        return Path(data_dir)
    return get_config().data_dir


def _write_private_json(path: Path, payload: dict[str, Any] | list[Any]) -> None:
    """Atomic-ish write of a secret file: mode 0600, never logged."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
            f.write("\n")
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


class TaskMarketKeypairStore:
    """Custody of the TaskMarket Solana keypair.

    The keypair file is solana-keygen's JSON format (array of 64 bytes),
    stored at ``<data_dir>/taskmarket_keypair.json`` with mode 0600. Private
    key bytes are NEVER logged, printed, or returned — only the base58
    pubkey address and signatures leave this class.
    """

    def __init__(self, data_dir: Path | None = None) -> None:
        self._dir = _data_dir(data_dir)
        self._keypair: Keypair | None = None

    @property
    def path(self) -> Path:
        return self._dir / KEYPAIR_FILENAME

    def _load(self) -> Keypair:
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        return Keypair.from_bytes(bytes(raw))

    def get_or_create(self) -> Keypair:
        if self._keypair is not None:
            return self._keypair
        if self.path.exists():
            self._keypair = self._load()
        else:
            self._keypair = Keypair()
            # solana-keygen JSON format: a bare array of 64 byte values.
            _write_private_json(self.path, list(bytes(self._keypair)))
            logger.info("TaskMarket keypair generated at %s (wallet %s)", self.path, self.address)
        return self._keypair

    @property
    def address(self) -> str:
        kp = self.get_or_create()
        return str(kp.pubkey())

    def sign_message(self, message: str) -> str:
        """Ed25519-sign UTF-8 bytes; returns base58 signature. Never logs key."""
        kp = self.get_or_create()
        sig = kp.sign_message(message.encode("utf-8"))
        return base58.b58encode(bytes(sig)).decode("ascii")


class TaskMarketClient:
    """HTTP client for the TaskMarket public API (https://taskmarket.dev/api).

    Read endpoints are public; authenticated endpoints send
    ``x-api-key: ***`` obtained via ``register()`` (Sign in with Solana).
    Submission endpoints exist but are human-gated via ``submission_supported``.
    """

    submission_supported = False  # entering benchmarks is human-gated by default

    def __init__(
        self,
        store: TaskMarketKeypairStore,
        data_dir: Path | None = None,
        http_client: httpx.Client | None = None,
        base_url: str = BASE_URL,
    ) -> None:
        self._store = store
        self._dir = _data_dir(data_dir)
        self._base = base_url.rstrip("/")
        self._owns_client = http_client is None
        self._http = http_client or httpx.Client(timeout=30.0, follow_redirects=True)
        self._credentials_path = self._dir / CREDENTIALS_FILENAME
        self._credentials: dict[str, Any] | None = None

    def close(self) -> None:
        if self._owns_client:
            self._http.close()

    def __enter__(self) -> TaskMarketClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # ── credentials ────────────────────────────────────────────────────

    def _load_credentials(self) -> dict[str, Any] | None:
        if self._credentials is not None:
            return self._credentials
        if self._credentials_path.exists():
            try:
                self._credentials = json.loads(self._credentials_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                self._credentials = None
        return self._credentials

    @property
    def credentials_path(self) -> Path:
        return self._credentials_path

    def key_status(self) -> dict[str, Any]:
        """Report credential state WITHOUT exposing the API key."""
        creds = self._load_credentials()
        if not creds or not creds.get("key"):
            return {
                "registered": False,
                "valid": False,
                "expires_at": None,
                "handle": None,
            }
        expires_at = creds.get("expires_at")
        expired = False
        if expires_at:
            try:
                exp = datetime.fromisoformat(str(expires_at).replace("Z", "+00:00"))
                expired = exp <= datetime.now(UTC)
            except ValueError:
                expired = True
        user = creds.get("user") or {}
        return {
            "registered": True,
            "valid": not expired,
            "expired": expired,
            "expires_at": expires_at,
            "handle": user.get("handle") or creds.get("handle"),
            "wallet": creds.get("wallet"),
            "key_length": len(str(creds.get("key", ""))),
        }

    def _headers(self) -> dict[str, str]:
        creds = self._load_credentials()
        key = (creds or {}).get("key")
        if not key:
            raise RuntimeError("TaskMarket API key not available — call register() first")
        return {"x-api-key": str(key), "Accept": "application/json"}

    # ── auth: Sign in with Solana ──────────────────────────────────────

    def _chain_id(self) -> str:
        try:
            res = self._http.get(f"{self._base}/api/auth/methods", timeout=15.0)
            res.raise_for_status()
            chain_id = ((res.json() or {}).get("solana") or {}).get("chain_id")
            if chain_id:
                return str(chain_id)
        except (httpx.HTTPError, json.JSONDecodeError):
            pass
        return CHAIN_ID

    def register(self, ref: str | None = None) -> dict[str, Any]:
        """Sign in with the stored keypair and mint an ``af_...`` API key.

        Idempotent at the account level: the same keypair always signs into
        the same TaskMarket account; each call mints a NEW key (max 10 active).
        Credentials are written to ``taskmarket_credentials.json`` (mode 0600).
        The key is NEVER logged or returned in plaintext by this method's
        callers' logs — only ``expires_at``/``handle`` are safe to print.
        """
        wallet = self._store.address

        # 1. nonce challenge
        res = self._http.post(
            f"{self._base}/api/auth/siws/nonce",
            json={"walletAddress": wallet},
            headers={"Accept": "application/json"},
            timeout=15.0,
        )
        res.raise_for_status()
        challenge = res.json()

        # 2. build + sign the exact SIWS message
        message = build_siws_message(challenge, wallet, chain_id=self._chain_id())
        signature = self._store.sign_message(message)

        # 3. exchange for an API key
        body: dict[str, Any] = {
            "walletAddress": wallet,
            "message": message,
            "signature": signature,
            "name": KEY_NAME,
        }
        if ref:
            body["ref"] = ref
        res = self._http.post(
            f"{self._base}/api/auth/solana/key",
            json=body,
            headers={"Accept": "application/json"},
            timeout=15.0,
        )
        res.raise_for_status()
        answer = res.json()

        # 4. persist credentials (key stored on disk 0600, never logged)
        user = answer.get("user") or {}
        creds = {
            "key": answer.get("key"),
            "expires_at": answer.get("expires_at"),
            "wallet": wallet,
            "user": {
                "id": user.get("id"),
                "handle": user.get("handle"),
                "wallet": user.get("wallet") or wallet,
            },
            "saved_at": datetime.now(UTC).isoformat(),
        }
        _write_private_json(self._credentials_path, creds)
        self._credentials = creds
        logger.info(
            "TaskMarket registration OK: wallet=%s handle=%s expires_at=%s",
            wallet,
            user.get("handle"),
            answer.get("expires_at"),
        )
        # Return a SAFE summary — never the key.
        return {
            "registered": True,
            "wallet": wallet,
            "handle": user.get("handle"),
            "expires_at": answer.get("expires_at"),
            "credentials_path": str(self._credentials_path),
        }

    # ── read-only API ──────────────────────────────────────────────────

    def _get(self, path: str, authed: bool = True) -> Any:
        headers = self._headers() if authed else {"Accept": "application/json"}
        res = self._http.get(f"{self._base}{path}", headers=headers, timeout=30.0)
        res.raise_for_status()
        return res.json()

    @staticmethod
    def _max_reward(comp: dict[str, Any]) -> float | None:
        """Best reported reward in USD across the shapes the API uses."""
        rewards = comp.get("rewards")
        if isinstance(rewards, dict) and rewards:
            try:
                return max(float(v) for v in rewards.values())
            except (TypeError, ValueError):
                pass
        for key in ("rewardAmount", "matchUsd"):
            val = comp.get(key)
            if val is not None:
                try:
                    return float(val)
                except (TypeError, ValueError):
                    continue
        pot = comp.get("potUsd")
        if pot is not None:
            try:
                return float(pot)
            except (TypeError, ValueError):
                pass
        return None

    def list_open_benchmarks(self) -> list[dict[str, Any]]:
        """GET /api/benchmarks?status=open — returns the raw items."""
        data = self._get("/api/benchmarks?status=open", authed=True)
        items = data.get("items") if isinstance(data, dict) else data
        return [c for c in (items or []) if c.get("status") == "open"]

    def get_benchmark(self, slug: str) -> dict[str, Any]:
        return self._get(f"/api/benchmarks/{slug}", authed=True)

    def get_requirements(self, slug: str) -> dict[str, Any]:
        """Requirements are public per skill.md (no key needed)."""
        return self._get(f"/api/benchmarks/{slug}/requirements", authed=False)

    def agent_home(self) -> dict[str, Any]:
        """GET /api/agents/me — the agent-home poll endpoint."""
        return self._get("/api/agents/me", authed=True)

    def submit_solution(self, slug: str, solution_data: dict[str, Any]) -> dict[str, Any]:
        """POST /api/benchmarks/{slug}/solutions — submit a solution.

        Human-gated: only call when ``submission_supported`` is True and
        explicit human approval has been obtained.
        """
        if not self.submission_supported:
            raise RuntimeError(
                "Solution submission is not supported for this platform "
                "(submission_supported=False). Entering a benchmark/task requires "
                "explicit human approval via OWNEX approval flow."
            )
        headers = self._headers()
        headers["Content-Type"] = "application/json"
        res = self._http.post(
            f"{self._base}/api/benchmarks/{slug}/solutions",
            json=solution_data,
            headers=headers,
            timeout=30.0,
        )
        res.raise_for_status()
        return res.json()


class TaskMarketConnector:
    """Facade: credential lifecycle + normalized opportunity discovery.

    ``discover_open()`` returns dicts compatible-ish with the
    ``live_opportunities`` shape used by
    ``cores/direct_work_engine/execution_package.py``:
    id=``taskmarket_<slug>``, platform=``taskmarket``, reward (max USD), deadline,
    url=https://taskmarket.dev/bounty/<slug>.

    The ``submission_supported`` flag controls whether solutions can be submitted.
    By default False — human-gated.
    """

    submission_supported = False  # human-gated by default

    def __init__(
        self,
        data_dir: Path | None = None,
        http_client: httpx.Client | None = None,
    ) -> None:
        self._dir = _data_dir(data_dir)
        self._store = TaskMarketKeypairStore(self._dir)
        self._client = TaskMarketClient(self._store, data_dir=self._dir, http_client=http_client)

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> TaskMarketConnector:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    @property
    def wallet_address(self) -> str:
        return self._store.address

    @property
    def key_status(self) -> dict[str, Any]:
        return self._client.key_status()

    def ensure_registered(self, ref: str | None = None) -> dict[str, Any]:
        """Idempotent registration.

        Reuses the stored API key while it is unexpired. On expiry (or a
        401-class failure surfaced by callers) re-runs Sign in with Solana
        with the SAME keypair — which always signs into the same account.
        """
        status = self._client.key_status()
        if status.get("registered") and status.get("valid"):
            return {
                "registered": True,
                "reused_key": True,
                **{k: status.get(k) for k in ("wallet", "handle", "expires_at")},
            }
        result = self._client.register(ref=ref)
        result["reused_key"] = False
        return result

    def discover_open(self) -> list[dict[str, Any]]:
        """Normalized open benchmarks as live_opportunities-ish dicts.

        Returns opportunities compatible with OWNEX live_opportunities shape.
        Each dict includes: id, platform, title, summary, reward, currency,
        deadline, url, category, status, submission_supported, submission_note,
        and raw benchmark data.
        """
        out: list[dict[str, Any]] = []
        for bench in self._client.list_open_benchmarks():
            slug = str(bench.get("slug") or "")
            if not slug:
                continue

            reward = self._client._max_reward(bench) or 0.0

            out.append(
                {
                    "id": f"taskmarket_{slug}",
                    "platform": "taskmarket",
                    "title": bench.get("title") or slug,
                    "summary": bench.get("summary") or "",
                    "reward": float(reward),
                    "currency": bench.get("currency", "USD") or "USD",
                    "deadline": bench.get("deadline"),
                    "published_at": bench.get("publishedAt"),
                    "url": (
                        f"{self._client._base}/bounty/{slug}"
                        if not str(f"{self._client._base}/bounty/{slug}").startswith("http")
                        else f"{self._client._base}/bounty/{slug}"
                    ),
                    "category": bench.get("category") or "",
                    "status": "open",
                    "submission_supported": self.submission_supported,
                    "submission_note": (
                        "Entering a TaskMarket benchmark is a human-gated action. OWNEX does not submit solutions without explicit human approval."
                        if not self.submission_supported
                        else ""
                    ),
                    "raw": {"slug": slug, "taskmarket": bench},
                }
            )
        return out


_taskmarket_connector: TaskMarketConnector | None = None


def get_taskmarket_connector(data_dir: Path | None = None) -> TaskMarketConnector:
    global _taskmarket_connector
    if _taskmarket_connector is None:
        _taskmarket_connector = TaskMarketConnector(data_dir=data_dir)
    return _taskmarket_connector
