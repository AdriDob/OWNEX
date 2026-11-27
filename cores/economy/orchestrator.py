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
from dataclasses import asdict
from typing import Any

logger = logging.getLogger("ownex.economy.orchestrator")


def _income_side() -> dict[str, Any]:
    """Verified income + pipeline states from ledger and trails."""
    income: dict[str, Any] = {"verified_income": {}, "trails_by_state": {}}
    try:
        from cores.opportunity.revenue_ledger import get_financial_summary

        income["financial"] = get_financial_summary()
        income["verified_income"] = get_financial_summary().get("verified_income", {})
    except Exception as exc:
        logger.warning("revenue ledger unavailable: %s", exc)
        income["financial"] = {"error": str(exc)}

    try:
        from core.opportunity.payment_trail import PaymentState, get_all_trails

        by_state: dict[str, int] = {}
        paid_by_currency: dict[str, float] = {}
        paid_trails: list[dict[str, Any]] = []
        withdrawn_usd = 0.0
        for trail in get_all_trails():
            state = trail.status.value if trail.status else "pending"
            by_state[state] = by_state.get(state, 0) + 1
            if trail.status == PaymentState.PAID and trail.payment_verified:
                amount = float(trail.reward_confirmed or trail.reward_announced or 0.0)
                cur = (trail.currency or "USD").upper()
                paid_by_currency[cur] = paid_by_currency.get(cur, 0.0) + amount
                paid_trails.append({"id": trail.opportunity_id, "amount": amount, "currency": cur})
            elif trail.status == PaymentState.WITHDRAWN and trail.withdrawal_confirmed:
                withdrawn_usd += float(trail.reward_confirmed or trail.reward_announced or 0.0)
        income["trails_by_state"] = by_state
        income["paid_verified"] = paid_by_currency
        income["paid_verified_usd"] = paid_by_currency.get("USD", 0.0)
        income["paid_trails"] = paid_trails
        income["withdrawn_confirmed_usd"] = withdrawn_usd
    except Exception as exc:
        logger.warning("payment trails unavailable: %s", exc)
        income["trails_by_state"] = {"error": str(exc)}
    return income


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


def capital_available(income: dict[str, Any] | None = None) -> dict[str, float]:
    """Deployable capital per currency — evidence-backed only.

    Conservative rule: ``paid`` ledger bucket (evidence required, enforced
    again at summary time) + PAID-verified trails. Withdrawn-but-not-
    reconciled funds are reported separately, never summed into deployable
    capital.

    Double-count guard: when the same payout is recorded in BOTH the
    Revenue Ledger (``paid_refs`` item_id) and a PaymentTrail
    (``paid_trails`` id == opportunity_id) under the same currency, the
    trail contribution is skipped — the ledger entry already counted it.
    Matching is by identity, not amount: one opportunity_id maps to one
    payout, so divergent amounts under the same id still count once
    (undercounting capital is the safe direction).
    """
    income = income if income is not None else _income_side()
    available: dict[str, float] = {}
    fin = income.get("financial") or {}
    for cur, amount in (fin.get("verified_income") or {}).items():
        available[cur] = available.get(cur, 0.0) + float(amount)

    paid_trails = income.get("paid_trails")
    if paid_trails is not None:
        # Per-trail verified payments with currency + dedupe refs. Ids are
        # normalized: the ledger convention prefixes live-pipeline items with
        # "live:" while PaymentTrail ids come from register_trail callers —
        # the SAME real-world payout must dedupe across both conventions.
        ledger_refs = {
            (_norm_payout_id(str(r.get("item_id"))), str(r.get("currency") or "USD").upper())
            for r in (fin.get("paid_refs") or [])
        }
        for trail in paid_trails:
            cur = str(trail.get("currency") or "USD").upper()
            if (_norm_payout_id(str(trail.get("id"))), cur) in ledger_refs:
                continue
            amount = float(trail.get("amount") or 0.0)
            if amount > 0:
                available[cur] = available.get(cur, 0.0) + amount
    else:
        # Legacy/synthetic income dicts without per-trail detail.
        usd = float(income.get("paid_verified_usd") or 0.0)
        if usd > 0:
            available["USD"] = available.get("USD", 0.0) + usd
    return {k: round(v, 2) for k, v in available.items() if v > 0}


def propose_allocation(
    income: dict[str, Any] | None = None,
    reserve_pct: float = 0.20,
    targets: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Rule-based capital allocation PROPOSAL. Never executes.

    ``targets`` maps strategy/asset labels to target weights (must sum
    <= 1.0); defaults to a single "hold" bucket. The remainder after
    ``reserve_pct`` is the investable pool. Output is a proposal for
    human approval — V3 §12 forbids automatic capital movement.
    """
    income = income if income is not None else _income_side()
    available = capital_available(income)
    investable = {cur: round(amt * (1.0 - reserve_pct), 2) for cur, amt in available.items()}

    weights = targets or {"hold_cash": 1.0}
    total_weight = sum(weights.values())
    if total_weight <= 0:
        return {"error": "targets weights must sum > 0", "proposal": None}

    proposal: dict[str, Any] = {}
    for cur, amount in investable.items():
        proposal[cur] = {
            label: round(amount * (w / total_weight), 2) for label, w in weights.items()
        }

    return {
        "status": "proposal_only_requires_human_approval",
        "capital_available": available,
        "reserve_pct": reserve_pct,
        "investable": investable,
        "allocation": proposal,
        "note": (
            "Only evidence-backed paid income is deployable; advertised "
            "rewards and pending payments are excluded by construction."
        ),
    }


def publish_capital_event(income: dict[str, Any] | None = None) -> dict[str, Any]:
    """Emit ``CAPITAL_AVAILABLE`` for each currency with verified paid
    income. Explicit call only — snapshots never auto-emit events
    (V4 §6: events are contracts, not side effects of reads)."""
    from cores.economy import events as ev

    income = income if income is not None else _income_side()
    available = capital_available(income)
    # Dedupe against the LATEST CAPITAL_AVAILABLE per currency, not against
    # every historical idempotency key: capital moving A→B→A must re-emit for
    # the return to A (the stale key for A would otherwise suppress it),
    # while an unchanged amount must not emit duplicates.
    latest_by_currency: dict[str, float] = {}
    for e in ev.get_events(event_type="CAPITAL_AVAILABLE"):
        cur = str(e.payload.get("currency") or "").upper()
        if cur and cur not in latest_by_currency:
            latest_by_currency[cur] = float(e.payload.get("amount") or 0.0)
    emitted = []
    deduplicated = 0
    for cur, amount in available.items():
        if latest_by_currency.get(cur.upper()) == amount:
            deduplicated += 1
            continue
        emitted.append(
            asdict(
                ev.emit_capital_available(
                    amount,
                    cur,
                    evidence={"source": "economic_orchestrator", "verified_only": True},
                    idempotency_key=f"capital_available:{cur}:{amount}",
                )
            )
        )
    return {"emitted": len(emitted), "deduplicated": deduplicated, "events": emitted}


def economic_snapshot() -> dict[str, Any]:
    """Unified Command Center feed: income + investment + capital."""
    income = _income_side()
    investment = _investment_side()
    return {
        "income": income,
        "investment": investment,
        "capital": {
            "available": capital_available(income),
            "withdrawn_confirmed_usd": income.get("withdrawn_confirmed_usd", 0.0),
        },
        "allocation_proposal": propose_allocation(income),
    }
