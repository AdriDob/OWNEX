"""Limitless public CLOB market-data client.

This connector is intentionally read-only. It has no authentication handling,
wallet support, signing, order placement, cancellation, or transaction methods.
The caller must enforce both legal-review and OWNEX connection-permission gates
before constructing it with enabled=True.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

BASE_URL = "https://api.limitless.exchange"
_RAW_SHARE_SCALE = Decimal("1000000")
_SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,158}[a-z0-9])?$")


class ProviderDisabledError(PermissionError):
    """Raised when a public-data connector is used before explicit approval."""


class ProviderResponseError(RuntimeError):
    """Raised when a provider response does not match the documented schema."""


def _decimal(value: Any, field: str) -> Decimal:
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ProviderResponseError(f"Invalid {field} in provider response") from exc
    if not parsed.is_finite():
        raise ProviderResponseError(f"Non-finite {field} in provider response")
    return parsed


class LimitlessPublicDataClient:
    """Public market discovery and CLOB snapshots; no write capabilities."""

    def __init__(
        self,
        *,
        enabled: bool = False,
        http_client: httpx.Client | None = None,
        base_url: str = BASE_URL,
    ) -> None:
        self._enabled = enabled
        self._owns_client = http_client is None
        self._http = http_client or httpx.Client(
            base_url=base_url.rstrip("/"),
            timeout=httpx.Timeout(8.0, connect=3.0),
            follow_redirects=False,
            headers={"User-Agent": "OWNEX-PredictionBotLab/1.0"},
        )

    def close(self) -> None:
        if self._owns_client:
            self._http.close()

    def __enter__(self) -> LimitlessPublicDataClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _require_enabled(self) -> None:
        if not self._enabled:
            raise ProviderDisabledError("Limitless public data is disabled pending legal review and OWNEX READ_ONLY permission")

    def list_active_clob_markets(self, *, limit: int = 10, page: int = 1) -> dict[str, Any]:
        """Return a bounded page of active CLOB markets only."""
        self._require_enabled()
        if not 1 <= limit <= 10:
            raise ValueError("limit must be between 1 and 10")
        if page < 1:
            raise ValueError("page must be greater than 0")

        response = self._http.get(
            "/markets/active",
            params={"page": page, "limit": limit, "tradeType": "clob"},
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
            raise ProviderResponseError("Unexpected active-markets response")

        markets = []
        for row in payload["data"]:
            if not isinstance(row, dict) or row.get("tradeType") != "clob":
                continue
            slug = row.get("slug")
            if not isinstance(slug, str) or not _SLUG_RE.fullmatch(slug):
                continue
            markets.append(
                {
                    "id": row.get("id"),
                    "slug": slug,
                    "title": str(row.get("title") or slug)[:500],
                    "status": row.get("status"),
                    "expiration_timestamp_ms": row.get("expirationTimestamp"),
                    "volume": row.get("volumeFormatted"),
                    "liquidity": row.get("liquidityFormatted"),
                    "trade_type": "clob",
                    "market_type": row.get("marketType"),
                    "url": f"https://limitless.exchange/markets/{slug}",
                }
            )

        return {
            "provider": "limitless",
            "captured_at": datetime.now(UTC).isoformat(),
            "source_timestamp": None,
            "source_timestamp_status": "NOT_PROVIDED_BY_ACTIVE_MARKETS_ENDPOINT",
            "page": page,
            "limit": limit,
            "total_markets_count": payload.get("totalMarketsCount"),
            "markets": markets,
        }

    def get_orderbook(self, slug: str) -> dict[str, Any]:
        """Fetch and normalize an active YES CLOB book and its derived NO book."""
        self._require_enabled()
        if not isinstance(slug, str) or not _SLUG_RE.fullmatch(slug):
            raise ValueError("Invalid market slug")

        response = self._http.get(f"/markets/{slug}/orderbook")
        response.raise_for_status()
        raw = response.json()
        if not isinstance(raw, dict):
            raise ProviderResponseError("Unexpected orderbook response")

        yes_asks = self._normalize_levels(raw.get("asks"), expected_side="SELL", sort_desc=False)
        yes_bids = self._normalize_levels(raw.get("bids"), expected_side="BUY", sort_desc=True)

        # Limitless exposes one consolidated YES book. Its documented identity
        # gives NO asks = mirrored YES bids, with price 1 - YES bid.
        no_asks = sorted(
            (
                {"price": str(Decimal("1") - Decimal(level["price"])), "size": level["size"]}
                for level in yes_bids
            ),
            key=lambda level: Decimal(level["price"]),
        )
        no_bids = sorted(
            (
                {"price": str(Decimal("1") - Decimal(level["price"])), "size": level["size"]}
                for level in yes_asks
            ),
            key=lambda level: Decimal(level["price"]),
            reverse=True,
        )

        canonical_raw = json.dumps(raw, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        received_at = datetime.now(UTC).isoformat()
        return {
            "provider": "limitless",
            "market_slug": slug,
            "captured_at": received_at,
            "source_timestamp": None,
            "source_timestamp_status": "NOT_PROVIDED_BY_ORDERBOOK_ENDPOINT",
            "source_freshness": "UNKNOWN",
            "book_side": "YES",
            "yes_asks": yes_asks,
            "yes_bids": yes_bids,
            "no_asks": no_asks,
            "no_bids": no_bids,
            "midpoint": self._optional_decimal_string(raw.get("midpoint")),
            "adjusted_midpoint": self._optional_decimal_string(raw.get("adjustedMidpoint")),
            "last_trade_price": self._optional_decimal_string(raw.get("lastTradePrice")),
            "min_size_shares": self._optional_shares(raw.get("minSize")),
            "token_id": str(raw.get("tokenId") or ""),
            "raw_response_sha256": hashlib.sha256(canonical_raw.encode("utf-8")).hexdigest(),
            "raw_payload": raw,
            "read_only": True,
            "live_orders_enabled": False,
        }

    @staticmethod
    def _normalize_levels(
        levels: Any,
        *,
        expected_side: str,
        sort_desc: bool,
    ) -> list[dict[str, str]]:
        if not isinstance(levels, list):
            raise ProviderResponseError("Orderbook levels must be an array")
        normalized: list[dict[str, str]] = []
        for index, item in enumerate(levels):
            if not isinstance(item, dict):
                raise ProviderResponseError(f"Orderbook level {index} must be an object")
            side = str(item.get("side") or "").upper()
            if side != expected_side:
                raise ProviderResponseError(f"Orderbook level {index} has unexpected side")
            price = _decimal(item.get("price"), f"levels[{index}].price")
            raw_size = _decimal(item.get("size"), f"levels[{index}].size")
            if price <= 0 or price >= 1 or raw_size <= 0:
                raise ProviderResponseError("Orderbook prices and sizes must be positive and prices below one")
            normalized.append(
                {
                    "price": format(price.normalize(), "f"),
                    "size": format((raw_size / _RAW_SHARE_SCALE).normalize(), "f"),
                }
            )
        return sorted(normalized, key=lambda level: Decimal(level["price"]), reverse=sort_desc)

    @staticmethod
    def _optional_decimal_string(value: Any) -> str | None:
        if value is None:
            return None
        parsed = _decimal(value, "optional price")
        return format(parsed.normalize(), "f")

    @staticmethod
    def _optional_shares(value: Any) -> str | None:
        if value is None:
            return None
        parsed = _decimal(value, "minimum size") / _RAW_SHARE_SCALE
        return format(parsed.normalize(), "f")
