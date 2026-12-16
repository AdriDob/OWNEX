"""Unified patrimony read-model — one screen across every connected source.

Composes the existing normalized connection data (``financial_normalizer``)
and the classified transaction view (``portfolio_view``) into a single
patrimony payload:

- totals per currency (never mixed),
- USD/ARS equivalents with explicit rate source + timestamp,
- distribution by platform and asset type,
- available (cash) vs committed (positions) capital,
- historical evolution (append-only points, last 90),
- inter-account movements detected across providers,
- unreconciled differences (unknown transactions, stale providers).

Hard rules:
- No FX rate is invented: ARS→USD comes from dolarapi.com with its timestamp;
  USD/USDC/USDT are flagged as stablecoin-peg assumptions, not quotes.
- Internal transfers are surfaced with evidence and are never counted as
  income (``portfolio_view.income_candidates`` already excludes transfers).
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from cores.connections import financial_normalizer, portfolio_view
from cores.env.config import get_config

logger = logging.getLogger("ownex.connections.patrimony")

HISTORY_FILE = "patrimony_history.jsonl"
HISTORY_LIMIT = 90
TRANSFER_WINDOW = timedelta(hours=72)
TRANSFER_TOLERANCE = 0.01  # 1%
STALE_AFTER = timedelta(hours=24)
STABLECOINS = {"USD", "USDC", "USDT", "DAI", "BUSD"}


def _history_path() -> Path:
    return get_config().data_dir / "connections" / HISTORY_FILE


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _num(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def get_fx_snapshot() -> dict[str, Any]:
    """USD→ARS reference with source + timestamp. Never raises."""
    from cores.intel.finance import DOLAR_API_URL, _get_dolares

    quotes: dict[str, Any] = {}
    errors: list[str] = []
    try:
        rates = _get_dolares()
    except Exception as exc:  # network/DNS/parse — degrade honestly
        rates = []
        errors.append(f"dolarapi: {exc}")

    for rate in rates:
        name = str(getattr(rate, "nombre", "") or "").lower()
        if name not in ("blue", "oficial", "bolsa", "tarjeta"):
            continue
        value = getattr(rate, "venta", None) or getattr(rate, "promedio", None)
        if not value:
            continue
        quotes[name] = {
            "pair": "USD/ARS",
            "rate": float(value),
            "buy": getattr(rate, "compra", None),
            "source": DOLAR_API_URL,
            "fetched_at": getattr(rate, "last_updated", None) or _now(),
        }

    return {
        "base": "USD",
        "quotes": quotes,
        "preferred": "blue" if "blue" in quotes else next(iter(quotes), None),
        "assumptions": {
            "stablecoins": {
                "currencies": sorted(STABLECOINS - {"USD"}),
                "assumption": "1:1 USD peg (not a live quote)",
                "source": "none",
            }
        },
        "errors": errors,
        "generated_at": _now(),
    }


def _usd_equivalent(totals: dict[str, float], fx: dict[str, Any]) -> dict[str, Any]:
    """Convert per-currency totals to USD only where a real rate exists."""
    preferred = fx.get("preferred")
    quote = (fx.get("quotes") or {}).get(preferred) or {}
    ars_rate = _num(quote.get("rate"))

    converted: dict[str, float] = {}
    unconverted: dict[str, float] = {}
    for currency, amount in totals.items():
        cur = currency.upper()
        if cur in STABLECOINS:
            converted[cur] = amount
        elif cur == "ARS" and ars_rate > 0:
            converted[cur] = round(amount / ars_rate, 2)
        else:
            unconverted[cur] = amount

    return {
        "total_usd": round(sum(converted.values()), 2),
        "by_currency": converted,
        "unconverted": unconverted,
        "fx": {
            "pair": quote.get("pair"),
            "rate": ars_rate or None,
            "source": quote.get("source"),
            "fetched_at": quote.get("fetched_at"),
            "kind": preferred,
        },
    }


def _positions_value_by_currency(positions: list[dict[str, Any]]) -> dict[str, float]:
    totals: dict[str, float] = {}
    for pos in positions:
        value = _num(pos.get("value"))
        if not value:
            value = _num(pos.get("quantity")) * _num(pos.get("current_price"))
        currency = str(pos.get("currency") or "UNKNOWN").upper()
        totals[currency] = totals.get(currency, 0.0) + value
    return {k: round(v, 8) for k, v in totals.items() if v}


def _distribution_by_platform(providers: dict[str, Any], positions: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    by_platform: dict[str, dict[str, Any]] = {
        provider: {
            "cash_by_currency": dict(data.get("cash_by_currency") or {}),
            "positions_value_by_currency": {},
            "position_count": int(data.get("position_count") or 0),
            "normalized_at": data.get("normalized_at"),
        }
        for provider, data in providers.items()
    }
    for pos in positions:
        provider = str(pos.get("provider") or "unknown")
        entry = by_platform.setdefault(
            provider,
            {"cash_by_currency": {}, "positions_value_by_currency": {}, "position_count": 0, "normalized_at": None},
        )
        value = _num(pos.get("value")) or _num(pos.get("quantity")) * _num(pos.get("current_price"))
        currency = str(pos.get("currency") or "UNKNOWN").upper()
        bucket = entry["positions_value_by_currency"]
        bucket[currency] = round(bucket.get(currency, 0.0) + value, 8)
    return by_platform


def _distribution_by_asset(positions: list[dict[str, Any]]) -> dict[str, dict[str, float]]:
    by_asset: dict[str, dict[str, float]] = {}
    for pos in positions:
        asset = str(pos.get("asset_type") or "unknown")
        currency = str(pos.get("currency") or "UNKNOWN").upper()
        value = _num(pos.get("value")) or _num(pos.get("quantity")) * _num(pos.get("current_price"))
        bucket = by_asset.setdefault(asset, {})
        bucket[currency] = round(bucket.get(currency, 0.0) + value, 8)
    return by_asset


def _parse_ts(raw: Any) -> datetime | None:
    text = str(raw or "").strip()
    if not text:
        return None
    if text.isdigit():  # epoch seconds from Polymarket activity
        try:
            return datetime.fromtimestamp(int(text), tz=UTC)
        except (OverflowError, OSError, ValueError):
            return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def detect_internal_transfers(transactions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Cross-provider transfers of equal size/currency within 72h.

    Reported as evidence with ``counted_as_income: false``. Never alters
    balances: these are movements between the user's own accounts.
    """
    transfers = [t for t in transactions if t.get("kind") == "transfer"]
    pairs: list[dict[str, Any]] = []
    used: set[int] = set()
    for i, left in enumerate(transfers):
        if i in used:
            continue
        left_amount = abs(_num(left.get("total")))
        left_ts = _parse_ts(left.get("executed_at"))
        if left_amount <= 0:
            continue
        for j in range(i + 1, len(transfers)):
            if j in used:
                continue
            right = transfers[j]
            if right.get("provider") == left.get("provider"):
                continue
            if str(right.get("currency") or "").upper() != str(left.get("currency") or "").upper():
                continue
            right_amount = abs(_num(right.get("total")))
            if right_amount <= 0:
                continue
            tolerance = max(TRANSFER_TOLERANCE * max(left_amount, right_amount), 1.0)
            if abs(left_amount - right_amount) > tolerance:
                continue
            right_ts = _parse_ts(right.get("executed_at"))
            if left_ts and right_ts and abs(left_ts - right_ts) > TRANSFER_WINDOW:
                continue
            used.update({i, j})
            pairs.append(
                {
                    "currency": str(left.get("currency") or "").upper(),
                    "amount": round(left_amount, 8),
                    "from_provider": left.get("provider"),
                    "to_provider": right.get("provider"),
                    "from_at": left.get("executed_at"),
                    "to_at": right.get("executed_at"),
                    "counted_as_income": False,
                    "basis": "same amount+currency across providers within 72h",
                }
            )
            break
    return pairs


def _unreconciled(transactions: list[dict[str, Any]], providers: dict[str, Any], now: datetime) -> dict[str, Any]:
    unknown = [t for t in transactions if t.get("kind") == "unknown"]
    unknown_value: dict[str, float] = {}
    for tx in unknown:
        currency = str(tx.get("currency") or "UNKNOWN").upper()
        unknown_value[currency] = round(unknown_value.get(currency, 0.0) + abs(_num(tx.get("total"))), 8)

    stale: list[str] = []
    for provider, data in providers.items():
        stamp = _parse_ts(data.get("normalized_at"))
        if stamp is None or (now - stamp) > STALE_AFTER:
            stale.append(provider)

    return {
        "unknown_transactions": len(unknown),
        "unknown_value_by_currency": unknown_value,
        "stale_providers": sorted(stale),
        "stale_after_hours": int(STALE_AFTER.total_seconds() // 3600),
    }


def _append_history(point: dict[str, Any]) -> None:
    path = _history_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as handle:
        handle.write(json.dumps(point, default=str) + "\n")


def history(limit: int = HISTORY_LIMIT) -> list[dict[str, Any]]:
    path = _history_path()
    if not path.exists():
        return []
    points: list[dict[str, Any]] = []
    try:
        for line in path.read_text().splitlines():
            if line.strip():
                points.append(json.loads(line))
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning("Patrimony history unreadable: %s", exc)
        return []
    return points[-max(1, min(limit, HISTORY_LIMIT)) :]


def build_patrimony(*, record: bool = True) -> dict[str, Any]:
    """Compose the unified patrimony payload. Always returns a dict."""
    errors: list[str] = []
    try:
        consolidated = financial_normalizer.consolidated_portfolio()
        providers = consolidated.get("providers") or {}
        cash_by_currency = dict(consolidated.get("cash_by_currency") or {})
    except Exception as exc:
        providers, cash_by_currency = {}, {}
        errors.append(f"consolidated_portfolio: {exc}")

    try:
        positions = portfolio_view.external_positions()
    except Exception as exc:
        positions = []
        errors.append(f"positions: {exc}")

    try:
        transactions = portfolio_view.external_transactions(limit=500)
    except Exception as exc:
        transactions = []
        errors.append(f"transactions: {exc}")

    committed_by_currency = _positions_value_by_currency(positions)
    totals: dict[str, float] = {}
    for bucket in (cash_by_currency, committed_by_currency):
        for currency, amount in bucket.items():
            totals[currency] = round(totals.get(currency, 0.0) + _num(amount), 8)

    fx = get_fx_snapshot()
    usd_equiv = _usd_equivalent(totals, fx)
    internal = detect_internal_transfers(transactions)
    now = datetime.now(UTC)

    payload: dict[str, Any] = {
        "totals_by_currency": totals,
        "available_capital": cash_by_currency,
        "committed_capital": committed_by_currency,
        "usd_equivalent": usd_equiv,
        "distribution": {
            "by_platform": _distribution_by_platform(providers, positions),
            "by_asset_type": _distribution_by_asset(positions),
            "by_currency": totals,
        },
        "internal_transfers": internal,
        "unreconciled": _unreconciled(transactions, providers, now),
        "provider_count": len(providers),
        "position_count": len(positions),
        "provenance": {
            "balances": "normalized connection snapshots",
            "fx": fx.get("preferred"),
            "fx_source": (fx.get("quotes") or {}).get(fx.get("preferred") or "", {}).get("source"),
        },
        "errors": errors,
        "generated_at": now.isoformat(),
    }

    if record and totals:
        _append_history(
            {
                "ts": payload["generated_at"],
                "totals_by_currency": totals,
                "usd_equivalent": usd_equiv.get("total_usd"),
                "provider_count": payload["provider_count"],
            }
        )

    payload["history"] = history()
    return payload
