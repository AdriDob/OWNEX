"""Economic circuit integrity — bypass closure, idempotency, reconciliation.

V5.1 hardening tests for the money circuit:

- ``RevenueLedger.record_amount("paid")`` without evidence is refused and
  can never become ``capital_available`` — even if a paid entry is
  injected around the API (``update_payload`` / hand-edited store).
- The full trail → PAID → reconcile → events flow emits exactly one
  ``PAYMENT_CONFIRMED`` and one ``CAPITAL_AVAILABLE``.
- Replays (re-recorded payments, re-verified hashes, repeated publishes,
  duplicate ledger entries) never double-count capital.
- The same payout recorded in BOTH the ledger and a PaymentTrail under
  the same opportunity id counts once.
- Event-store failures never break or roll back the trail transition.
"""

from __future__ import annotations

import pytest

from core.execution_queue.models import ExecutionQueueStore
from core.opportunity import payment_trail as pt
from core.opportunity.payment_trail import (
    OpportunityTrail,
    PaymentState,
    register_trail,
)
from cores.economy import events as ev
from cores.economy import orchestrator as orch
from cores.opportunity import revenue_ledger as rl


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    """All stores pointed at tmp — never touch real data dirs."""
    monkeypatch.setenv("OWNEX_DATA_DIR", str(tmp_path))
    ev._events.clear()
    ev._loaded = False
    pt._trail_store.clear()
    pt._store_loaded = False

    shared_store = ExecutionQueueStore(tmp_path / "execution_queue.json")
    monkeypatch.setattr(rl.revenue_ledger, "_store", shared_store)
    original_ledger = rl.RevenueLedger
    monkeypatch.setattr(rl, "RevenueLedger", lambda *a, **k: original_ledger(shared_store))

    yield tmp_path
    ev._events.clear()
    ev._loaded = False
    pt._trail_store.clear()
    pt._store_loaded = False


def _paid_trail(opportunity_id: str, amount: float = 80.0, currency: str = "usd") -> OpportunityTrail:
    trail = OpportunityTrail(
        opportunity_id=opportunity_id,
        name="Integrity test bounty",
        platform="agent_bounties",
        reward_announced=amount,
        status=PaymentState.OWED,
        currency=currency,
    )
    register_trail(opportunity_id, trail)
    trail.record_payment(amount=amount, payment_hash=f"0x{opportunity_id}")
    trail.verify_payment_on_chain(payment_hash=f"0x{opportunity_id}", verified=True)
    return trail


class TestLedgerPaidBypass:
    def test_paid_without_evidence_rejected(self):
        ledger = rl.RevenueLedger()
        res = ledger.record_amount("bypass1", "paid", 500.0)
        assert "error" in res
        assert "evidence" in res["error"]
        # Nothing recorded → nothing deployable.
        summary = ledger.get_financial_summary()
        assert summary["verified_income"] == {}
        assert orch.capital_available({"financial": summary}) == {}
        assert ev.get_events() == []

    def test_paid_with_evidence_is_verified_income(self):
        ledger = rl.RevenueLedger()
        res = ledger.record_amount(
            "ok1", "paid", 120.0, evidence={"receipt": "rcpt-9", "paid_at": "2026-11-12"}
        )
        assert "entry" in res
        summary = ledger.get_financial_summary()
        assert summary["verified_income"] == {"USD": 120.0}
        assert orch.capital_available({"financial": summary}) == {"USD": 120.0}

    def test_injected_evidence_less_paid_entry_not_counted(self):
        """A paid entry smuggled via update_payload (no record_amount)
        must NOT count as verified income."""
        ledger = rl.RevenueLedger()
        ledger.record_amount("smuggle", "advertised", 10.0)
        item = ledger._store.get("smuggle")
        finance = item["payload"]["finance"]
        finance["latest"]["paid"] = {
            "bucket": "paid",
            "amount": 9999.0,
            "currency": "USD",
            "evidence": None,
            "recorded_at": "2026-11-12T00:00:00+00:00",
        }
        ledger._store.update_payload("smuggle", finance=finance)
        summary = ledger.get_financial_summary()
        assert summary["verified_income"] == {}
        assert summary["paid_refs"] == []
        assert orch.capital_available({"financial": summary}) == {}

    def test_direct_record_amount_emits_no_events_but_counts(self):
        """Direct ledger writes are evidence-gated bookkeeping: they count
        as verified income but do NOT auto-emit events — only the wired
        call sites (API, live_pipeline, PaymentTrail) publish events."""
        rl.record_amount("direct1", "paid", 60.0, evidence={"tx": "0xdir"})
        assert ev.get_events() == []
        income = orch._income_side()
        assert orch.capital_available(income) == {"USD": 60.0}


class TestFullTrailFlow:
    def test_trail_paid_reconcile_events_snapshot(self):
        _paid_trail("flow1", amount=200.0)
        payments = ev.get_events(event_type="PAYMENT_CONFIRMED", entity_id="flow1")
        assert len(payments) == 1
        assert payments[0].payload["amount"] == 200.0
        capitals = ev.get_events(event_type="CAPITAL_AVAILABLE")
        assert len(capitals) == 1
        assert capitals[0].payload["amount"] == 200.0
        snap = orch.economic_snapshot()
        assert snap["capital"]["available"] == {"USD": 200.0}

    def test_trail_paid_non_usd_not_counted_as_usd(self):
        _paid_trail("forex1", amount=300.0, currency="eur")
        income = orch._income_side()
        assert income["paid_verified_usd"] == 0.0
        assert income["paid_verified"] == {"EUR": 300.0}
        assert orch.capital_available(income) == {"EUR": 300.0}
        capitals = ev.get_events(event_type="CAPITAL_AVAILABLE")
        assert len(capitals) == 1
        assert capitals[0].payload["currency"] == "EUR"


class TestIdempotentReplays:
    def test_replay_record_payment_and_verify_rejected(self):
        trail = OpportunityTrail(
            opportunity_id="replay1",
            name="Replay",
            status=PaymentState.OWED,
        )
        register_trail("replay1", trail)
        trail.record_payment(amount=50.0, payment_hash="0xrep")
        # Replay: status is VERIFICATION, not OWED — refused.
        with pytest.raises(ValueError):
            trail.record_payment(amount=50.0, payment_hash="0xrep")
        trail.verify_payment_on_chain(payment_hash="0xrep", verified=True)
        # Replay: status is PAID, not VERIFICATION — refused.
        with pytest.raises(ValueError):
            trail.verify_payment_on_chain(payment_hash="0xrep", verified=True)
        assert len(ev.get_events(event_type="PAYMENT_CONFIRMED")) == 1

    def test_repeated_publish_capital_deduped(self):
        _paid_trail("idem1", amount=100.0)
        orch.publish_capital_event()
        orch.publish_capital_event()
        orch.publish_capital_event()
        capitals = ev.get_events(event_type="CAPITAL_AVAILABLE")
        assert len(capitals) == 1
        assert capitals[0].payload["amount"] == 100.0

    def test_duplicate_ledger_paid_entry_counts_once(self):
        """latest-per-bucket semantics: re-recording paid overwrites the
        latest entry — totals and capital never double."""
        rl.record_amount("dup1", "paid", 70.0, paid_at="2026-11-01", evidence={"receipt": "a"})
        rl.record_amount("dup1", "paid", 70.0, paid_at="2026-11-02", evidence={"receipt": "a"})
        summary = rl.get_financial_summary()
        assert summary["verified_income"] == {"USD": 70.0}
        assert len(summary["paid_refs"]) == 1
        income = orch._income_side()
        assert orch.capital_available(income) == {"USD": 70.0}


class TestCrossSystemDedupe:
    def test_same_payout_in_trail_and_ledger_counts_once(self):
        """Same opportunity_id paid in BOTH systems → counted once."""
        _paid_trail("shared1", amount=90.0)
        rl.record_amount("shared1", "paid", 90.0, evidence={"receipt": "rcpt-shared"})
        income = orch._income_side()
        # verified_income has the ledger 90; trail dedupe skips its 90.
        assert orch.capital_available(income) == {"USD": 90.0}

    def test_distinct_ids_still_sum(self):
        _paid_trail("trail_only", amount=40.0)
        rl.record_amount("ledger_only", "paid", 25.0, evidence={"receipt": "r"})
        income = orch._income_side()
        assert orch.capital_available(income) == {"USD": 65.0}


class TestFailureHandling:
    def test_event_store_failure_never_breaks_transition(self, monkeypatch):
        def boom(*a, **k):
            raise RuntimeError("event store down")

        monkeypatch.setattr(ev, "record_event", boom)
        trail = OpportunityTrail(
            opportunity_id="fail1",
            name="Event failure",
            status=PaymentState.OWED,
        )
        register_trail("fail1", trail)
        trail.record_payment(amount=10.0, payment_hash="0xfail")
        trail.verify_payment_on_chain(payment_hash="0xfail", verified=True)
        # Transition persisted despite event failure.
        assert trail.status == PaymentState.PAID
        assert pt.get_trail("fail1").status == PaymentState.PAID
        assert ev.get_events() == []
