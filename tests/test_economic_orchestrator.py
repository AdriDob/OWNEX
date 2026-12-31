"""Tests for manual-finance-driven economic orchestration."""
from __future__ import annotations

import cores.economy.orchestrator as orchestrator
from cores.economy.orchestrator import capital_available, economic_snapshot, propose_allocation


def _manual(**overrides):
    state = {
        "budget": {"ARS": 600000.0},
        "budget_period": "monthly",
        "available_to_invest": {"USD": 100.0},
        "source": "user_declared",
        "updated_at": "2026-12-31T00:00:00+00:00",
    }
    state.update(overrides)
    return state


class TestCapitalAvailable:
    def test_uses_only_user_declared_investable_capital(self):
        assert capital_available(_manual()) == {"USD": 100.0}

    def test_legacy_paid_records_do_not_create_personal_capital(self):
        state = _manual(available_to_invest={})
        state["financial"] = {"verified_income": {"USD": 5000.0}}
        state["paid_trails"] = [{"id": "bounty-1", "amount": 5000.0, "currency": "USD"}]
        assert capital_available(state) == {}

    def test_budget_is_not_automatically_investable(self):
        state = _manual(available_to_invest={})
        assert capital_available(state) == {}

    def test_multi_currency_declarations(self):
        state = _manual(available_to_invest={"ars": 250000, "USD": 125.50, "USDC": 30})
        assert capital_available(state) == {"ARS": 250000.0, "USD": 125.5, "USDC": 30.0}

    def test_invalid_amounts_are_ignored(self):
        state = _manual(available_to_invest={"USD": float("nan"), "ARS": -5, "BTC": "bad"})
        assert capital_available(state) == {}


class TestProposeAllocation:
    def test_proposal_uses_declared_investment_capital_only(self):
        result = propose_allocation(_manual(), reserve_pct=0.2, targets={"crypto": 0.6, "stocks": 0.4})
        assert result["status"] == "proposal_only_requires_human_approval"
        assert result["capital_available"] == {"USD": 100.0}
        assert result["investable"]["USD"] == 80.0
        assert result["allocation"]["USD"]["crypto"] == 48.0
        assert result["allocation"]["USD"]["stocks"] == 32.0
        assert result["source"] == "user_declared"

    def test_default_hold(self):
        result = propose_allocation(_manual())
        assert result["allocation"]["USD"]["hold_cash"] == 80.0

    def test_empty_declared_capital_proposes_zero(self):
        result = propose_allocation(_manual(available_to_invest={}))
        assert result["investable"] == {}
        assert result["allocation"] == {}

    def test_invalid_weights(self):
        result = propose_allocation(_manual(), targets={"x": 0.0})
        assert "error" in result

    def test_invalid_reserve_percentage(self):
        result = propose_allocation(_manual(), reserve_pct=1.5)
        assert "error" in result


class TestSnapshot:
    def test_snapshot_uses_manual_finances_and_does_not_read_receipts(monkeypatch):
        manual = _manual(available_to_invest={"USD": 250.0})
        monkeypatch.setattr(orchestrator, "get_manual_finances", lambda: manual)
        monkeypatch.setattr(orchestrator, "_investment_side", lambda: {"available": False})

        snap = economic_snapshot()

        assert snap["financial_input"] == manual
        assert snap["capital"] == {"available": {"USD": 250.0}, "source": "user_declared"}
        assert snap["income"]["tracking_enabled"] is False
        assert snap["income"]["capital_linked"] is False
        assert snap["allocation_proposal"]["capital_available"] == {"USD": 250.0}
