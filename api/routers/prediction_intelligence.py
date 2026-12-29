"""Prediction Intelligence API — isolated paper-only strategy lab."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from cores.prediction_intelligence.engine import (
    DEFAULT_PAPER_BUDGET_USD,
    MAX_PAPER_CAPITAL_USD,
    simulate_complete_set,
    simulate_market_making,
)
from cores.prediction_intelligence.policy import (
    FUNDS_TRANSFER_ENABLED,
    LIVE_ORDER_ENABLED,
    WITHDRAW_ENABLED,
    list_provider_policies,
)
from cores.prediction_intelligence.store import get_prediction_scenario_store

router = APIRouter(prefix="/api/prediction-intelligence", tags=["prediction-intelligence"])


class BookLevel(BaseModel):
    price: Decimal = Field(gt=Decimal("0"), lt=Decimal("1"))
    size: Decimal = Field(gt=Decimal("0"))


class CompleteSetSimulationRequest(BaseModel):
    market_id: str = Field(min_length=1, max_length=160)
    captured_at: datetime
    requested_quantity: Decimal = Field(gt=Decimal("0"))
    budget_usd: Decimal = Field(default=DEFAULT_PAPER_BUDGET_USD, gt=Decimal("0"), le=MAX_PAPER_CAPITAL_USD)
    yes_asks: list[BookLevel]
    no_asks: list[BookLevel]
    yes_fill_ratio: Decimal = Field(ge=Decimal("0"), le=Decimal("1"))
    no_fill_ratio: Decimal = Field(ge=Decimal("0"), le=Decimal("1"))
    fee_rate_bps: Decimal = Field(ge=Decimal("0"), le=Decimal("5000"))
    gas_usd: Decimal = Field(ge=Decimal("0"), le=MAX_PAPER_CAPITAL_USD)


class MarketMakingSimulationRequest(BaseModel):
    market_id: str = Field(min_length=1, max_length=160)
    captured_at: datetime
    filled_notional_usd: Decimal = Field(gt=Decimal("0"), le=MAX_PAPER_CAPITAL_USD)
    round_trip_spread_bps: Decimal = Field(ge=Decimal("0"), le=Decimal("5000"))
    total_fee_bps: Decimal = Field(ge=Decimal("0"), le=Decimal("5000"))
    rebate_bps: Decimal = Field(ge=Decimal("0"), le=Decimal("5000"))
    adverse_selection_bps: Decimal = Field(ge=Decimal("0"), le=Decimal("5000"))
    gas_usd: Decimal = Field(ge=Decimal("0"), le=MAX_PAPER_CAPITAL_USD)
    evidence_kind: Literal["ASSUMPTION", "REPLAY_OBSERVED"] = "ASSUMPTION"
    evidence_reference: str = Field(default="", max_length=500)


def _serialized_input(model: BaseModel) -> dict[str, object]:
    return model.dict()


def _persist(strategy: str, request: BaseModel, result: dict[str, object]) -> dict[str, object]:
    scenario = {
        "scenario_id": str(uuid4()),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "mode": "PAPER_ONLY",
        "strategy": strategy,
        "input": _serialized_input(request),
        "result": result,
        "live_order_enabled": False,
    }
    try:
        get_prediction_scenario_store().append(scenario)
    except OSError as exc:
        raise HTTPException(status_code=500, detail="No se pudo persistir el escenario de simulación") from exc
    return scenario


@router.get("/status")
def prediction_intelligence_status() -> dict[str, object]:
    return {
        "success": True,
        "mode": "PAPER_ONLY",
        "live_order_enabled": LIVE_ORDER_ENABLED,
        "funds_transfer_enabled": FUNDS_TRANSFER_ENABLED,
        "withdraw_enabled": WITHDRAW_ENABLED,
        "default_paper_budget_usd": str(DEFAULT_PAPER_BUDGET_USD),
        "max_paper_capital_usd": str(MAX_PAPER_CAPITAL_USD),
        "connected_market_data_providers": [],
        "automated_bots_running": 0,
        "bots": [
            {
                "id": "complete_set_arbitrage",
                "label": "Complete-Set Arbitrage",
                "state": "PAPER_SIMULATION_READY",
                "automated": False,
                "live_orders_enabled": False,
                "input_mode": "MANUAL_MARKET_SNAPSHOT",
            },
            {
                "id": "market_making",
                "label": "Market Making",
                "state": "PAPER_SIMULATION_READY",
                "automated": False,
                "live_orders_enabled": False,
                "input_mode": "MANUAL_REPLAY_OR_SNAPSHOT",
            },
        ],
        "providers": list_provider_policies(),
        "disclaimer": "El presupuesto indicado es un límite de simulación, no saldo real, depósito ni capital conectado.",
    }


@router.get("/scenarios")
def list_prediction_scenarios(limit: int = 50) -> dict[str, object]:
    if limit < 1 or limit > 200:
        raise HTTPException(status_code=400, detail="limit must be between 1 and 200")
    items = get_prediction_scenario_store().recent(limit)
    return {"success": True, "count": len(items), "scenarios": items}


@router.post("/simulate/complete-set")
def simulate_complete_set_route(request: CompleteSetSimulationRequest) -> dict[str, object]:
    data = request.dict()
    data["yes_asks"] = [item.dict() for item in request.yes_asks]
    data["no_asks"] = [item.dict() for item in request.no_asks]
    # The API has no trusted fee/gas oracle or evidence verifier yet. Ignore
    # client claims and fail closed until a future provider verifier exists.
    data["fee_schedule_verified"] = False
    data["gas_estimate_verified"] = False
    try:
        result = simulate_complete_set(data)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    scenario = _persist("complete_set_arbitrage", request, result)
    return {"success": True, "scenario": scenario}


@router.post("/simulate/market-making")
def simulate_market_making_route(request: MarketMakingSimulationRequest) -> dict[str, object]:
    data = request.dict()
    # Caller-provided booleans are deliberately not part of the request
    # contract; costs stay unverified until source-backed verification exists.
    data["fee_schedule_verified"] = False
    data["rebate_schedule_verified"] = False
    data["gas_estimate_verified"] = False
    try:
        result = simulate_market_making(data)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    scenario = _persist("market_making", request, result)
    return {"success": True, "scenario": scenario}
