"""RED TEAM probes for OWNEX V5.1 — regression tests for verified defects.

Originally these tests documented live bypasses (2 failed = defect present).
After coordinator fixes they assert the FIXED contract: every probe must now
fail closed. Run: .venv/bin/python -m pytest tests/test_redteam_v51.py -q
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

# ── 1. Singleton store path must resolve inside the session isolation dir ────


class TestSingletonIsolationEscape:
    """``revenue_ledger`` singleton is now LAZY (_LazyRevenueLedger): the
    ExecutionQueueStore is constructed on first use, when OWNEX_DATA_DIR
    already points at the isolated session dir — not frozen at import."""

    def test_ledger_singleton_store_resolves_under_session_data_dir(self):
        from cores.opportunity import revenue_ledger as rl

        store_path = rl.revenue_ledger._store._path
        session_dir = Path(os.environ["OWNEX_DATA_DIR"])
        assert Path(store_path).is_relative_to(session_dir), (
            f"revenue_ledger singleton store path {store_path} escaped "
            f"session OWNEX_DATA_DIR={session_dir}."
        )


# ── 2. Evidence bypass: "paid" → verified income with trivial evidence ───────


class TestEvidenceBypass:
    """``paid`` requires a dict with a recognized verification key — scalar
    strings, opaque dicts and advertised-reward fallbacks are all refused."""

    def test_string_evidence_rejected(self, tmp_path, monkeypatch):
        monkeypatch.setenv("OWNEX_DATA_DIR", str(tmp_path))
        from core.execution_queue.models import ExecutionQueueStore
        from cores.opportunity.revenue_ledger import RevenueLedger

        ledger = RevenueLedger(ExecutionQueueStore(tmp_path / "q.json"))
        res = ledger.record_amount("bypass", "paid", 500.0, evidence="trust me")
        assert "error" in res
        summary = ledger.get_financial_summary()
        assert summary["verified_income"] == {}

    def test_opaque_dict_evidence_rejected(self, tmp_path, monkeypatch):
        monkeypatch.setenv("OWNEX_DATA_DIR", str(tmp_path))
        from core.execution_queue.models import ExecutionQueueStore
        from cores.opportunity.revenue_ledger import RevenueLedger

        ledger = RevenueLedger(ExecutionQueueStore(tmp_path / "q.json"))
        res = ledger.record_amount("bypass", "paid", 500.0, evidence={"x": 1})
        assert "error" in res
        assert ledger.get_financial_summary()["verified_income"] == {}

    def test_update_payload_injection_with_scalar_evidence_not_counted(
        self, tmp_path, monkeypatch
    ):
        monkeypatch.setenv("OWNEX_DATA_DIR", str(tmp_path))
        from core.execution_queue.models import ExecutionQueueStore
        from cores.opportunity.revenue_ledger import RevenueLedger

        ledger = RevenueLedger(ExecutionQueueStore(tmp_path / "q.json"))
        ledger._store.add("inject", {})
        ledger._store.update_payload(
            "inject",
            finance={
                "entries": [],
                "latest": {"paid": {"amount": 999.0, "currency": "USD", "evidence": "yes"}},
            },
        )
        assert ledger.get_financial_summary()["verified_income"] == {}

    def test_advertised_fallback_never_becomes_verified_income(self, tmp_path, monkeypatch):
        """record_external_status('paid') with minimal evidence must NOT
        promote the ADVERTISED reward into deployable capital."""
        monkeypatch.setenv("OWNEX_DATA_DIR", str(tmp_path))
        from cores.opportunity import live_pipeline as lp

        store = lp.LiveStore(tmp_path / "live.json")
        opp = lp.LiveOpportunity(
            id="opp1",
            platform="opire",
            adapter="opire",
            title="t",
            url="https://x",
            reward=1000.0,
            currency="USD",
            status="accepted",
        )
        store._items[opp.dedup_key()] = opp
        res = lp.record_external_status(
            opp.dedup_key(),
            "paid",
            evidence={"x": 1},  # no recognized verification key
            store=store,
        )
        # Two independent guards now hold: the paid bucket requires verified
        # evidence keys, and the advertised-amount fallback records to
        # ``pending`` — an estimate that never counts as income.
        assert res.get("ledger") != "recorded"
        from cores.economy import orchestrator as orch
        from cores.opportunity.revenue_ledger import RevenueLedger

        ledger = RevenueLedger()
        summary = ledger.get_financial_summary()
        assert summary["verified_income"] == {}
        income = {"financial": summary, "paid_trails": []}
        assert orch.capital_available(income).get("USD", 0.0) == 0.0


# ── 3. Dedupe must work across ledger/trail id conventions ───────────────────


class TestCrossSystemDedupeGap:
    def test_trail_and_ledger_with_divergent_ids_count_once(self, tmp_path, monkeypatch):
        """live_pipeline writes ledger item_id 'live:<key>'; PaymentTrail ids
        are bare opportunity ids. Normalized dedupe → same payout counts once."""
        monkeypatch.setenv("OWNEX_DATA_DIR", str(tmp_path))
        from core.execution_queue.models import ExecutionQueueStore
        from core.opportunity import payment_trail as pt
        from core.opportunity.payment_trail import (
            OpportunityTrail,
            PaymentState,
            register_trail,
        )
        from cores.economy import orchestrator as orch
        from cores.opportunity.revenue_ledger import RevenueLedger

        ev_events = __import__("cores.economy.events", fromlist=["x"])
        ev_events._events.clear()
        ev_events._loaded = False
        pt._trail_store.clear()
        pt._store_loaded = False

        shared_store = ExecutionQueueStore(tmp_path / "eq.json")
        monkeypatch.setattr("cores.opportunity.revenue_ledger.revenue_ledger._store", shared_store)

        trail = OpportunityTrail(
            opportunity_id="bounty-real-1",
            name="same payout",
            platform="agent_bounties",
            reward_announced=90.0,
            status=PaymentState.OWED,
            currency="USD",
        )
        register_trail("bounty-real-1", trail)
        trail.record_payment(amount=90.0, payment_hash="0xdup")
        trail.verify_payment_on_chain(payment_hash="0xdup", verified=True)

        RevenueLedger(shared_store).record_amount(
            "live:bounty-real-1", "paid", 90.0, evidence={"receipt": "r"}
        )

        income = orch._income_side()
        available = orch.capital_available(income)
        assert available.get("USD") == 90.0  # deduped — was 180 before fix


# ── 4. Paper executor: non-positive prices/qty must be rejected ──────────────


class _Feed:
    def __init__(self, price):
        self._price = price

    def get_price(self, pair: str):
        from decimal import Decimal

        return Decimal(str(self._price))

    def get_balances(self, assets):
        return {}


def _paper(price, tmp_path, **cfg):
    from decimal import Decimal

    from cores.trading.config import TradingConfig
    from cores.trading.executor import PaperTradingExecutor
    from cores.trading.models import Order, OrderSide, OrderType

    config = TradingConfig(
        mode="paper_trading",
        paper_wallet_path=str(tmp_path / "wallet.json"),
        paper_latency_ms=0,
        **cfg,
    )
    ex = PaperTradingExecutor(config, price_feed=_Feed(price))
    return ex, Order, OrderSide, OrderType, Decimal


class TestPaperExecutorEdgeCases:
    def test_zero_price_buy_rejected(self, tmp_path):
        ex, order_cls, side_cls, type_cls, dec = _paper(0, tmp_path)
        order = order_cls(
            id="rt1",
            side=side_cls.BUY,
            order_type=type_cls.MARKET,
            pair="SOL/USDC",
            quantity=dec("5"),
        )
        res = ex.execute_order(order)
        assert not res.success
        assert ex.wallet.get_balance("SOL").free == dec("5")  # initial SOL untouched
        assert ex.wallet.get_balance("USDC").free == dec("1000")

    def test_negative_price_buy_rejected(self, tmp_path):
        ex, order_cls, side_cls, type_cls, dec = _paper(-50, tmp_path)
        order = order_cls(
            id="rt2",
            side=side_cls.BUY,
            order_type=type_cls.MARKET,
            pair="SOL/USDC",
            quantity=dec("1"),
        )
        res = ex.execute_order(order)
        assert not res.success
        assert ex.wallet.get_balance("USDC").free == dec("1000")

    def test_negative_quantity_rejected(self, tmp_path):
        ex, order_cls, side_cls, type_cls, dec = _paper(100, tmp_path)
        order = order_cls(
            id="rt2",
            side=side_cls.BUY,
            order_type=type_cls.MARKET,
            pair="SOL/USDC",
            quantity=dec("-2"),
        )
        res = ex.execute_order(order)
        assert not res.success
        assert ex.wallet.get_balance("USDC").free == dec("1000")

    def test_wallet_save_failure_rolls_back_and_reports_failure(self, tmp_path):
        """A persistence failure must roll back in-memory wallet state and
        return a failure result — never FILLED state for an unsaved trade."""
        ex, order_cls, side_cls, type_cls, dec = _paper(100, tmp_path)
        bad = tmp_path / "blocked"
        bad.mkdir()
        ex._wallet._persist_path = bad  # type: ignore[attr-defined]
        order = order_cls(
            id="rt2",
            side=side_cls.BUY,
            order_type=type_cls.MARKET,
            pair="SOL/USDC",
            quantity=dec("1"),
        )
        res = ex.execute_order(order)
        assert not res.success
        assert order.status.name == "REJECTED"
        # Wallet rolled back to pre-order state.
        assert ex.wallet.get_balance("USDC").free == dec("1000")
        assert ex.wallet.get_balance("SOL").free == dec("5")


# ── 5. permissions store isolation + tampering ───────────────────────────────


class TestPermissionStoreIsolation:
    def test_permissions_state_path_resolves_inside_session_data_dir(self):
        """get_config() singleton is reset by the session fixture, so
        permissions state must resolve under OWNEX_DATA_DIR — not the real
        ~/.local/share/OWNEX directory."""
        from cores.connections import permissions

        state_path = permissions._state_path()
        session_dir = Path(os.environ["OWNEX_DATA_DIR"])
        assert Path(state_path).is_relative_to(session_dir), (
            f"permissions state resolves to {state_path} — outside session "
            f"OWNEX_DATA_DIR={session_dir}."
        )


class TestPermissionTampering:
    def test_hand_edited_unacknowledged_live_json_denied(self, tmp_path, monkeypatch):
        """A hand-edited LIVE_TRADING_AUTHORIZED entry WITHOUT acknowledged:true
        is degraded to CONFIRMATION_REQUIRED — LIVE_ORDER stays denied."""
        monkeypatch.setenv("OWNEX_DATA_DIR", str(tmp_path))
        from cores.connections import permissions

        monkeypatch.setattr(permissions, "_state_path", lambda: tmp_path / "permissions.json")
        monkeypatch.setattr(permissions, "_audit_path", lambda: tmp_path / "permissions_log.jsonl")
        monkeypatch.setattr(permissions, "_base_dir", lambda: tmp_path)

        permissions.reset_state_for_tests()
        assert not permissions.allows("jupiter", permissions.Capability.LIVE_ORDER)
        (tmp_path / "permissions.json").write_text(
            '{"jupiter": {"mode": "LIVE_TRADING_AUTHORIZED", "acknowledged": false}}'
        )
        assert not permissions.allows("jupiter", permissions.Capability.LIVE_ORDER)
        with pytest.raises(permissions.PermissionDeniedError):
            permissions.require("jupiter", permissions.Capability.LIVE_ORDER)

    def test_hand_edited_acknowledged_live_json_denied_without_signed_grant(
        self, tmp_path, monkeypatch
    ):
        """FIXED (V5.2): a tampered entry WITH ``acknowledged: true`` no longer
        grants LIVE_ORDER. The mode file is forgeable, but ``LIVE_ORDER`` now
        requires a signed grant (HMAC-SHA256, key in ``.grant_key`` outside the
        state files). Forged mode + no grant → capability denied."""
        monkeypatch.setenv("OWNEX_DATA_DIR", str(tmp_path))
        from cores.connections import permissions

        monkeypatch.setattr(permissions, "_state_path", lambda: tmp_path / "permissions.json")
        monkeypatch.setattr(permissions, "_audit_path", lambda: tmp_path / "permissions_log.jsonl")
        monkeypatch.setattr(permissions, "_base_dir", lambda: tmp_path)

        permissions.reset_state_for_tests()
        (tmp_path / "permissions.json").write_text(
            '{"jupiter": {"mode": "LIVE_TRADING_AUTHORIZED", "acknowledged": true}}'
        )
        # Mode record parses, but LIVE_ORDER stays denied: no signed grant.
        assert not permissions.allows("jupiter", permissions.Capability.LIVE_ORDER)
        assert not permissions.live_orders_allowed("jupiter")
        with pytest.raises(permissions.PermissionDeniedError):
            permissions.require("jupiter", permissions.Capability.LIVE_ORDER)
        with pytest.raises(permissions.PermissionDeniedError):
            permissions.require_live_order("jupiter", {"symbol": "SOL/USDC"})

    def test_forged_mode_cannot_mint_grant_via_noop_set_mode(self, tmp_path, monkeypatch):
        """V5.2: even calling ``set_mode`` on an already-LIVE forged entry does
        NOT mint a grant unless ``acknowledge_risk=True`` is passed again."""
        monkeypatch.setenv("OWNEX_DATA_DIR", str(tmp_path))
        from cores.connections import permissions

        monkeypatch.setattr(permissions, "_state_path", lambda: tmp_path / "permissions.json")
        monkeypatch.setattr(permissions, "_audit_path", lambda: tmp_path / "permissions_log.jsonl")
        monkeypatch.setattr(permissions, "_base_dir", lambda: tmp_path)

        permissions.reset_state_for_tests()
        (tmp_path / "permissions.json").write_text(
            '{"jupiter": {"mode": "LIVE_TRADING_AUTHORIZED", "acknowledged": true}}'
        )
        permissions.set_mode("jupiter", "LIVE_TRADING_AUTHORIZED")  # no ack → no grant
        assert not permissions.live_orders_allowed("jupiter")

    def test_live_grant_is_ttl_bound(self, tmp_path, monkeypatch):
        """V5.2: LIVE grants are signed AND expire — unlike V5.1 where the
        mode never expired. ``set_mode`` mints an operator grant with a TTL;
        once expired (or consumed) LIVE_ORDER fails closed."""
        monkeypatch.setenv("OWNEX_DATA_DIR", str(tmp_path))
        from cores.connections import grants, permissions

        monkeypatch.setattr(permissions, "_state_path", lambda: tmp_path / "permissions.json")
        monkeypatch.setattr(permissions, "_audit_path", lambda: tmp_path / "permissions_log.jsonl")
        monkeypatch.setattr(permissions, "_base_dir", lambda: tmp_path)

        permissions.reset_state_for_tests()
        for mode in (
            "READ_ONLY",
            "MONITORING",
            "PAPER_TRADING",
            "PRE_TRADE_VALIDATION",
            "CONFIRMATION_REQUIRED",
        ):
            permissions.set_mode("jupiter", mode)
        permissions.set_mode("jupiter", "LIVE_TRADING_AUTHORIZED", acknowledge_risk=True)
        assert permissions.allows("jupiter", permissions.Capability.LIVE_ORDER)
        assert permissions.get_mode("jupiter").value == "LIVE_TRADING_AUTHORIZED"
        # Grant is TTL-bound: expiry is recorded and verifiable.
        summary = grants.grant_summary("jupiter")
        assert summary is not None and summary["active"] is True
        assert summary["expires_at"] is not None


# ── 6. RevenueLedger.add must be idempotent (no history wipe) ────────────────


class TestLedgerReplay:
    def test_readd_preserves_paid_entries(self, tmp_path, monkeypatch):
        monkeypatch.setenv("OWNEX_DATA_DIR", str(tmp_path))
        from core.execution_queue.models import ExecutionQueueStore
        from cores.opportunity.revenue_ledger import RevenueLedger

        ledger = RevenueLedger(ExecutionQueueStore(tmp_path / "q.json"))
        ledger.record_amount("item1", "paid", 100.0, evidence={"receipt": "r1"})
        assert ledger.get_financial_summary()["verified_income"] == {"USD": 100.0}
        # Re-adding the same id (idempotency replay) must NOT reset the item.
        ledger.add("item1", {})
        assert ledger.get_financial_summary()["verified_income"] == {"USD": 100.0}
