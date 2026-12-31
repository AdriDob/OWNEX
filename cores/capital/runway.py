"""Runway Engine — calculates financial runway based on capital, income, and expenses."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger("ownex.capital.runway")


@dataclass
class RunwaySnapshot:
    """Snapshot of runway analysis."""

    monthly_burn: float
    essential_burn: float
    discretionary_burn: float
    available_cash: float
    invested_capital: float
    expected_monthly_income: float
    runway_months: float
    runway_days: int
    status: str  # healthy, warning, critical
    breakdown: dict[str, float] = field(default_factory=dict)
    projection: dict[str, dict[str, Any]] = field(default_factory=dict)
    timestamp: str = field(default_factory=lambda: datetime.now(UTC).isoformat())


class RunwayEngine:
    """Calculates financial runway based on capital, income, and expenses."""

    def __init__(self) -> None:
        self._essential_categories = {"housing", "food", "transport", "healthcare", "utilities", "insurance"}
        self._discretionary_categories = {"entertainment", "dining", "shopping", "travel", "subscriptions", "hobbies"}

    def calculate_runway(
        self,
        work_income_usd_per_month: float = 0,
        savings_usd_per_month: float = 0,
        start_capital_usd: float = 0,
        annual_return_rate: float = 0.10,
        target_monthly_usd: float = 100000,
        monthly_expenses_usd: float = 0,
        invested_capital_usd: float = 0,
    ) -> dict[str, Any]:
        """Calculate runway only from values explicitly supplied by the user.

        No payout ledger, bank connector, wallet sync or inferred balance is read.
        """
        available_cash = max(0.0, float(start_capital_usd))
        invested_capital = max(0.0, float(invested_capital_usd))
        monthly_burn = max(0.0, float(monthly_expenses_usd))
        expected_income = max(0.0, float(work_income_usd_per_month)) + max(0.0, float(savings_usd_per_month))
        net_monthly = expected_income - monthly_burn

        if net_monthly >= 0:
            runway_months = float("inf")
            status = "healthy"
        else:
            runway_months = (available_cash + invested_capital) / abs(net_monthly)
            if runway_months < 1:
                status = "critical"
            elif runway_months < 3:
                status = "warning"
            else:
                status = "healthy"

        breakdown = {
            "available_cash": round(available_cash, 2),
            "invested_capital": round(invested_capital, 2),
            "monthly_burn": round(monthly_burn, 2),
            "essential_burn": 0.0,
            "discretionary_burn": 0.0,
            "expected_income": round(expected_income, 2),
            "net_monthly": round(net_monthly, 2),
        }
        projection = {
            "conservative": self._project_scenario(available_cash, invested_capital, net_monthly * 0.5, annual_return_rate),
            "base": self._project_scenario(available_cash, invested_capital, net_monthly, annual_return_rate),
            "optimistic": self._project_scenario(available_cash, invested_capital, net_monthly * 1.5, annual_return_rate),
        }
        snapshot = RunwaySnapshot(
            monthly_burn=round(monthly_burn, 2),
            essential_burn=0.0,
            discretionary_burn=0.0,
            available_cash=round(available_cash, 2),
            invested_capital=round(invested_capital, 2),
            expected_monthly_income=round(expected_income, 2),
            runway_months=round(runway_months, 1) if runway_months != float("inf") else float("inf"),
            runway_days=int(runway_months * 30) if runway_months != float("inf") else -1,
            status=status,
            breakdown=breakdown,
            projection={k: {"months": v["months"], "amount": v["amount"]} for k, v in projection.items()},
        )
        return {**snapshot.__dict__, "capital_source": "user_declared"}

    def _project_scenario(
        self,
        available_cash: float,
        invested_capital: float,
        net_monthly: float,
        annual_return_rate: float,
    ) -> dict[str, Any]:
        """Project runway for a scenario."""
        if net_monthly >= 0:
            return {"months": float("inf"), "amount": float("inf")}
        total = available_cash + invested_capital
        # Simple projection: capital * (1 + monthly_return)^months + net_monthly * months >= 0
        # Simplified: runway = total / abs(net_monthly) adjusted for returns
        months = float("inf") if net_monthly >= 0 else total / abs(net_monthly)
        return {
            "months": round(months, 1) if months != float("inf") else float("inf"),
            "amount": round(available_cash + invested_capital + net_monthly * months, 2) if months != float("inf") else float("inf"),
        }


_runway_engine: RunwayEngine | None = None


def get_runway_engine() -> RunwayEngine:
    global _runway_engine
    if _runway_engine is None:
        _runway_engine = RunwayEngine()
    return _runway_engine
