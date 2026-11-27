"""Tests for Economic Orchestrator (V3 §12)."""

from __future__ import annotations

from cores.economy.orchestrator import capital_available, economic_snapshot, propose_allocation


def _income(**kw):
    base = {
        "financial": {
            "verified_income": {"USD": 100.0},
            "by_bucket": {},
            "counts": {},
        },
        "paid_verified_usd": 0.0,
        "withdrawn_confirmed_usd": 0.0,
        "trails_by_state": {},
    }
    base.update(kw)
    return base


class TestCapitalAvailable:
    def test_only_paid_counts(self):
        income = _income()
        assert capital_available(income) == {"USD": 100.0}

    def test_paid_trails_add_usd(self):
        income = _income(paid_verified_usd=50.0)
        assert capital_available(income)["USD"] == 150.0

    def test_advertised_never_deployable(self):
        income = _income()
        income["financial"]["by_bucket"] = {"advertised": {"USD": 99999.0}}
        assert capital_available(income)["USD"] == 100.0

    def test_zero_income(self):
        income = _income(financial={"verified_income": {}})
        assert capital_available(income) == {}


class TestProposeAllocation:
    def test_proposal_never_executes(self):
        result = propose_allocation(_income(), reserve_pct=0.2,
                                    targets={"crypto": 0.6, "stocks": 0.4})
        assert result["status"] == "proposal_only_requires_human_approval"
        assert result["investable"]["USD"] == 80.0
        assert result["allocation"]["USD"]["crypto"] == 48.0
        assert result["allocation"]["USD"]["stocks"] == 32.0

    def test_default_hold(self):
        result = propose_allocation(_income())
        assert result["allocation"]["USD"]["hold_cash"] == 80.0

    def test_empty_capital_still_proposes_zero(self):
        result = propose_allocation(_income(financial={"verified_income": {}}))
        assert result["investable"] == {}
        assert result["allocation"] == {}

    def test_invalid_weights(self):
        result = propose_allocation(_income(), targets={"x": 0.0})
        assert "error" in result


class TestSnapshot:
    def test_snapshot_shape(self):
        snap = economic_snapshot()
        assert "income" in snap and "investment" in snap and "capital" in snap
        assert "available" in snap["capital"]
        # Investment degrades gracefully if manager unavailable.
        assert "available" in snap["investment"]
