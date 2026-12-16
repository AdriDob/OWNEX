"""Polymarket read-only adapter — public market data + public wallet positions.

Two strictly separated capabilities:

- Market data: Polymarket Gamma API (no auth, public).
- Wallet positions/trades: ``data-api.polymarket.com`` keyed by a PUBLIC
  address the user registers. No signer, no private key, no seed phrase.

The signing boundary does not exist in this module by construction: OWNEX
never places, cancels or redeems an order on Polymarket. Every value returned
here is read-only and carries the source endpoint + fetch timestamp so the
Patrimony screen can show provenance instead of inventing numbers.
"""

from __future__ import annotations

import logging
import re
import time
from datetime import UTC, datetime
from typing import Any

import httpx

logger = logging.getLogger("ownex.connections.polymarket")

GAMMA_API = "https://gamma-api.polymarket.com"
DATA_API = "https://data-api.polymarket.com"
CLOB_API = "https://clob.polymarket.com"

_ADDRESS_RE = re.compile(r"^0x[a-fA-F0-9]{40}$")

# Read-only endpoints used. Kept here so the UI can cite the exact source.
ENDPOINTS = {
    "markets": f"{GAMMA_API}/markets",
    "positions": f"{DATA_API}/positions",
    "value": f"{DATA_API}/value",
    "activity": f"{DATA_API}/activity",
}


class PolymarketUnavailableError(RuntimeError):
    """Polymarket public API unreachable or returned an unexpected payload."""


class PolymarketAddressError(ValueError):
    """The supplied wallet address is not a valid EVM address."""


def is_valid_address(address: str) -> bool:
    return bool(_ADDRESS_RE.match(address.strip()))


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _get_json(url: str, params: dict[str, Any] | None = None, timeout: float = 15.0) -> Any:
    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.get(url, params=params or {})
    except httpx.HTTPError as exc:
        raise PolymarketUnavailableError(f"No se pudo consultar {url}: {exc}") from exc
    if resp.status_code != 200:
        raise PolymarketUnavailableError(f"{url} respondió {resp.status_code}")
    try:
        return resp.json()
    except ValueError as exc:
        raise PolymarketUnavailableError(f"{url} devolvió un payload no-JSON") from exc


def verify_public() -> dict[str, Any]:
    """Evidence that the public connector works — no credentials involved."""
    started = time.time()
    markets = _get_json(ENDPOINTS["markets"], {"limit": 1, "closed": "false"})
    latency_ms = round((time.time() - started) * 1000, 1)
    sample = markets[0] if isinstance(markets, list) and markets else {}
    return {
        "ok": True,
        "latency_ms": latency_ms,
        "markets_sample": len(markets) if isinstance(markets, list) else 0,
        "sample_question": str(sample.get("question", ""))[:200],
        "source": ENDPOINTS["markets"],
        "fetched_at": _now(),
    }


def fetch_public_markets(limit: int = 20) -> list[dict[str, Any]]:
    """Open markets from Gamma API, normalized to a stable read-model."""
    data = _get_json(ENDPOINTS["markets"], {"limit": max(1, min(limit, 100)), "closed": "false"})
    if not isinstance(data, list):
        return []
    out: list[dict[str, Any]] = []
    for m in data:
        if not isinstance(m, dict):
            continue
        prices = m.get("outcomePrices") or []
        try:
            yes_price = float(prices[0]) if prices else 0.0
        except (TypeError, ValueError):
            yes_price = 0.0
        volume = m.get("volume")
        out.append(
            {
                "market_id": str(m.get("conditionId") or m.get("id") or ""),
                "question": str(m.get("question") or ""),
                "slug": str(m.get("slug") or ""),
                "yes_price": yes_price,
                "volume": float(volume) if isinstance(volume, (int, float, str)) and str(volume) else 0.0,
                "close_time": str(m.get("endDate") or ""),
                "source": ENDPOINTS["markets"],
                "fetched_at": _now(),
            }
        )
    return out


def _portfolio_value(address: str) -> dict[str, Any] | None:
    try:
        data = _get_json(ENDPOINTS["value"], {"user": address})
    except PolymarketUnavailableError:
        return None
    if isinstance(data, list) and data and isinstance(data[0], dict) and "value" in data[0]:
        try:
            return {"currency": "USDC", "amount": float(data[0]["value"])}
        except (TypeError, ValueError):
            return None
    return None


def sync_polymarket(address: str, *, market_limit: int = 20, activity_limit: int = 100) -> dict[str, Any]:
    """Read-only snapshot for one PUBLIC address.

    Returns the generic snapshot shape consumed by
    ``financial_normalizer.normalize_provider`` (positions, balances, records)
    plus market evidence. Never touches signing keys.
    """
    address = address.strip()
    if not is_valid_address(address):
        raise PolymarketAddressError("La dirección debe ser una address EVM 0x… de 40 hex")

    partial_errors: list[str] = []

    raw_positions = _get_json(ENDPOINTS["positions"], {"user": address, "limit": 500})
    if not isinstance(raw_positions, list):
        raw_positions = []

    positions: list[dict[str, Any]] = []
    for p in raw_positions:
        if not isinstance(p, dict):
            continue
        size = p.get("size") or 0.0
        avg_price = p.get("avgPrice") or 0.0
        current = p.get("curPrice") or 0.0
        value = p.get("currentValue") or 0.0
        try:
            pnl_pct = float(p.get("percentPnl") or 0.0)
        except (TypeError, ValueError):
            pnl_pct = 0.0
        positions.append(
            {
                "ticker": str(p.get("slug") or p.get("conditionId") or ""),
                "name": str(p.get("title") or ""),
                "asset_type": "prediction_market",
                "quantity": float(size),
                "avg_price": float(avg_price),
                "current_price": float(current),
                "value": float(value),
                "currency": "USDC",
                "pnl_percent": pnl_pct,
                "extra": {
                    "outcome": p.get("outcome"),
                    "condition_id": p.get("conditionId"),
                    "redeemable": p.get("redeemable"),
                    "cash_pnl": p.get("cashPnl"),
                    "source": ENDPOINTS["positions"],
                },
            }
        )

    balances: list[dict[str, Any]] = []
    total = _portfolio_value(address)
    if total:
        balances.append({"currency": "USDC", "amount": total["amount"], "source": ENDPOINTS["value"]})
    else:
        partial_errors.append("portfolio value endpoint unavailable")

    records: list[dict[str, Any]] = []
    try:
        activity = _get_json(
            ENDPOINTS["activity"],
            {"user": address, "limit": max(1, min(activity_limit, 500)), "type": "TRADE"},
        )
    except PolymarketUnavailableError as exc:
        activity = []
        partial_errors.append(str(exc))
    for a in activity if isinstance(activity, list) else []:
        if not isinstance(a, dict):
            continue
        side = str(a.get("side") or "").upper()
        records.append(
            {
                "type": "buy" if side == "BUY" else "sell" if side == "SELL" else "trade",
                "ticker": str(a.get("slug") or a.get("conditionId") or ""),
                "quantity": a.get("size") or 0.0,
                "price": a.get("price") or 0.0,
                "amount": a.get("usdcSize") or 0.0,
                "currency": "USDC",
                "date": str(a.get("timestamp") or ""),
                "description": f"{side} {a.get('outcome', '')} — {a.get('title', '')}".strip(),
            }
        )

    markets: list[dict[str, Any]] = []
    try:
        markets = fetch_public_markets(limit=market_limit)
    except PolymarketUnavailableError as exc:
        partial_errors.append(str(exc))

    return {
        "wallet_address": address,
        "wallet_mode": "public_address_only",
        "signer": "none",
        "positions": positions,
        "balances": balances,
        "records": records,
        "markets": markets,
        "clob_reachable": "not_queried",
        "partial_errors": partial_errors,
        "fetched_at": _now(),
        "synced_at": _now(),
        "sources": dict(ENDPOINTS),
    }
