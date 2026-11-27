"""Wiring tests: real payment confirmation → EconomicEvent publication.

Covers the V4 §6 contract end-to-end:
- ``PaymentTrail`` PAID (hash + on-chain verification) emits
  ``PAYMENT_CONFIRMED`` and publishes ``CAPITAL_AVAILABLE``.
- Duplicate confirmations dedupe via idempotency keys.
- Advertised/announced rewards NEVER emit events.
- ``live_pipeline.record_external_status("paid")`` and the revenue
  ledger API emit events only after the paid bucket is reconciled.
"""

from __future__ import annotations

import pytest

from core.opportunity import payment_trail as pt
from core.opportunity.payment_trail import (
    EligibilityState,
    OpportunityTrail,
    PaymentState,
    register_trail,
)
from cores.economy import events as ev


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    """All stores pointed at tmp — never touch real data dirs."""
    monkeypatch.setenv("OWNEX_DATA_DIR", str(tmp_path))
    ev._events.clear()
    ev._loaded = False
    pt._trail_store.clear()
    pt._store_loaded = False

    # Point the RevenueLedger singleton AND fresh RevenueLedger() instances
    # at the same tmp store so publish_capital_event reconciles against
    # test data only (ExecutionQueueStore._items is in-memory per instance).
    from core.execution_queue.models import ExecutionQueueStore
    from cores.opportunity import revenue_ledger as rl

    shared_store = ExecutionQueueStore(tmp_path / "execution_queue.json")
    monkeypatch.setattr(rl.revenue_ledger, "_store", shared_store)
    original_ledger = rl.RevenueLedger
    monkeypatch.setattr(rl, "RevenueLedger", lambda *a, **k: original_ledger(shared_store))

    yield
    ev._events.clear()
    ev._loaded = False
    pt._trail_store.clear()
    pt._store_loaded = False


def _paid_trail(opportunity_id: str = "wire_1") -> OpportunityTrail:
    """Drive a registered trail to PAID through the real evidence path."""
    trail = OpportunityTrail(
        opportunity_id=opportunity_id,
        name="Wiring test bounty",
        platform="agent_bounties",
        reward_announced=100.0,
        reward_confirmed=0.0,
        currency="usd",
        status=PaymentState.OWED,
    )
    register_trail(opportunity_id, trail)
    trail.record_payment(amount=80.0, payment_hash="0xwire1")
    trail.verify_payment_on_chain(payment_hash="0xwire1", verified=True)
    return trail


class TestPaymentTrailWiring:
    def test_payment_confirmed_persists_event(self):
        _paid_trail()
        events = ev.get_events(event_type="PAYMENT_CONFIRMED", entity_id="wire_1")
        assert len(events) == 1
        e = events[0]
        assert e.payload["amount"] == 80.0
        assert e.payload["currency"] == "USD"
        assert e.evidence["payment_hash"] == "0xwire1"
        assert e.evidence["payment_verified_at"]

    def test_duplicate_confirmation_deduped(self):
        trail = _paid_trail()
        # Any further persisted mutation re-runs the emitter; the
        # idempotency key must collapse it into the same event.
        trail.approve(by="tester", note="post-paid approval")
        events = ev.get_events(event_type="PAYMENT_CONFIRMED", entity_id="wire_1")
        assert len(events) == 1

    def test_capital_available_after_confirmed_payment(self):
        _paid_trail()
        capital = ev.get_events(event_type="CAPITAL_AVAILABLE")
        assert len(capital) == 1
        assert capital[0].payload["amount"] == 80.0
        assert capital[0].payload["currency"] == "USD"
        # Re-publish with unchanged totals dedupes on amount key.
        from cores.economy.orchestrator import publish_capital_event

        publish_capital_event()
        assert len(ev.get_events(event_type="CAPITAL_AVAILABLE")) == 1

    def test_advertised_reward_never_emits(self):
        trail = OpportunityTrail(
            opportunity_id="wire_ad",
            name="Advertised only",
            reward_announced=500.0,
            status=PaymentState.DISCOVERED,
        )
        register_trail("wire_ad", trail)
        trail.set_eligibility(EligibilityState.DISCOVERY_AVAILABLE, "seen listing")
        assert ev.get_events() == []

    def test_unregistered_trail_never_emits(self):
        """Ad-hoc (unregistered) trails are simulations — no events."""
        trail = OpportunityTrail(
            opportunity_id="wire_adhoc",
            name="Ad-hoc",
            reward_announced=10.0,
            status=PaymentState.OWED,
        )
        trail.record_payment(amount=10.0, payment_hash="0xadhoc")
        trail.verify_payment_on_chain(payment_hash="0xadhoc", verified=True)
        assert trail.status == PaymentState.PAID
        assert ev.get_events() == []

    def test_failed_verification_emits_nothing(self):
        trail = OpportunityTrail(
            opportunity_id="wire_fail",
            name="Failed payment",
            reward_announced=50.0,
            status=PaymentState.OWED,
        )
        register_trail("wire_fail", trail)
        trail.record_payment(amount=50.0, payment_hash="0xbad")
        trail.verify_payment_on_chain(payment_hash="0xbad", verified=False)
        assert trail.status == PaymentState.FAILED
        assert ev.get_events() == []


class TestLivePipelineWiring:
    def _accepted_opp(self, store, opp_id="wire_live"):
        from cores.opportunity.live_pipeline import LiveOpportunity

        opp = LiveOpportunity(
            id=opp_id,
            platform="algora",
            adapter="a",
            title="t",
            url="u",
            status="accepted",
            reward=75.0,
            currency="USD",
        )
        store.upsert(opp)
        return opp

    def test_paid_status_emits_events(self, tmp_path):
        from cores.opportunity.live_pipeline import LiveStore, record_external_status

        store = LiveStore(tmp_path / "live.json")
        opp = self._accepted_opp(store)
        res = record_external_status(
            opp.dedup_key(),
            "paid",
            {"tx": "0xdead", "amount": 75.0, "paid_at": "2026-11-10"},
            store,
        )
        assert res["status"] == "paid"
        assert res["ledger"] == "recorded"
        assert res["events"] == "emitted"

        payments = ev.get_events(event_type="PAYMENT_CONFIRMED")
        assert len(payments) == 1
        assert payments[0].entity_id == f"live:{opp.dedup_key()}"
        assert payments[0].payload["amount"] == 75.0
        capitals = ev.get_events(event_type="CAPITAL_AVAILABLE")
        assert len(capitals) == 1
        assert capitals[0].payload["amount"] == 75.0

    def test_repeated_publish_dedupes_capital_events(self, tmp_path):
        from cores.economy.orchestrator import publish_capital_event
        from cores.opportunity.live_pipeline import LiveStore, record_external_status

        store = LiveStore(tmp_path / "live.json")
        opp = self._accepted_opp(store, opp_id="wire_live2")
        record_external_status(
            opp.dedup_key(),
            "paid",
            {"tx": "0xdead2", "amount": 75.0, "paid_at": "2026-11-10"},
            store,
        )
        assert len(ev.get_events(event_type="PAYMENT_CONFIRMED")) == 1
        # Re-publishing the same reconciled totals must not duplicate.
        publish_capital_event()
        publish_capital_event()
        capitals = ev.get_events(event_type="CAPITAL_AVAILABLE")
        assert len(capitals) == 1
        assert capitals[0].payload["amount"] == 75.0

    def test_no_evidence_no_paid_no_events(self, tmp_path):
        from cores.opportunity.live_pipeline import LiveStore, record_external_status

        store = LiveStore(tmp_path / "live.json")
        opp = self._accepted_opp(store, opp_id="wire_live3")
        res = record_external_status(opp.dedup_key(), "paid", {}, store)
        assert "error" in res
        assert ev.get_events() == []


class TestRevenueLedgerApiWiring:
    def test_advertised_bucket_emits_nothing(self):
        from api.routers.discovery import live_revenue_record_amount

        result = live_revenue_record_amount(
            "wire_item1",
            {"bucket": "advertised", "amount": 999.0, "currency": "USD"},
        )
        assert "entry" in result
        assert ev.get_events() == []

    def test_paid_bucket_requires_evidence_and_emits(self):
        from fastapi import HTTPException

        from api.routers.discovery import live_revenue_record_amount

        with pytest.raises(HTTPException):
            live_revenue_record_amount("wire_item2", {"bucket": "paid", "amount": 10.0})
        assert ev.get_events() == []

        result = live_revenue_record_amount(
            "wire_item2",
            {
                "bucket": "paid",
                "amount": 42.5,
                "currency": "USD",
                "paid_at": "2026-11-11",
                "evidence": {"receipt": "rcpt-1"},
            },
        )
        assert result["events"] == "emitted"
        payments = ev.get_events(event_type="PAYMENT_CONFIRMED", entity_id="wire_item2")
        assert len(payments) == 1
        assert payments[0].payload["amount"] == 42.5
        capitals = ev.get_events(event_type="CAPITAL_AVAILABLE")
        assert any(c.payload["amount"] == 42.5 for c in capitals)

    def test_paid_bucket_dedupes_same_entry(self):
        from api.routers.discovery import live_revenue_record_amount

        data = {
            "bucket": "paid",
            "amount": 10.0,
            "currency": "USD",
            "paid_at": "2026-11-11",
            "evidence": {"receipt": "rcpt-2"},
        }
        live_revenue_record_amount("wire_item3", data)
        live_revenue_record_amount("wire_item3", data)
        assert len(ev.get_events(event_type="PAYMENT_CONFIRMED", entity_id="wire_item3")) == 1
