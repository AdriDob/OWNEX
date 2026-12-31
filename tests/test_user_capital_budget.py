from __future__ import annotations

import math

import pytest

from cores.capital.user_budget import get_user_capital_budget, save_user_capital_budget


def test_budget_starts_unconfigured_and_empty(tmp_path, monkeypatch):
    monkeypatch.setenv("OWNEX_CAPITAL_BUDGET_PATH", str(tmp_path / "budget.json"))

    result = get_user_capital_budget()

    assert result["configured"] is False
    assert result["available_capital_usd"] == 0.0
    assert result["investable_capital_usd"] == 0.0
    assert result["monthly_budget_usd"] == 0.0
    assert result["source"] == "user_declared"


def test_budget_round_trips_user_declared_amounts(tmp_path, monkeypatch):
    monkeypatch.setenv("OWNEX_CAPITAL_BUDGET_PATH", str(tmp_path / "budget.json"))

    saved = save_user_capital_budget(
        available_capital_usd=1200,
        investable_capital_usd=350,
        monthly_budget_usd=600,
    )
    loaded = get_user_capital_budget()

    assert saved["configured"] is True
    assert loaded["available_capital_usd"] == 1200
    assert loaded["investable_capital_usd"] == 350
    assert loaded["monthly_budget_usd"] == 600
    assert loaded["source"] == "user_declared"


@pytest.mark.parametrize("value", [-1, float("nan"), float("inf"), -float("inf")])
def test_budget_rejects_negative_and_non_finite_values(tmp_path, monkeypatch, value):
    monkeypatch.setenv("OWNEX_CAPITAL_BUDGET_PATH", str(tmp_path / "budget.json"))

    with pytest.raises(ValueError):
        save_user_capital_budget(
            available_capital_usd=value,
            investable_capital_usd=0,
            monthly_budget_usd=0,
        )


def test_budget_rejects_investable_amount_above_available(tmp_path, monkeypatch):
    monkeypatch.setenv("OWNEX_CAPITAL_BUDGET_PATH", str(tmp_path / "budget.json"))

    with pytest.raises(ValueError, match="cannot exceed"):
        save_user_capital_budget(
            available_capital_usd=100,
            investable_capital_usd=101,
            monthly_budget_usd=0,
        )


def test_runway_uses_only_explicit_user_inputs(monkeypatch):
    from cores.capital.runway import RunwayEngine

    engine = RunwayEngine()
    monkeypatch.setattr(engine, "_get_available_cash", lambda: pytest.fail("must not read financial accounts"))
    monkeypatch.setattr(engine, "_get_invested_capital", lambda: pytest.fail("must not infer investment capital"))
    monkeypatch.setattr(engine, "_calculate_monthly_burn", lambda: pytest.fail("must not read the ledger"))

    result = engine.calculate_runway(
        start_capital_usd=1200,
        invested_capital_usd=300,
        monthly_expenses_usd=500,
    )

    assert result["available_cash"] == 1200
    assert result["invested_capital"] == 300
    assert result["monthly_burn"] == 500
    assert result["runway_months"] == 3
    assert result["capital_source"] == "user_declared"


def test_forecasting_uses_only_explicit_start_capital(monkeypatch):
    from cores.capital.forecasting import ForecastingEngine

    engine = ForecastingEngine()
    captured = {}

    def fake_simulation(*, start_capital, monthly_income, monthly_return, horizon_months):
        captured["start_capital"] = start_capital
        captured["monthly_income"] = monthly_income
        return [[start_capital] * horizon_months]

    monkeypatch.setattr(engine, "_run_monte_carlo", fake_simulation)
    result = engine.forecast(start_capital_usd=275, horizon_months=1)

    assert captured["start_capital"] == 275
    assert result["horizons"]["month_1"].p50 == 275
