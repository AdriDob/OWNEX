"""Persistence and validation tests for user-declared personal finances."""
from __future__ import annotations

import pytest

import cores.economy.manual_finances as manual_finances


def test_default_state_is_empty_and_does_not_infer_income(monkeypatch, tmp_path):
    monkeypatch.setattr(manual_finances, "_store_path", lambda: tmp_path / "manual_finances.json")

    state = manual_finances.get_manual_finances()

    assert state["budget"] == {}
    assert state["available_to_invest"] == {}
    assert state["budget_period"] == "monthly"
    assert state["source"] == "user_declared"
    assert state["updated_at"] is None


def test_user_declared_values_persist_and_normalize_currency(monkeypatch, tmp_path):
    monkeypatch.setattr(manual_finances, "_store_path", lambda: tmp_path / "manual_finances.json")

    saved = manual_finances.set_manual_finances(
        budget={"ars": 700000, "USD": 100},
        budget_period="monthly",
        available_to_invest={"usdc": 35.5, "USD": 200},
    )
    loaded = manual_finances.get_manual_finances()

    assert saved["source"] == "user_declared"
    assert saved["updated_at"]
    assert loaded["budget"] == {"ARS": 700000.0, "USD": 100.0}
    assert loaded["available_to_invest"] == {"USD": 200.0, "USDC": 35.5}
    assert loaded["budget_period"] == "monthly"


@pytest.mark.parametrize(
    ("field", "values"),
    [
        ("budget", {"USD": -1}),
        ("budget", {"USD": float("inf")}),
        ("available_to_invest", {"ARS": float("nan")}),
        ("available_to_invest", {"USD": True}),
        ("budget", {"invalid currency!": 10}),
    ],
)
def test_rejects_invalid_amounts(monkeypatch, tmp_path, field, values):
    monkeypatch.setattr(manual_finances, "_store_path", lambda: tmp_path / "manual_finances.json")
    kwargs = {"budget": {}, "budget_period": "monthly", "available_to_invest": {}}
    kwargs[field] = values

    with pytest.raises(ValueError):
        manual_finances.set_manual_finances(**kwargs)


def test_rejects_unknown_budget_period(monkeypatch, tmp_path):
    monkeypatch.setattr(manual_finances, "_store_path", lambda: tmp_path / "manual_finances.json")

    with pytest.raises(ValueError):
        manual_finances.set_manual_finances(
            budget={},
            budget_period="daily",
            available_to_invest={},
        )
