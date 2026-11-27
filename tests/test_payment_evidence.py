"""V5.2 payment-state model + method-specific evidence verifiers.

Covers:
- ``cores.opportunity.payment_evidence`` verifier matrix (crypto /
  processor / bank / platform / unknown / unspecified-legacy / fixture).
- ``RevenueLedger.record_amount("paid")`` routing: VERIFIED → paid bucket
  (``paid_verified``); anything else → ``pending`` with reasons, never
  income, and ``"error"`` so event-emitting callers stay silent.
- ``live_pipeline.record_external_status`` mapping onto the canonical
  lifecycle; PAYMENT_CONFIRMED only on transition INTO paid_verified.
- ``PaymentTrail.lifecycle_state`` canonical mapping.

All fixtures are test data — no network, no real payments.
"""

from __future__ import annotations

import pytest

from cores.opportunity.payment_evidence import (
    EvidenceVerdict,
    normalize_method,
    trail_lifecycle_state,
    verify_payment_evidence,
)

# ── Verifier: crypto ────────────────────────────────────────────────────────


class TestCryptoVerifier:
    GOOD = {
        "tx_hash": "0xabc123",
        "chain": "base",
        "confirmations": 12,
        "recipient": "0xdeadbeef",
        "amount": 100.0,
    }

    def test_full_evidence_verified(self):
        res = verify_payment_evidence("usdc", self.GOOD, amount=100.0, currency="USD")
        assert res.verdict == EvidenceVerdict.VERIFIED
        assert res.method == "crypto"
        assert res.level == "structural"

    def test_missing_confirmations_insufficient(self):
        ev = {k: v for k, v in self.GOOD.items() if k != "confirmations"}
        res = verify_payment_evidence("crypto", ev, amount=100.0)
        assert res.verdict == EvidenceVerdict.INSUFFICIENT_EVIDENCE
        assert "confirmations" in "; ".join(res.reasons)

    def test_confirmations_below_threshold_rejected(self):
        ev = {**self.GOOD, "confirmations": 0}
        res = verify_payment_evidence("crypto", ev, amount=100.0)
        # CRYPTO_MIN_CONFIRMATIONS == 1 → 0 is affirmatively too low.
        assert res.verdict == EvidenceVerdict.REJECTED

    def test_missing_chain_insufficient(self):
        ev = {k: v for k, v in self.GOOD.items() if k != "chain"}
        res = verify_payment_evidence("eth", ev, amount=100.0)
        assert res.verdict == EvidenceVerdict.INSUFFICIENT_EVIDENCE

    def test_missing_recipient_insufficient(self):
        ev = {k: v for k, v in self.GOOD.items() if k != "recipient"}
        res = verify_payment_evidence("btc", ev, amount=100.0)
        assert res.verdict == EvidenceVerdict.INSUFFICIENT_EVIDENCE

    def test_amount_mismatch_rejected(self):
        res = verify_payment_evidence("crypto", self.GOOD, amount=500.0)
        assert res.verdict == EvidenceVerdict.REJECTED
        assert "mismatch" in "; ".join(res.reasons)

    def test_amount_within_tolerance_verified(self):
        res = verify_payment_evidence("crypto", {**self.GOOD, "amount": 100.4}, amount=100.0)
        assert res.verdict == EvidenceVerdict.VERIFIED

    def test_expected_amount_but_evidence_silent_insufficient(self):
        ev = {k: v for k, v in self.GOOD.items() if k != "amount"}
        res = verify_payment_evidence("crypto", ev, amount=100.0)
        assert res.verdict == EvidenceVerdict.INSUFFICIENT_EVIDENCE


# ── Verifier: processors / webhooks ─────────────────────────────────────────


class TestProcessorVerifier:
    def test_signed_webhook_verified(self):
        res = verify_payment_evidence(
            "stripe",
            {"webhook_id": "evt_1", "signature": "sig_abc", "receipt_id": "ch_1"},
            amount=50.0,
        )
        assert res.verdict == EvidenceVerdict.VERIFIED
        assert res.method == "processor"

    def test_api_receipt_with_signature_verified(self):
        res = verify_payment_evidence(
            "paypal", {"receipt_id": "R-1", "signature": "s"}, amount=50.0
        )
        assert res.verdict == EvidenceVerdict.VERIFIED

    def test_receipt_without_signature_insufficient(self):
        res = verify_payment_evidence("stripe", {"receipt_id": "ch_1"}, amount=50.0)
        assert res.verdict == EvidenceVerdict.INSUFFICIENT_EVIDENCE
        assert "signature" in "; ".join(res.reasons)

    def test_nothing_present_insufficient(self):
        res = verify_payment_evidence("processor", {"note": "paid?"}, amount=50.0)
        assert res.verdict == EvidenceVerdict.INSUFFICIENT_EVIDENCE


# ── Verifier: bank transfers ────────────────────────────────────────────────


class TestBankVerifier:
    def test_reference_without_human_review_stays_insufficient(self):
        """Bank transfers are NEVER auto-verified — conciliación needs a
        human. Missing ``human_reviewed`` → INSUFFICIENT → stays pending."""
        res = verify_payment_evidence(
            "wire", {"reference": "WIRE-123", "amount": 300.0}, amount=300.0
        )
        assert res.verdict == EvidenceVerdict.INSUFFICIENT_EVIDENCE
        assert "human_reviewed" in "; ".join(res.reasons)

    def test_human_reviewed_false_insufficient(self):
        res = verify_payment_evidence(
            "bank_transfer",
            {"receipt": "rcpt-1", "human_reviewed": False},
            amount=300.0,
        )
        assert res.verdict == EvidenceVerdict.INSUFFICIENT_EVIDENCE

    def test_reference_plus_human_review_verified(self):
        res = verify_payment_evidence(
            "ach",
            {"reference": "ACH-9", "human_reviewed": True, "amount": 300.0},
            amount=300.0,
        )
        assert res.verdict == EvidenceVerdict.VERIFIED

    def test_no_reference_insufficient_even_if_reviewed(self):
        res = verify_payment_evidence(
            "bank", {"human_reviewed": True}, amount=300.0
        )
        assert res.verdict == EvidenceVerdict.INSUFFICIENT_EVIDENCE


# ── Verifier: platform bounties ─────────────────────────────────────────────


class TestPlatformVerifier:
    def test_adjudication_ref_verified(self):
        res = verify_payment_evidence(
            "algora", {"adjudication_ref": "algora-pr-42"}, amount=75.0
        )
        assert res.verdict == EvidenceVerdict.VERIFIED
        assert res.method == "platform"

    def test_payout_ref_verified(self):
        res = verify_payment_evidence("opire", {"payout_ref": "opire-pay-7"}, amount=75.0)
        assert res.verdict == EvidenceVerdict.VERIFIED

    def test_generic_url_alone_insufficient(self):
        """A bare receipt URL is NOT an official adjudication/payout ref."""
        res = verify_payment_evidence(
            "issuehunt", {"url": "https://example.com/x"}, amount=75.0
        )
        assert res.verdict == EvidenceVerdict.INSUFFICIENT_EVIDENCE


# ── Verifier: unknown / unspecified / fixture ───────────────────────────────


class TestMethodRouting:
    def test_unknown_method_insufficient(self):
        res = verify_payment_evidence(
            "payoneer", {"receipt": "r1", "reference": "x"}, amount=10.0
        )
        assert res.verdict == EvidenceVerdict.INSUFFICIENT_EVIDENCE
        assert "no verifier" in "; ".join(res.reasons)

    def test_unspecified_method_legacy_structural(self):
        res = verify_payment_evidence(None, {"receipt": "r1"}, amount=10.0)
        assert res.verdict == EvidenceVerdict.VERIFIED
        assert res.level == "structural_legacy"

    def test_unspecified_without_keys_insufficient(self):
        res = verify_payment_evidence(None, {"x": 1}, amount=10.0)
        assert res.verdict == EvidenceVerdict.INSUFFICIENT_EVIDENCE

    def test_fixture_method_falls_back_to_structural(self):
        res = verify_payment_evidence(
            "fixture_bank_transfer",
            {"receipt_url": "https://fixture.invalid/r", "simulated": True},
            amount=10.0,
        )
        assert res.verdict == EvidenceVerdict.VERIFIED

    def test_non_dict_evidence_insufficient(self):
        res = verify_payment_evidence("crypto", "trust me", amount=10.0)
        assert res.verdict == EvidenceVerdict.INSUFFICIENT_EVIDENCE

    def test_normalize_method_aliases(self):
        assert normalize_method("USDC") == "crypto"
        assert normalize_method("wire-transfer") == "bank"
        assert normalize_method("Stripe") == "processor"
        assert normalize_method("algora") == "platform"
        assert normalize_method("payoneer") == "payoneer"
        assert normalize_method(None) is None


# ── RevenueLedger integration ───────────────────────────────────────────────


@pytest.fixture()
def ledger(tmp_path, monkeypatch):
    monkeypatch.setenv("OWNEX_DATA_DIR", str(tmp_path))
    from core.execution_queue.models import ExecutionQueueStore
    from cores.opportunity.revenue_ledger import RevenueLedger

    return RevenueLedger(ExecutionQueueStore(tmp_path / "q.json"))


class TestLedgerPaymentRouting:
    def test_crypto_paid_verified_counts_as_income(self, ledger):
        res = ledger.record_amount(
            "c1",
            "paid",
            100.0,
            payout_method="usdc",
            evidence={
                "tx_hash": "0xabc",
                "chain": "base",
                "confirmations": 5,
                "recipient": "0xme",
                "amount": 100.0,
            },
        )
        assert "entry" in res and "error" not in res
        assert res["entry"]["bucket"] == "paid"
        assert res["entry"]["payment_state"] == "paid_verified"
        assert ledger.get_financial_summary()["verified_income"] == {"USD": 100.0}

    def test_crypto_missing_confirmations_recorded_pending_not_income(self, ledger):
        res = ledger.record_amount(
            "c2",
            "paid",
            100.0,
            payout_method="crypto",
            evidence={"tx_hash": "0xabc", "chain": "base", "recipient": "0xme"},
        )
        assert "error" in res  # blocks event-emitting callers
        assert res["recorded_as"] == "pending"
        entry = res["entry"]
        assert entry["bucket"] == "pending"
        assert entry["payment_state"] == "pending"
        assert entry["requested_bucket"] == "paid"
        assert entry["verification"]["verdict"] == "INSUFFICIENT_EVIDENCE"
        summary = ledger.get_financial_summary()
        assert summary["verified_income"] == {}
        assert summary["by_bucket"]["pending"]["USD"] == 100.0

    def test_bank_without_human_review_stays_pending(self, ledger):
        res = ledger.record_amount(
            "b1",
            "paid",
            300.0,
            payout_method="wire",
            evidence={"reference": "WIRE-1", "amount": 300.0},
        )
        assert "error" in res
        assert res["entry"]["bucket"] == "pending"
        assert ledger.get_financial_summary()["verified_income"] == {}

    def test_bank_human_reviewed_verifies(self, ledger):
        res = ledger.record_amount(
            "b2",
            "paid",
            300.0,
            payout_method="bank_transfer",
            evidence={"reference": "WIRE-1", "human_reviewed": True, "amount": 300.0},
        )
        assert "error" not in res
        assert res["entry"]["payment_state"] == "paid_verified"
        assert ledger.get_financial_summary()["verified_income"] == {"USD": 300.0}

    def test_unknown_method_never_paid_verified(self, ledger):
        res = ledger.record_amount(
            "u1",
            "paid",
            50.0,
            payout_method="payoneer",
            evidence={"receipt": "r", "reference": "x"},
        )
        assert "error" in res
        assert res["entry"]["bucket"] == "pending"
        assert ledger.get_financial_summary()["verified_income"] == {}

    def test_no_method_legacy_structural_still_works(self, ledger):
        """Backward compat: undeclared method → legacy structural check."""
        res = ledger.record_amount("l1", "paid", 60.0, evidence={"receipt": "rcpt"})
        assert "entry" in res and "error" not in res
        assert res["entry"]["verification"]["level"] == "structural_legacy"
        assert ledger.get_financial_summary()["verified_income"] == {"USD": 60.0}

    def test_advertised_never_income_and_state_labelled(self, ledger):
        res = ledger.record_amount("a1", "advertised", 500.0)
        assert "entry" in res
        assert res["entry"]["payment_state"] == "advertised"
        assert ledger.get_financial_summary()["verified_income"] == {}

    def test_idempotent_replay_preserves_verified_income(self, ledger):
        ev = {"receipt": "r1"}
        ledger.record_amount("i1", "paid", 100.0, evidence=ev)
        assert ledger.get_financial_summary()["verified_income"] == {"USD": 100.0}
        ledger.add("i1", {})
        assert ledger.get_financial_summary()["verified_income"] == {"USD": 100.0}


# ── live_pipeline.record_external_status ────────────────────────────────────


@pytest.fixture()
def live(tmp_path, monkeypatch):
    monkeypatch.setenv("OWNEX_DATA_DIR", str(tmp_path))
    from cores.economy import events as eco_events
    from cores.opportunity import live_pipeline as lp

    eco_events._events.clear()
    eco_events._loaded = False
    store = lp.LiveStore(tmp_path / "live.json")
    return lp, store


def _accepted(store, lp, opp_id="pe1", reward=75.0):
    opp = lp.LiveOpportunity(
        id=opp_id,
        platform="algora",
        adapter="a",
        title="t",
        url="u",
        status="accepted",
        reward=reward,
        currency="USD",
    )
    store.upsert(opp)
    return opp


class TestExternalStatusPaymentStates:
    def test_paid_unverified_evidence_stays_pending_no_events(self, live):
        lp, store = live
        opp = _accepted(store, lp)
        res = lp.record_external_status(
            opp.dedup_key(),
            "paid",
            {
                "payout_method": "crypto",
                "tx_hash": "0x1",
                # missing chain/confirmations/recipient/amount
            },
            store,
        )
        assert res["status"] == "paid"
        assert res["payment_state"] == "pending"
        assert res["verified"] is False
        assert res["events"] == "suppressed_unverified_payment"
        assert store._items[opp.dedup_key()].payment_state == "pending"
        from cores.economy import events as eco_events

        assert eco_events.get_events(event_type="PAYMENT_CONFIRMED") == []

    def test_paid_verified_emits_payment_confirmed(self, live):
        lp, store = live
        opp = _accepted(store, lp)
        res = lp.record_external_status(
            opp.dedup_key(),
            "paid",
            {
                "amount": 75.0,
                "payout_method": "platform",
                "adjudication_ref": "algora-payout-9",
            },
            store,
        )
        assert res["payment_state"] == "paid_verified"
        assert res["ledger"] == "recorded"
        assert res["events"] == "emitted"
        from cores.economy import events as eco_events

        payments = eco_events.get_events(event_type="PAYMENT_CONFIRMED")
        assert len(payments) == 1

    def test_advertised_amount_with_verified_payment_stays_pending(self, live):
        """Verified payment event + advertised (non-explicit) amount →
        pending, never income."""
        lp, store = live
        opp = _accepted(store, lp, reward=75.0)
        res = lp.record_external_status(
            opp.dedup_key(),
            "paid",
            {"payout_method": "platform", "adjudication_ref": "ref-1"},
            store,
        )
        assert res["amount_source"] == "advertised_fallback"
        assert res["payment_state"] == "pending"
        assert res["ledger"] == "recorded_unverified_amount"
        assert res["events"] == "suppressed_unverified_amount"
        from cores.economy import events as eco_events

        assert eco_events.get_events(event_type="PAYMENT_CONFIRMED") == []

    def test_accepted_maps_to_awarded(self, live):
        lp, store = live
        opp = lp.LiveOpportunity(
            id="pe2", platform="algora", adapter="a", title="t", url="u",
            status="submitted", reward=10.0,
        )
        store.upsert(opp)
        res = lp.record_external_status(
            opp.dedup_key(), "accepted", {"url": "https://x/acc"}, store
        )
        assert res["payment_state"] == "awarded"

    def test_withdrawn_requires_paid_first(self, live):
        lp, store = live
        opp = _accepted(store, lp, opp_id="pe3")
        # accepted → withdrawn is not a valid path
        res = lp.record_external_status(
            opp.dedup_key(), "withdrawn", {"tx": "0xw"}, store
        )
        assert "invalid transition" in res["error"]

    def test_withdrawn_verified_is_treasury_not_income(self, live):
        lp, store = live
        opp = _accepted(store, lp, opp_id="pe4")
        lp.record_external_status(
            opp.dedup_key(),
            "paid",
            {"amount": 75.0, "payout_method": "platform", "adjudication_ref": "r1"},
            store,
        )
        res = lp.record_external_status(
            opp.dedup_key(),
            "withdrawn",
            {"payout_method": "crypto",
             "tx_hash": "0xw1", "chain": "base", "confirmations": 3,
             "recipient": "0xme", "amount": 75.0},
            store,
        )
        assert res["status"] == "withdrawn"
        assert res["payment_state"] == "withdrawn_verified"
        assert res["events"] == "withdrawal_recorded_no_new_income"
        from cores.economy import events as eco_events

        # Still exactly ONE PAYMENT_CONFIRMED (from the paid transition).
        assert len(eco_events.get_events(event_type="PAYMENT_CONFIRMED")) == 1

    def test_withdrawn_unverified_keeps_paid_verified(self, live):
        lp, store = live
        opp = _accepted(store, lp, opp_id="pe5")
        lp.record_external_status(
            opp.dedup_key(),
            "paid",
            {"amount": 75.0, "payout_method": "platform", "adjudication_ref": "r2"},
            store,
        )
        res = lp.record_external_status(
            opp.dedup_key(),
            "withdrawn",
            # crypto claim missing chain/confirmations/recipient → unverified
            {"payout_method": "crypto", "tx_hash": "0xw2"},
            store,
        )
        assert res["payment_state"] == "paid_verified"


# ── PaymentTrail lifecycle mapping ──────────────────────────────────────────


class TestTrailLifecycleState:
    def test_unpaid_states_never_verified(self):
        assert trail_lifecycle_state(None) == "pending"
        from core.opportunity.payment_trail import PaymentState

        assert trail_lifecycle_state(PaymentState.DISCOVERED) == "advertised"
        assert trail_lifecycle_state(PaymentState.ACCEPTED) == "awarded"
        assert trail_lifecycle_state(PaymentState.OWED) == "pending"
        assert trail_lifecycle_state(PaymentState.VERIFICATION) == "pending"
        assert trail_lifecycle_state(PaymentState.REJECTED) == "rejected"

    def test_paid_requires_payment_verified_flag(self):
        from core.opportunity.payment_trail import PaymentState

        assert trail_lifecycle_state(PaymentState.PAID, payment_verified=False) == "pending"
        assert trail_lifecycle_state(PaymentState.PAID, payment_verified=True) == "paid_verified"
        assert (
            trail_lifecycle_state(PaymentState.WITHDRAWN, payment_verified=True)
            == "withdrawn_verified"
        )

    def test_trail_property(self, tmp_path, monkeypatch):
        monkeypatch.setenv("OWNEX_DATA_DIR", str(tmp_path))
        from core.opportunity.payment_trail import (
            OpportunityTrail,
            PaymentState,
            register_trail,
        )

        trail = OpportunityTrail(
            opportunity_id="lc1", name="t", status=PaymentState.OWED
        )
        register_trail("lc1", trail)
        assert trail.lifecycle_state == "pending"
        trail.record_payment(amount=10.0, payment_hash="0xh")
        assert trail.lifecycle_state == "pending"  # VERIFICATION
        trail.verify_payment_on_chain(payment_hash="0xh", verified=True)
        assert trail.lifecycle_state == "paid_verified"
