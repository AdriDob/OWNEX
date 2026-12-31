from __future__ import annotations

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


def test_runway_uses_only_explicit_user_inputs():
    from cores.capital.runway import RunwayEngine

    engine = RunwayEngine()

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


@pytest.mark.parametrize(
    ("monthly_income", "monthly_expenses"),
    [(0, 0), (900, 400)],
)
def test_runway_without_net_burn_is_json_safe(monthly_income, monthly_expenses):
    import json

    from cores.capital.runway import RunwayEngine

    result = RunwayEngine().calculate_runway(
        work_income_usd_per_month=monthly_income,
        start_capital_usd=1000,
        monthly_expenses_usd=monthly_expenses,
    )

    assert result["runway_unlimited"] is True
    assert result["runway_months"] is None
    assert result["runway_days"] == -1
    assert result["projection"]["base"]["unlimited"] is True
    assert result["projection"]["base"]["months"] is None
    assert result["projection"]["base"]["amount"] is None
    json.dumps(result, allow_nan=False)


def test_runway_with_zero_capital_and_expenses_has_zero_days():
    from cores.capital.runway import RunwayEngine

    result = RunwayEngine().calculate_runway(
        start_capital_usd=0,
        monthly_expenses_usd=250,
    )

    assert result["runway_unlimited"] is False
    assert result["runway_months"] == 0
    assert result["runway_days"] == 0
    assert result["projection"]["base"]["unlimited"] is False
    assert result["projection"]["base"]["months"] == 0
    assert result["projection"]["base"]["amount"] == 0.0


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


def test_capital_budget_api_round_trip(tmp_path, monkeypatch):
    monkeypatch.setenv("OWNEX_CAPITAL_BUDGET_PATH", str(tmp_path / "budget.json"))
    from api.routers.capital import (
        CapitalBudgetRequest,
        read_capital_budget,
        update_capital_budget,
    )

    saved = update_capital_budget(
        CapitalBudgetRequest(
            available_capital_usd=900,
            investable_capital_usd=250,
            monthly_budget_usd=400,
        )
    )

    assert saved["configured"] is True
    assert read_capital_budget()["investable_capital_usd"] == 250


def test_capital_snapshot_returns_only_user_declared_values(tmp_path, monkeypatch):
    monkeypatch.setenv("OWNEX_CAPITAL_BUDGET_PATH", str(tmp_path / "budget.json"))
    save_user_capital_budget(
        available_capital_usd=1500,
        investable_capital_usd=500,
        monthly_budget_usd=750,
    )
    from api.routers.financial_truth import capital_snapshot

    snapshot = capital_snapshot()

    assert snapshot["capital_source"] == "user_declared"
    assert snapshot["available_capital_usd"] == 1500
    assert snapshot["investable_capital_usd"] == 500
    assert snapshot["monthly_budget_usd"] == 750
    assert "expected_cash" not in snapshot
    assert "payment_compat" not in snapshot
