"""Capital API Router — endpoints for capital management features."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from cores.capital.allocation import get_allocation_engine
from cores.capital.diversification import get_diversification_engine
from cores.capital.forecasting import get_forecasting_engine
from cores.capital.risk import get_risk_engine
from cores.capital.runway import get_runway_engine
from cores.capital.user_budget import get_user_capital_budget, save_user_capital_budget

logger = logging.getLogger("ownex.api.capital")

router = APIRouter(prefix="/api/capital", tags=["capital"])


class RunwayRequest(BaseModel):
    work_income_usd_per_month: float = 0
    savings_usd_per_month: float = 0
    start_capital_usd: float = 0
    monthly_expenses_usd: float = 0
    annual_return_rate: float = 0.10
    target_monthly_usd: float = 100000


class RiskAssessmentRequest(BaseModel):
    capital_usd: float = 0
    income_sources: list[dict] = []
    platform_exposure: dict[str, float] = {}


class CapitalBudgetRequest(BaseModel):
    available_capital_usd: float = 0
    investable_capital_usd: float = 0
    monthly_budget_usd: float = 0


class AllocationRequest(BaseModel):
    available_capital: float
    runway_months: float
    risk_tolerance: str = "moderate"  # conservative, moderate, aggressive
    income_stability: str = "moderate"  # low, moderate, high
    goals: list[str] = []


class ForecastingRequest(BaseModel):
    work_income_usd_per_month: float
    savings_usd_per_month: float
    start_capital_usd: float
    annual_return_rate: float = 0.10
    target_monthly_usd: float = 100000
    horizon_months: int = 12


class DiversificationRequest(BaseModel):
    income_sources: list[dict] = []
    platform_exposure: dict[str, float] = {}


@router.get("/budget")
def read_capital_budget() -> dict[str, Any]:
    """Return only the budget explicitly declared by the user."""
    return get_user_capital_budget()


@router.put("/budget")
def update_capital_budget(req: CapitalBudgetRequest) -> dict[str, Any]:
    """Save the user's available capital, investable amount and monthly budget."""
    try:
        return save_user_capital_budget(
            available_capital_usd=req.available_capital_usd,
            investable_capital_usd=req.investable_capital_usd,
            monthly_budget_usd=req.monthly_budget_usd,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/runway")
def get_runway() -> dict[str, Any]:
    """Calculate runway from user-declared capital and budget only."""
    try:
        budget = get_user_capital_budget()
        if not budget["configured"] or budget["monthly_budget_usd"] <= 0:
            return {
                "status": "needs_user_budget",
                "message": "Ingresá tu capital disponible y tu presupuesto mensual para calcular runway.",
                "capital_source": "user_declared",
            }
        engine = get_runway_engine()
        result = engine.calculate_runway(
            start_capital_usd=budget["available_capital_usd"],
            monthly_expenses_usd=budget["monthly_budget_usd"],
        )
        return {**result, "capital_source": "user_declared"}
    except Exception as e:
        logger.exception("Runway calculation failed")
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.post("/runway")
def calculate_runway(req: RunwayRequest) -> dict[str, Any]:
    """Calculate runway with custom parameters."""
    try:
        engine = get_runway_engine()
        result = engine.calculate_runway(
            work_income_usd_per_month=req.work_income_usd_per_month,
            savings_usd_per_month=req.savings_usd_per_month,
            start_capital_usd=req.start_capital_usd,
            monthly_expenses_usd=req.monthly_expenses_usd,
            annual_return_rate=req.annual_return_rate,
            target_monthly_usd=req.target_monthly_usd,
        )
        return result
    except Exception as e:
        logger.exception("Runway calculation failed")
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.get("/risk")
def get_risk() -> dict[str, Any]:
    """Assess risk using the amount the user declares for investment."""
    try:
        budget = get_user_capital_budget()
        if not budget["configured"]:
            return {
                "status": "needs_user_budget",
                "message": "Ingresá cuánto tenés disponible para invertir.",
                "capital_source": "user_declared",
            }
        engine = get_risk_engine()
        result = engine.assess_risk(capital_usd=budget["investable_capital_usd"])
        result["capital_source"] = "user_declared"
        return result
    except Exception as e:
        logger.exception("Risk assessment failed")
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.post("/risk")
def assess_risk(req: RiskAssessmentRequest) -> dict[str, Any]:
    """Assess risk with custom parameters."""
    try:
        engine = get_risk_engine()
        result = engine.assess_risk(
            capital_usd=req.capital_usd,
            income_sources=req.income_sources,
            platform_exposure=req.platform_exposure,
        )
        return result
    except Exception as e:
        logger.exception("Risk assessment failed")
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.get("/allocation")
def get_allocation() -> dict[str, Any]:
    """Recommend allocations from the user's manually declared capital."""
    try:
        budget = get_user_capital_budget()
        if not budget["configured"]:
            return {
                "status": "needs_user_budget",
                "message": "Ingresá tu capital disponible para recibir recomendaciones.",
                "capital_source": "user_declared",
            }
        monthly_budget = budget["monthly_budget_usd"]
        runway_months = budget["available_capital_usd"] / monthly_budget if monthly_budget > 0 else float("inf")
        engine = get_allocation_engine()
        result = engine.recommend_allocation(
            available_capital=budget["investable_capital_usd"],
            runway_months=runway_months,
        )
        result["capital_source"] = "user_declared"
        result["available_capital_usd"] = budget["available_capital_usd"]
        result["investable_capital_usd"] = budget["investable_capital_usd"]
        return result
    except Exception as e:
        logger.exception("Allocation recommendation failed")
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.post("/allocation")
def recommend_allocation(req: AllocationRequest) -> dict[str, Any]:
    """Get capital allocation recommendations with custom parameters."""
    try:
        engine = get_allocation_engine()
        result = engine.recommend_allocation(
            available_capital=req.available_capital,
            runway_months=req.runway_months,
            risk_tolerance=req.risk_tolerance,
            income_stability=req.income_stability,
            goals=req.goals,
        )
        return result
    except Exception as e:
        logger.exception("Allocation recommendation failed")
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.get("/forecasting")
def get_forecasting() -> dict[str, Any]:
    """Forecast from the amount the user explicitly sets aside to invest."""
    try:
        budget = get_user_capital_budget()
        if not budget["configured"]:
            return {
                "status": "needs_user_budget",
                "message": "Ingresá cuánto tenés destinado a inversión para proyectar escenarios.",
                "capital_source": "user_declared",
            }
        engine = get_forecasting_engine()
        result = engine.forecast(start_capital_usd=budget["investable_capital_usd"])
        result["capital_source"] = "user_declared"
        return result
    except Exception as e:
        logger.exception("Forecasting failed")
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.post("/forecasting")
def forecast_capital(req: ForecastingRequest) -> dict[str, Any]:
    """Forecast capital with custom parameters."""
    try:
        engine = get_forecasting_engine()
        result = engine.forecast(
            work_income_usd_per_month=req.work_income_usd_per_month,
            savings_usd_per_month=req.savings_usd_per_month,
            start_capital_usd=req.start_capital_usd,
            annual_return_rate=req.annual_return_rate,
            target_monthly_usd=req.target_monthly_usd,
            horizon_months=req.horizon_months,
        )
        return result
    except Exception as e:
        logger.exception("Forecasting failed")
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.get("/diversification")
def get_diversification() -> dict[str, Any]:
    """Get income diversification analysis."""
    try:
        engine = get_diversification_engine()
        result = engine.analyze()
        return result
    except Exception as e:
        logger.exception("Diversification analysis failed")
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.post("/diversification")
def analyze_diversification(req: DiversificationRequest) -> dict[str, Any]:
    """Analyze income diversification with custom parameters."""
    try:
        engine = get_diversification_engine()
        result = engine.analyze(
            income_sources=req.income_sources,
            platform_exposure=req.platform_exposure,
        )
        return result
    except Exception as e:
        logger.exception("Diversification analysis failed")
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.get("/snapshot")
def capital_snapshot() -> dict[str, Any]:
    """Unified capital snapshot — single source of truth for all money."""
    from api.routers.financial_truth import capital_snapshot as financial_capital_snapshot

    return financial_capital_snapshot()
