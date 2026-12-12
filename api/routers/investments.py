"""API endpoints for the OWNEX Investment Engine (v2).

Mounted at ``/api/investment-v2`` — the legacy ``api.routers.investment``
keeps ownership of ``/api/investment`` until every batch below is green.

Contract rule: each v2 endpoint returns the SAME JSON shape as its legacy
counterpart, so the frontend can be switched per-endpoint without a data
adapter. No broker orders are placed here: capital updates and payout
allocation are internal accounting only.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

router = APIRouter(prefix="/api/investment-v2", tags=["investment-v2"])

_investment_manager = None


def _get_manager():
    global _investment_manager
    if _investment_manager is None:
        from ownex_investment_engine.manager import get_investment_manager as _gm

        _investment_manager = _gm()
    return _investment_manager


class UpdateCapitalRequest(BaseModel):
    total_usd: float


class AllocatePayoutRequest(BaseModel):
    amount: float
    source: str = ""


@router.get("/status", response_model=None)
async def get_investment_status(manager=Depends(_get_manager)) -> dict[str, Any]:
    """Legacy contract: status + data-provenance declaration."""
    provenance = manager.metrics.data_provenance()
    return {
        "success": True,
        "status": manager.get_status(),
        "provenance_level": provenance["level"],
        "provenance_trades": provenance["trades"],
    }


@router.get("/metrics", response_model=None)
async def get_investment_metrics(manager=Depends(_get_manager)) -> dict[str, Any]:
    """Legacy contract: consolidated metrics + attribution + P&L chart."""
    return {
        "success": True,
        "metrics": manager.get_metrics(),
        "strategy_attribution": manager.get_strategy_attribution(),
        "pnl_chart": manager.get_pnl_chart(),
    }


@router.get("/strategies", response_model=None)
async def list_strategies(manager=Depends(_get_manager)) -> dict[str, Any]:
    """Legacy contract: list all available strategies."""
    return {"success": True, "strategies": manager.list_strategies()}


@router.get("/allocation", response_model=None)
async def get_allocation(manager=Depends(_get_manager)) -> dict[str, Any]:
    """Legacy contract: current allocation plus its config."""
    return {
        "success": True,
        "allocation": manager.get_allocation(),
        "config": manager.get_config(),
    }


@router.post("/allocation/update-capital", response_model=None)
async def update_capital(
    request: UpdateCapitalRequest,
    manager=Depends(_get_manager),
) -> dict[str, Any]:
    """Legacy contract: set total investment capital (internal accounting)."""
    manager.update_total_capital(request.total_usd)
    return {"success": True, "total_capital_usd": request.total_usd}


@router.post("/allocation/allocate-payout", response_model=None)
async def allocate_payout(
    request: AllocatePayoutRequest,
    manager=Depends(_get_manager),
) -> dict[str, Any]:
    """Legacy contract: allocate a payout into investment capital."""
    if request.amount <= 0:
        raise HTTPException(status_code=400, detail="amount must be greater than zero")
    allocation = manager.allocate_payout(request.amount, request.source)
    return {"success": True, "allocation": allocation}


@router.get("/portfolio", response_model=None)
async def get_portfolio(manager=Depends(_get_manager)) -> dict[str, Any]:
    """Legacy contract: portfolio snapshot returned unwrapped."""
    return manager.snapshot().to_dict()
