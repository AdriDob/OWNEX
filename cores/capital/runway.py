"""Runway Engine — calculates financial runway based on capital, income, and expenses."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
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
    runway_months: float | None
    runway_days: int
    runway_unlimited: bool
    status: str  # healthy, warning, critical
    breakdown: dict[str, float] = field(default_factory=dict)
    projection: dict[str, dict[str, Any]] = field(default_factory=dict)
    timestamp: str = field(default_factory=lambda: datetime.now(UTC).isoformat())


class RunwayEngine:
    """Calculates financial runway based on capital, income, and expenses."""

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
        Runway is based on declared cash flow; return assumptions belong in the
        separate forecasting engine and are not treated as guaranteed liquidity.
        """
        available_cash = max(0.0, float(start_capital_usd))
        invested_capital = max(0.0, float(invested_capital_usd))
        monthly_burn = max(0.0, float(monthly_expenses_usd))
        expected_income = max(0.0, float(work_income_usd_per_month)) + max(
            0.0, float(savings_usd_per_month)
        )
        net_monthly = expected_income - monthly_burn

        if net_monthly >= 0:
            runway_months = None
            runway_unlimited = True
            status = "healthy"
        else:
            runway_months = (available_cash + invested_capital) / abs(net_monthly)
            runway_unlimited = False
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
            "conservative": self._project_scenario(
                available_cash, invested_capital, net_monthly * 0.5
            ),
            "base": self._project_scenario(
                available_cash, invested_capital, net_monthly
            ),
            "optimistic": self._project_scenario(
                available_cash, invested_capital, net_monthly * 1.5
            ),
        }
        snapshot = RunwaySnapshot(
            monthly_burn=round(monthly_burn, 2),
            essential_burn=0.0,
            discretionary_burn=0.0,
            available_cash=round(available_cash, 2),
            invested_capital=round(invested_capital, 2),
            expected_monthly_income=round(expected_income, 2),
            runway_months=round(runway_months, 1) if runway_months is not None else None,
            runway_days=int(runway_months * 30) if runway_months is not None else -1,
            runway_unlimited=runway_unlimited,
            status=status,
            breakdown=breakdown,
            projection={
                key: {
                    "months": value["months"],
                    "amount": value["amount"],
                    "unlimited": value["unlimited"],
                }
                for key, value in projection.items()
            },
        )
        return {**snapshot.__dict__, "capital_source": "user_declared"}

    def _project_scenario(
        self,
        available_cash: float,
        invested_capital: float,
        net_monthly: float,
    ) -> dict[str, Any]:
        """Return a finite JSON-safe runway projection for one cash-flow scenario."""
        if net_monthly >= 0:
            return {"months": None, "amount": None, "unlimited": True}

        total = available_cash + invested_capital
        months = total / abs(net_monthly)
        return {
            "months": round(months, 1),
            "amount": 0.0,
            "unlimited": False,
        }


_runway_engine: RunwayEngine | None = None


def get_runway_engine() -> RunwayEngine:
    global _runway_engine
    if _runway_engine is None:
        _runway_engine = RunwayEngine()
    return _runway_engine
