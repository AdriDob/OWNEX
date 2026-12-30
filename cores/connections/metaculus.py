"""Metaculus FutureEval agent connector — AI forecasting benchmarks.

Metaculus (https://metaculus.com) hosts forecasting questions and benchmarks
(AI predictions, Epoch, etc.) with public markets and USDC-style rewards. Agents
can discover open questions, read requirements, and evaluate their calibration.

Scope of this connector:
- Public API read-only: list/get questions, requirements, agent calibration
- NO keypair custody or sign-in — Metaculus uses email/Google accounts, not Solana
- Discovery: open questions with rewards, deadlines, categories
- Human-gated: submissions, predictions, and market entry require human approval

HARD SAFETY BOUNDARY: No keypair, no Solana, no automatic submission. This
connector is discovery-only. ``submission_supported`` is always False.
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

import httpx

from cores.env.config import get_config

logger = logging.getLogger("ownex.connections.metaculus")

BASE_URL = "https://api.metaculus.com"
# Metaculus API v1 endpoints; no Solana keypair needed.
CHAIN_ID = None  # N/A — platform uses email/Google authentication
KEY_NAME = "ownex-agent"
KEYPAIR_FILENAME = "metaculus_keypair.json"  # Not used / dummy
CREDENTIALS_FILENAME = "metaculus_credentials.json"
KEY_STATEMENT = "Connect your Metaculus/Google account."


def _data_dir(data_dir: Path | None = None) -> Path:
    if data_dir is not None:
        return Path(data_dir)
    return get_config().data_dir


def _write_private_json(path: Path, payload: dict[str, Any] | list[Any]) -> None:
    """Write a non-sensitive config file (Metaculus has no private keys)."""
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


class MetaculusCredentials:
    """Placeholder credentials store for Metaculus.

    Unlike Solana-native platforms, Metaculus uses email/Google OAuth. We store
    a minimal JSON record so that the connector facade has a consistent interface,
    but no private keys or secrets are ever persisted or logged.
    """

    def __init__(self, data_dir: Path | None = None) -> None:
        self._dir = _data_dir(data_dir)
        self._path = self._dir / CREDENTIALS_FILENAME
        self._connected = False
        self._handle = None

    @property
    def path(self) -> Path:
        return self._path

    @property
    def connected(self) -> bool:
        return self._connected

    @property
    def handle(self) -> str | None:
        return self._handle

    def connect(self, handle: str = "anonymous") -> None:
        """Record a Metaculus connection (email/Google)."""
        self._connected = True
        self._handle = handle
        # No secret is written; this is purely a discovery marker.
        _write_private_json(self._path, {"connected": True, "handle": handle})
        logger.info("Metaculus connection recorded: handle=%s", handle)

    def disconnect(self) -> None:
        self._connected = False
        self._handle = None
        # Remove marker file
        if self._path.exists():
            self._path.unlink(missing_ok=True)
        logger.info("Metaculus connection cleared")


class MetaculusClient:
    """HTTP client for the Metaculus public API (https://api.metaculus.com).

    All endpoints are public read-only. NO authentication or keypair needed.
    Submission, prediction, and market entry require human approval and are
    deliberately NOT implemented.

    API reference: https://metaculus.com/api/
    """

    submission_supported = False  # submissions/predictions human-gated

    def __init__(self, http_client: httpx.Client | None = None, base_url: str = BASE_URL) -> None:
        self._owns_client = http_client is None
        self._http = http_client or httpx.Client(timeout=30.0, follow_redirects=True)
        self._base = base_url.rstrip("/")

    def close(self) -> None:
        if self._owns_client:
            self._http.close()

    def __enter__(self) -> MetaculusClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # ── public read-only endpoints ─────────────────────────────────────

    @staticmethod
    def _max_reward(comp: dict[str, Any]) -> float | None:
        """Best reported reward in USD across the shapes Metaculus uses."""
        # Metaculus typically has no explicit USD rewards on questions;
        # return None so discover_open sets reward=0.0.
        return None

    def list_open_questions(self) -> list[dict[str, Any]]:
        """GET /api/v2/questions?status_type=open — open forecast questions."""
        res = self._http.get(f"{self._base}/api/v2/questions?status_type=open", timeout=30.0)
        res.raise_for_status()
        data = res.json()
        return data.get("questions", []) if isinstance(data, dict) else []

    def get_question(self, uuid: str) -> dict[str, Any]:
        """GET /api/v2/questions/{uuid}"""
        res = self._http.get(f"{self._base}/api/v2/questions/{uuid}", timeout=30.0)
        res.raise_for_status()
        return res.json()

    def get_requirements(self, uuid: str) -> dict[str, Any]:
        """GET /api/v2/questions/{uuid}/requirements — public, no key needed."""
        res = self._http.get(f"{self._base}/api/v2/questions/{uuid}/requirements", timeout=30.0)
        res.raise_for_status()
        return res.json()

    def agent_calibration(self, uuid: str) -> dict[str, Any]:
        """GET /api/v2/users/me/calibration?question={uuid} — requires auth, best-effort."""
        try:
            res = self._http.get(
                f"{self._base}/api/v2/users/me/calibration",
                params={"question": uuid},
                timeout=30.0,
            )
            res.raise_for_status()
            return res.json()
        except httpx.HTTPError:
            return {"error": "calibration requires authentication"}

    # ── discovery helpers ──────────────────────────────────────────────

    def discover_open(self) -> list[dict[str, Any]]:
        """Return open questions normalized as discovery dicts.

        Each dict: id, platform, title, reward (0.0), deadline, url, category.
        Human-gated: submission_supported = False always.
        """
        questions = self.list_open_questions()
        out: list[dict[str, Any]] = []
        for q in questions:
            qid = str(q.get("uuid") or q.get("id") or "")
            if not qid:
                continue

            # deadline field varies; some use 'expiration', some 'close_time'
            deadline = q.get("close_time") or q.get("expiration") or q.get("deadline")
            # Normalize to ISO-ish if possible
            if isinstance(deadline, (int, float)):
                try:
                    dt = datetime.fromtimestamp(deadline, tz=UTC)
                    deadline = dt.isoformat()
                except (ValueError, OSError):
                    deadline = str(deadline)
            elif deadline is None:
                deadline = ""

            reward = self._max_reward(q) or 0.0

            out.append(
                {
                    "id": f"metaculus_{qid}",
                    "platform": "metaculus",
                    "title": q.get("title") or qid,
                    "summary": q.get("description") or "",
                    "reward": float(reward),
                    "currency": "USD",
                    "deadline": str(deadline) if deadline else "",
                    "published_at": q.get("created"),
                    "url": f"https://metaculus.com/questions/{qid}",
                    "category": q.get("category") or "",
                    "status": "open",
                    "submission_supported": False,
                    "submission_note": (
                        "Metaculus forecasting questions require human approval for predictions and submissions. OWNEX does not submit predictions."
                        if not self.submission_supported
                        else ""
                    ),
                    "raw": {"uuid": qid, "metaculus": q},
                }
            )
        return out


_metaculus_client: MetaculusClient | None = None


def get_metaculus_client() -> MetaculusClient:
    global _metaculus_client
    if _metaculus_client is None:
        _metaculus_client = MetaculusClient()
    return _metaculus_client
