"""User-declared capital budget.

This is the source of capital inputs for planning and investment analysis.
OWNEX does not infer available money from payouts, bank accounts, wallets or
ledger entries. The user explicitly enters and updates these amounts.
"""
from __future__ import annotations

import json
import logging
import math
import os
from datetime import UTC, datetime
from pathlib import Path
from threading import RLock
from typing import Any

logger = logging.getLogger("ownex.capital.user_budget")
_LOCK = RLock()

_DEFAULTS: dict[str, Any] = {
    "available_capital_usd": 0.0,
    "investable_capital_usd": 0.0,
    "monthly_budget_usd": 0.0,
    "configured": False,
    "source": "user_declared",
    "updated_at": None,
}


def _budget_path() -> Path:
    override = os.getenv("OWNEX_CAPITAL_BUDGET_PATH")
    return Path(override).expanduser() if override else Path.home() / ".ownex" / "capital" / "user_budget.json"


def get_user_capital_budget() -> dict[str, Any]:
    """Return the last user-declared budget; never inspect account or payout data."""
    path = _budget_path()
    with _LOCK:
        if not path.exists():
            return dict(_DEFAULTS)
        try:
            stored = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(stored, dict):
                raise ValueError("budget payload must be an object")
            result = dict(_DEFAULTS)
            for key in ("available_capital_usd", "investable_capital_usd", "monthly_budget_usd"):
                value = float(stored.get(key, 0.0))
                if not math.isfinite(value) or value < 0:
                    raise ValueError(f"invalid {key}")
                result[key] = value
            result["configured"] = bool(stored.get("configured", True))
            result["source"] = "user_declared"
            result["updated_at"] = stored.get("updated_at")
            if result["investable_capital_usd"] > result["available_capital_usd"]:
                raise ValueError("investable capital exceeds available capital")
            return result
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            logger.exception("Unable to read user-declared capital budget")
            return dict(_DEFAULTS)


def save_user_capital_budget(
    *,
    available_capital_usd: float,
    investable_capital_usd: float,
    monthly_budget_usd: float,
) -> dict[str, Any]:
    """Persist values explicitly declared by the user."""
    values = {
        "available_capital_usd": float(available_capital_usd),
        "investable_capital_usd": float(investable_capital_usd),
        "monthly_budget_usd": float(monthly_budget_usd),
    }
    for key, value in values.items():
        if not math.isfinite(value) or value < 0:
            raise ValueError(f"{key} must be a finite non-negative number")
    if values["investable_capital_usd"] > values["available_capital_usd"]:
        raise ValueError("investable_capital_usd cannot exceed available_capital_usd")

    record: dict[str, Any] = {
        **values,
        "configured": True,
        "source": "user_declared",
        "updated_at": datetime.now(UTC).isoformat(),
    }
    path = _budget_path()
    with _LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(path.name + ".tmp")
        temporary.write_text(json.dumps(record, indent=2, sort_keys=True), encoding="utf-8")
        os.replace(temporary, path)
    return record
