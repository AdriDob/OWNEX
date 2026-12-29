"""Revenue Ledger — Follow complete lifecycle of earnings.

Maps the execution queue state machine to revenue states:
DISCOVERED → CLAIMED → CLAIM_CONFIRMED → WORK_STARTED → WORK_COMPLETED →
PAYMENT_REQUESTED → PAYMENT_CONFIRMED → EARNED → PAID → NET

This is the canonical revenue tracking for OWNEX, ensuring the Revenue Rule:
no feature enters the roadmap unless it increases vulnerability detection,
evidence quality, acceptance probability, or system learning.
"""

from __future__ import annotations

from datetime import UTC, datetime

from core.execution_queue.models import ExecState, ExecutionQueueStore
from cores.availability import compute_availability_score, evaluate_availability, is_available
from cores.opportunity.payment_evidence import (
    VERIFIED_EVIDENCE_KEYS,
    PaymentLifecycleState,
    has_verified_evidence,
    verify_payment_evidence,
)

# ── Revenue States (extended from ExecState) ────────────────────────────────

REVENUE_STATES = [
    "discovered",  # Opportunity discovered, no action yet
    "claimed",  # Executor has claimed the opportunity
    "confirmed_claim",  # Claim validated, ready to work
    "work_started",  # Execution has begun
    "work_completed",  # Execution finished, ready for verification
    "payment_requested",  # Payment being processed
    "payment_confirmed",  # Payment validated
    "earned",  # Earnings confirmed (verified)
    "paid",  # Payment received
    "net",  # Net earnings after fees/cuts
]

# Mapping from ExecState to Revenue State
EXEC_TO_REVENUE: dict[ExecState, str] = {
    ExecState.DISCOVERED: "discovered",
    ExecState.QUALIFIED: "claimed",
    ExecState.READY: "confirmed_claim",
    ExecState.EXECUTING: "work_started",
    ExecState.WAITING_HUMAN: "work_completed",
    ExecState.SUBMITTED: "payment_requested",
    ExecState.VERIFICATION: "payment_confirmed",
    ExecState.PAID: "earned",
    ExecState.REJECTED: "net",  # or "rejected" depending on policy
    ExecState.FAILED: "net",  # or "rejected" depending on policy
    ExecState.DEAD_LETTER: "net",
}

# Reverse mapping
REVENUE_TO_EXEC: dict[str, ExecState] = {v: k for k, v in EXEC_TO_REVENUE.items()}

# Terminal revenue states
TERMINAL_REVENUE: set[str] = {"net", "rejected"}  # depends on policy


# ── Revenue Ledger Store ────────────────────────────────────────────────────

# Financial amounts (advertised ≠ earned ≠ paid)

# Buckets are cumulative claims about money. Only ``paid`` requires
# external evidence; everything else is an estimate or a promise.
#
# V5.2: ``VERIFIED_EVIDENCE_KEYS`` and ``has_verified_evidence`` moved to
# ``cores.opportunity.payment_evidence`` (canonical home, shared with the
# method-specific verifiers). Re-exported here for backward compatibility.
AMOUNT_BUCKETS = ("advertised", "expected", "approved", "pending", "paid")

# Canonical payment lifecycle states (V5.2) — see
# ``cores.opportunity.payment_evidence.PaymentLifecycleState`` and
# docs/v5.2/PAYMENT_EVIDENCE.md. Bucket → lifecycle mapping:
#   advertised → advertised · expected/approved → awarded ·
#   pending → pending · paid (verified only) → paid_verified
BUCKET_TO_LIFECYCLE = {
    "advertised": PaymentLifecycleState.ADVERTISED.value,
    "expected": PaymentLifecycleState.AWARDED.value,
    "approved": PaymentLifecycleState.AWARDED.value,
    "pending": PaymentLifecycleState.PENDING.value,
    "paid": PaymentLifecycleState.PAID_VERIFIED.value,
}


class RevenueLedger:
    """Ledger that tracks revenue lifecycle per execution item."""

    def __init__(self, store: ExecutionQueueStore | None = None):
        self._store = store or ExecutionQueueStore()
        self._revenue_states: dict[str, str] = {}  # item_id -> revenue_state

    def _get_revenue_state(self, item_id: str) -> str:
        """Get current revenue state for an item."""
        # Try to get from store's history/state
        item = self._store.get(item_id)
        if not item:
            return "discovered"

        exec_state = ExecState(item["state"])
        return EXEC_TO_REVENUE.get(exec_state, "discovered")

    def _set_revenue_state(self, item_id: str, revenue_state: str) -> None:
        """Set revenue state for an item."""
        if revenue_state not in REVENUE_STATES:
            raise ValueError(f"Invalid revenue state: {revenue_state}")
        self._revenue_states[item_id] = revenue_state

    def add(self, item_id: str, payload: dict | None = None) -> dict:
        """Add new item to queue and initialize revenue tracking.

        Idempotent: re-adding an existing item_id returns the existing item
        unchanged — it must NOT wipe accumulated ``finance`` history (a paid
        entry erased by a replayed ``add`` would silently undercount
        verified income and corrupt auditability).
        """
        existing = self._store.get(item_id)
        if existing is not None:
            return existing
        # Add to execution queue
        exec_item = self._store.add(item_id, payload)

        # Initialize revenue state
        self._set_revenue_state(item_id, "discovered")

        return exec_item

    def transition(self, item_id: str, target_exec_state: ExecState) -> dict:
        """Transition execution queue item and update revenue state."""
        # Transition in execution queue
        exec_item = self._store.transition(item_id, target_exec_state.value)

        # Update revenue state
        old_revenue = self._get_revenue_state(item_id)
        new_revenue = EXEC_TO_REVENUE.get(target_exec_state, "discovered")

        # Only transition if revenue state changes (or apply business rules)
        if old_revenue != new_revenue:
            self._revenue_states[item_id] = new_revenue

            # Emit transition events for business logic
            # Could integrate with event system here

        return {
            "item_id": item_id,
            "exec_state": exec_item["state"],
            "revenue_state": self._get_revenue_state(item_id),
            "old_revenue_state": old_revenue,
            "new_revenue_state": new_revenue,
            "history": exec_item.get("history", []),
        }

    def get_revenue_state(self, item_id: str) -> dict:
        """Get current revenue state and execution state for an item."""
        exec_item = self._store.get(item_id)
        if not exec_item:
            return {"revenue_state": "discovered", "exec_state": None}

        return {
            "revenue_state": self._get_revenue_state(item_id),
            "exec_state": exec_item["state"],
            "history": exec_item.get("history", []),
            "payload": exec_item.get("payload", {}),
        }

    def pending_by_revenue(self, *revenue_states: str) -> list[str]:
        """Get items pending by revenue state."""
        items: list[str] = []
        for item_id in self._revenue_states:
            if self._revenue_states[item_id] in revenue_states:
                items.append(item_id)
        return items

    def get_earnings_summary(self) -> dict:
        """Get summary of earnings across all tracked items."""
        total_items = len(self._revenue_states)
        if total_items == 0:
            return {"total": 0, "by_state": {}}

        by_state: dict[str, int] = {}
        for _, revenue_state in self._revenue_states.items():
            by_state[revenue_state] = by_state.get(revenue_state, 0) + 1

        return {
            "total": total_items,
            "by_state": by_state,
            "terminal": sum(1 for s in self._revenue_states.values() if s in TERMINAL_REVENUE),
        }

    # ── Financial amounts ──────────────────────────────────────────────────

    def record_amount(
        self,
        item_id: str,
        bucket: str,
        amount: float,
        currency: str = "USD",
        fees: float = 0.0,
        payout_method: str | None = None,
        paid_at: str | None = None,
        evidence: dict | None = None,
    ) -> dict:
        """Record a money claim for an item.

        ``paid`` requires verifiable external evidence AND must pass the
        method-specific verifier in ``cores.opportunity.payment_evidence``
        (keyed by ``payout_method``; undeclared method → legacy structural
        check). Only a ``VERIFIED`` verdict persists the ``paid`` bucket
        (``payment_state = "paid_verified"`` — the single income-
        recognition point). A failed verdict records the claim in the
        ``pending`` bucket (``payment_state = "pending"``) with the
        verification reasons — it NEVER counts as income — and the result
        carries ``"error"`` so event-emitting callers (API, live_pipeline)
        stay silent.
        """
        if bucket not in AMOUNT_BUCKETS:
            return {"error": f"invalid bucket: {bucket}", "allowed": list(AMOUNT_BUCKETS)}
        if amount < 0:
            return {"error": "amount must be >= 0"}

        verification = None
        stored_bucket = bucket
        if bucket == "paid":
            if not has_verified_evidence(evidence):
                return {
                    "error": f"paid requires verifiable external evidence (one of: {sorted(VERIFIED_EVIDENCE_KEYS)})",
                    "bucket": bucket,
                }
            verification = verify_payment_evidence(payout_method, evidence, amount=float(amount), currency=currency)
            if verification.verified:
                payment_state = PaymentLifecycleState.PAID_VERIFIED.value
            else:
                # Claimed payment without passing verification → pending
                # estimate, never verified income.
                stored_bucket = "pending"
                payment_state = PaymentLifecycleState.PENDING.value
        else:
            payment_state = BUCKET_TO_LIFECYCLE[bucket]

        item = self._store.get(item_id)
        if item is None:
            item = self._store.add(item_id, {"source": "manual"})
        finance = item["payload"].setdefault("finance", {"entries": [], "latest": {}})
        entry = {
            "bucket": stored_bucket,
            "requested_bucket": bucket,
            "payment_state": payment_state,
            "amount": float(amount),
            "currency": currency,
            "fees": float(fees),
            "net": float(amount) - float(fees),
            "payout_method": payout_method,
            "paid_at": paid_at,
            "evidence": evidence,
            "verification": verification.to_dict() if verification else None,
            "recorded_at": datetime.now(UTC).isoformat(),
        }
        finance["entries"].append(entry)
        finance["latest"][stored_bucket] = entry
        self._store.update_payload(item_id, finance=finance)
        result = {"item_id": item_id, "entry": entry}
        if bucket == "paid" and verification is not None and not verification.verified:
            result["error"] = (
                f"paid evidence failed verification ({verification.verdict.value} "
                f"for method '{verification.method}'): {'; '.join(verification.reasons)} "
                "— recorded as pending, not income"
            )
            result["recorded_as"] = "pending"
            result["verification"] = verification.to_dict()
        return result

    def get_financial_summary(self) -> dict:
        """Totals per bucket. ``paid`` is the only verified-income number.

        Defense in depth: a ``paid`` latest-entry WITHOUT evidence is not
        verified income — ``record_amount`` already refuses to write one,
        but payloads can also be injected via ``update_payload`` or a
        hand-edited store file. ``paid_refs`` exposes per-item paid
        references so the orchestrator can dedupe trail-vs-ledger
        double counting of the same payout.
        """
        totals: dict[str, dict[str, float]] = {b: {} for b in AMOUNT_BUCKETS}
        counts: dict[str, int] = {b: 0 for b in AMOUNT_BUCKETS}
        paid_refs: list[dict] = []
        for item_id in self._store._items:
            finance = (self._store._items[item_id].get("payload") or {}).get("finance") or {}
            for bucket, entry in (finance.get("latest") or {}).items():
                if bucket not in AMOUNT_BUCKETS:
                    continue
                if bucket == "paid" and not (
                    has_verified_evidence(entry.get("evidence")) or entry.get("payment_state") == PaymentLifecycleState.PAID_VERIFIED.value
                ):
                    # Paid claims without verifiable evidence are not
                    # verified income — record_amount refuses to write them,
                    # but payloads can also be injected via update_payload
                    # or a hand-edited store file. V5.2: entries that passed
                    # a method-specific verifier carry payment_state
                    # "paid_verified" (e.g. a platform payout_ref that is not
                    # in VERIFIED_EVIDENCE_KEYS).
                    continue
                cur = entry.get("currency", "USD")
                totals[bucket][cur] = totals[bucket].get(cur, 0.0) + float(entry.get("amount", 0.0))
                counts[bucket] += 1
                if bucket == "paid":
                    paid_refs.append(
                        {
                            "item_id": item_id,
                            "amount": float(entry.get("amount", 0.0)),
                            "currency": cur,
                        }
                    )
        paid_by_currency = totals["paid"]
        return {
            "verified_income": paid_by_currency,  # only bucket backed by evidence
            "verified_income_total_usd": paid_by_currency.get("USD", 0.0),
            "by_bucket": totals,
            "counts": counts,
            "paid_refs": paid_refs,
            "note": "advertised/expected/approved/pending are estimates, not income",
        }


# Singleton instance — LAZY. ``ExecutionQueueStore`` resolves its path from
# OWNEX_DATA_DIR at construction time; constructing eagerly at import froze
# the store to whatever env existed during collection (api.main pins
# ~/.ownex), letting writes escape test isolation and hit real user files.
# The proxy defers construction to first use, when the env is final.
class _LazyRevenueLedger:
    _instance: RevenueLedger | None = None

    def _get(self) -> RevenueLedger:
        if self._instance is None:
            self._instance = RevenueLedger()
        return self._instance

    @property
    def _store(self) -> ExecutionQueueStore:
        """Expose the backing store as a real descriptor for test isolation.

        The proxy's generic ``__getattr__`` is sufficient for ordinary method
        delegation, but monkeypatch/introspection callers need ``_store`` to
        exist on the proxy type before they can replace and restore it.
        Keep writes delegated through ``__setattr__`` below.
        """
        return self._get()._store

    def __getattr__(self, name: str):
        return getattr(self._get(), name)

    def __setattr__(self, name: str, value) -> None:
        if name == "_instance":
            object.__setattr__(self, name, value)
        else:
            setattr(self._get(), name, value)

    def __delattr__(self, name: str) -> None:
        if name == "_instance":
            object.__delattr__(self, name)
        else:
            delattr(self._get(), name)


revenue_ledger = _LazyRevenueLedger()


# Convenience functions
def add_opportunity(item_id: str, payload: dict | None = None) -> dict:
    """Add new opportunity to ledger."""
    return revenue_ledger.add(item_id, payload)


def transition_revenue(item_id: str, target_exec_state: ExecState) -> dict:
    """Transition revenue ledger for an item."""
    return revenue_ledger.transition(item_id, target_exec_state)


def get_revenue_state(item_id: str) -> dict:
    """Get revenue state for an item."""
    return revenue_ledger.get_revenue_state(item_id)


def get_earnings_summary() -> dict:
    """Get earnings summary."""
    return revenue_ledger.get_earnings_summary()


def record_amount(item_id: str, bucket: str, amount: float, **kwargs) -> dict:
    """Record a money claim (advertised/expected/approved/pending/paid)."""
    return revenue_ledger.record_amount(item_id, bucket, amount, **kwargs)


def get_financial_summary() -> dict:
    """Bucketed money totals; only ``paid`` is verified income."""
    return revenue_ledger.get_financial_summary()


# Export all public symbols
__all__ = [
    "AMOUNT_BUCKETS",
    "BUCKET_TO_LIFECYCLE",
    "VERIFIED_EVIDENCE_KEYS",
    "has_verified_evidence",
    "REVENUE_STATES",
    "EXEC_TO_REVENUE",
    "REVENUE_TO_EXEC",
    "TERMINAL_REVENUE",
    "RevenueLedger",
    "revenue_ledger",
    "add_opportunity",
    "transition_revenue",
    "get_revenue_state",
    "get_earnings_summary",
    "record_amount",
    "get_financial_summary",
    "compute_availability_score",  # reuse from availability
    "evaluate_availability",
    "is_available",
]
