"""Economic Orchestrator — unified income + investment snapshot (V3 §12).

Integrates the two engines without mixing their states:

- **Income side**: ``RevenueLedger`` buckets (only ``paid`` is verified
  income) + ``PaymentTrail`` states (PAID requires hash+verification,
  WITHDRAWN requires confirmed destination arrival).
- **Investment side**: ``InvestmentManager`` snapshot/metrics/risk —
  lazily imported so the orchestrator works even if investment modules
  are unavailable.

Hard rules (V3 §10/§12):
- Advertised/expected/pending rewards are NEVER deployable capital.
- Only evidence-backed paid money counts as ``capital_available``.
- ``propose_allocation`` returns a proposal only — it never calls
  ``deploy`` or moves money. Real execution requires human approval.
"""

from __future__ import annotations

import logging
import math
from dataclasses import asdict
from typing import Any

logger = logging.getLogger("ownex.economy.orchestrator")

from cores.economy.manual_finances import get_manual_finances


def _income_side() -> dict[str, Any]:
    """Personal receipt tracking is intentionally not part of financial planning."""
    return {
        "tracking_enabled": False,
        "capital_linked": False,
        "note": "OWNEX does not check whether money reached a bank or wallet. Manage receipts separately.",
    }


def _investment_side() -> dict[str, Any]:
    """InvestmentManager snapshot — optional, degrades gracefully."""
    try:
        from core.investment.manager import InvestmentManager

        mgr = InvestmentManager()
        return {
            "available": True,
            "status": mgr.get_status(),
            "metrics": mgr.get_metrics(),
            "snapshot": mgr.snapshot(),
            "risk": mgr.risk_report(),
            "paused": mgr.is_paused,
        }
    except Exception as exc:
        logger.warning("investment manager unavailable: %s", exc)
        return {"available": False, "error": str(exc)}


def _norm_payout_id(item_id: str) -> str:
    """Normalize payout identifiers across ledger/trail conventions.

    ``live_pipeline`` records ledger items as ``live:<opportunity_key>``
    while PaymentTrail ids are the bare opportunity id — strip the known
    pipeline prefix so both refer to the same payout.
    """
    return item_id[5:] if item_id.startswith("live:") else item_id


def capital_available(manual_finances: dict[str, Any] | None = None) -> dict[str, float]:
    """Capital explicitly declared by the user; never inferred from income or receipts."""
    declared = manual_finances if manual_finances is not None else get_manual_finances()
    amounts = declared.get("available_to_invest") or {}
    if not isinstance(amounts, dict):
        return {}

    available: dict[str, float] = {}
    for raw_currency, raw_amount in amounts.items():
        currency = str(raw_currency).strip().upper()
        try:
            amount = float(raw_amount)
        except (TypeError, ValueError):
            continue
        if currency and math.isfinite(amount) and amount > 0:
            available[currency] = round(amount, 2)
    return available


def propose_allocation(
    manual_finances: dict[str, Any] | None = None,
    reserve_pct: float = 0.20,
    targets: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Build an allocation proposal from the user's declared investable capital.

    This function is advisory only. It never submits orders or moves money.
    """
    declared = manual_finances if manual_finances is not None else get_manual_finances()
    if not math.isfinite(reserve_pct) or not 0 <= reserve_pct <= 1:
        return {"error": "reserve_pct must be between 0 and 1", "proposal": None}

    available = capital_available(declared)
    investable = {cur: round(amount * (1.0 - reserve_pct), 2) for cur, amount in available.items()}
    weights = targets or {"hold_cash": 1.0}
    if not weights or any(not math.isfinite(float(weight)) or float(weight) < 0 for weight in weights.values()):
        return {"error": "target weights must be finite and non-negative", "proposal": None}
    total_weight = sum(float(weight) for weight in weights.values())
    if total_weight <= 0:
        return {"error": "targets weights must sum > 0", "proposal": None}

    allocation = {
        currency: {
            label: round(amount * (float(weight) / total_weight), 2)
            for label, weight in weights.items()
        }
        for currency, amount in investable.items()
    }

    return {
        "status": "proposal_only_requires_human_approval",
        "source": "user_declared",
        "budget": declared.get("budget", {}),
        "budget_period": declared.get("budget_period", "monthly"),
        "capital_available": available,
        "reserve_pct": reserve_pct,
        "investable": investable,
        "allocation": allocation,
        "note": "Uses only amounts you explicitly declared. OWNEX does not verify receipts or read bank/wallet balances.",
    }


def publish_capital_event(income: dict[str, Any] | None = None) -> dict[str, Any]:
    """Legacy compatibility shim: payout records no longer publish user capital."""
    return {
        "emitted": 0,
        "deduplicated": 0,
        "events": [],
        "disabled": True,
        "reason": "Personal capital is entered by the user; payout and receipt records are not capital inputs.",
    }


def economic_snapshot() -> dict[str, Any]:
    """Unified finance snapshot, driven by user-declared budget and investable capital."""
    manual = get_manual_finances()
    investment = _investment_side()
    available = capital_available(manual)
    return {
        "income": _income_side(),
        "financial_input": manual,
        "investment": investment,
        "capital": {
            "available": available,
            "source": "user_declared",
        },
        "allocation_proposal": propose_allocation(manual),
    }
