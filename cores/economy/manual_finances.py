"""User-declared budget and investable capital.

OWNEX does not inspect bank/wallet receipts or infer personal capital from
bounty payouts. Financial planning consumes only values explicitly entered
by the user through this store/API.
"""
from __future__ import annotations

import contextlib
import json
import math
import os
import re
import threading
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_LOCK = threading.RLock()
_PERIODS = {"weekly", "monthly", "yearly"}
_CURRENCY_RE = re.compile(r"^[A-Z0-9]{2,10}$")


class ManualFinanceStoreError(RuntimeError):
    """Raised when manually declared financial data cannot be read or saved."""


def _store_path() -> Path:
    base = os.environ.get("OWNEX_DATA_DIR")
    root = Path(base) if base else Path.home() / ".ownex"
    return root / "manual_finances.json"


def _default_state() -> dict[str, Any]:
    return {
        "budget": {},
        "budget_period": "monthly",
        "available_to_invest": {},
        "source": "user_declared",
        "updated_at": None,
    }


def _normalize_amounts(values: Mapping[str, Any], field_name: str) -> dict[str, float]:
    if not isinstance(values, Mapping):
        raise ValueError(f"{field_name} must be a currency-to-amount mapping")

    normalized: dict[str, float] = {}
    for raw_currency, raw_amount in values.items():
        currency = str(raw_currency).strip().upper()
        if not _CURRENCY_RE.fullmatch(currency):
            raise ValueError(f"Invalid currency or asset code in {field_name}: {raw_currency!r}")
        if isinstance(raw_amount, bool):
            raise ValueError(f"{field_name}.{currency} must be a finite non-negative number")
        try:
            amount = float(raw_amount)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{field_name}.{currency} must be a finite non-negative number") from exc
        if not math.isfinite(amount) or amount < 0:
            raise ValueError(f"{field_name}.{currency} must be a finite non-negative number")
        normalized[currency] = round(amount, 8)

    return dict(sorted(normalized.items()))


def get_manual_finances() -> dict[str, Any]:
    """Return the user's current manually declared budget and investable capital."""
    with _LOCK:
        path = _store_path()
        if not path.exists():
            return _default_state()
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ManualFinanceStoreError(f"Could not read manual finance data: {exc}") from exc
        if not isinstance(loaded, dict):
            raise ManualFinanceStoreError("Manual finance data must be a JSON object")

        state = _default_state()
        state.update(loaded)
        try:
            state["budget"] = _normalize_amounts(state.get("budget", {}), "budget")
            state["available_to_invest"] = _normalize_amounts(
                state.get("available_to_invest", {}), "available_to_invest"
            )
        except ValueError as exc:
            raise ManualFinanceStoreError(f"Stored manual finance data is invalid: {exc}") from exc
        if state.get("budget_period") not in _PERIODS:
            raise ManualFinanceStoreError("Stored budget_period is invalid")
        return state


def set_manual_finances(
    *,
    budget: Mapping[str, Any],
    budget_period: str,
    available_to_invest: Mapping[str, Any],
) -> dict[str, Any]:
    """Replace the declared profile. No bank, wallet or payout sources are queried."""
    if budget_period not in _PERIODS:
        raise ValueError(f"budget_period must be one of: {', '.join(sorted(_PERIODS))}")

    state = {
        "budget": _normalize_amounts(budget, "budget"),
        "budget_period": budget_period,
        "available_to_invest": _normalize_amounts(available_to_invest, "available_to_invest"),
        "source": "user_declared",
        "updated_at": datetime.now(UTC).isoformat(),
    }

    with _LOCK:
        path = _store_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        try:
            tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, path)
        except OSError as exc:
            with contextlib.suppress(OSError):
                tmp.unlink(missing_ok=True)
            raise ManualFinanceStoreError(f"Could not persist manual finance data: {exc}") from exc

    return state
