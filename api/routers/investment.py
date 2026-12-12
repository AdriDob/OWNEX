"""Investment API Router for OWNEX — LEGACY/DETACHED.

Uses core.investment imports (pandas/aiohttp-dependent).
Detached from api/main.py to avoid import failures; routes live
via ownex_investment_engine at /api/investment/* instead.
Kept for backward compatibility and test suites.
"""

from __future__ import annotations

import logging
import shutil
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, RootModel

from core.investment.adapters import (
    AgentFactory,
    InvestmentAdapterRegistry,
    build_agent_factory,
    build_default_registry,
)
from core.investment.adapters import build_aave_adapter as _build_aave
from core.investment.adapters import build_ibkr_adapter as _build_ibkr
from core.investment.adapters import build_alpaca_adapter as _build_alpaca
from core.investment.adapters import build_lido_adapter as _build_lido
from core.investment.adapters import build_morpho_adapter as _build_morpho
from core.investment.adapters import build_pendle_adapter as _build_pendle
from core.investment.adapters import build_polymarket_adapter as _build_polymarket
from core.investment.adapters.ccxt_adapter import CCXTAdapter as _CCXTAdapter
from core.investment.manager import get_investment_manager
from core.investment.models import get_strategy

logger = logging.getLogger("orion.api.investment")

router = APIRouter(prefix="/api/investment", tags=["investment"])

_registry: InvestmentAdapterRegistry | None = None
_agent_factory: AgentFactory | None = None


def get_registry() -> InvestmentAdapterRegistry:
    global _registry
    if _registry is None:
        _registry = build_default_registry()
    return _registry


def get_agent_factory() -> AgentFactory:
    global _agent_factory
    if _agent_factory is None:
        _agent_factory = build_agent_factory()
    return _agent_factory


class UpdateCapitalRequest(BaseModel):
    total_usd: float


class AllocatePayoutRequest(BaseModel):
    amount: float
    source: str = ""


class DeployStrategyRequest(BaseModel):
    amount: float


class UpdateConfigFlatRequest(RootModel[dict[str, Any]]):
    pass


@router.get("/snapshot")
async def get_snapshot(manager=Depends(get_investment_manager)) -> dict[str, Any]:
    snap = manager.snapshot()
    return {"success": True, "snapshot": snap.to_dict()}


@router.get("/strategies")
async def list_strategies(manager=Depends(get_investment_manager)) -> dict[str, Any]:
    strategies = manager.list_strategies()
    return {"success": True, "strategies": strategies}


@router.get("/strategies/{strategy_id}")
async def get_strategy_detail(strategy_id: str, manager=Depends(get_investment_manager)) -> dict[str, Any]:
    sdef = get_strategy(strategy_id)
    if not sdef:
        raise HTTPException(status_code=404, detail=f"Strategy {strategy_id} not found")
    from core.investment.allocation import get_allocation_controller

    ctrl = get_allocation_controller()
    alloc = ctrl.get_strategy_allocation(strategy_id)
    active = strategy_id in manager._active_strategies
    paused = manager.is_strategy_paused(strategy_id)
    deploy_info = manager._active_strategies.get(strategy_id, {})
    return {
        "success": True,
        "strategy": {
            "profile": sdef.__dict__,
            "active": active,
            "paused": paused,
            "allocation": alloc.__dict__ if alloc else {},
            "total_deployed": deploy_info.get("total_deployed", 0.0),
        },
    }


@router.post("/strategies/{strategy_id}/deploy")
async def deploy_strategy(strategy_id: str, request: DeployStrategyRequest) -> dict[str, Any]:
    if request.amount <= 0:
        raise HTTPException(status_code=400, detail="amount must be greater than zero")
    if not get_strategy(strategy_id):
        raise HTTPException(status_code=400, detail=f"Strategy {strategy_id} not found")
    manager = get_investment_manager()
    result = manager.deploy_strategy(strategy_id, request.amount)
    return {"success": result.get("success", False), "result": result}


@router.post("/strategies/{strategy_id}/pause")
async def pause_strategy(strategy_id: str) -> dict[str, Any]:
    manager = get_investment_manager()
    success = manager.pause_strategy(strategy_id)
    return {"success": True, "paused": success}


@router.post("/strategies/{strategy_id}/resume")
async def resume_strategy(strategy_id: str) -> dict[str, Any]:
    manager = get_investment_manager()
    success = manager.resume_strategy(strategy_id)
    return {"success": True, "paused": not success}


@router.get("/allocation")
async def get_allocation() -> dict[str, Any]:
    manager = get_investment_manager()
    return {"success": True, "allocation": manager.get_allocation(), "config": manager.get_config()}


@router.post("/allocation/update-capital")
async def update_capital(request: UpdateCapitalRequest) -> dict[str, Any]:
    manager = get_investment_manager()
    manager.update_total_capital(request.total_usd)
    return {"success": True, "total_capital_usd": request.total_usd}


@router.post("/allocation/allocate-payout")
async def allocate_payout(request: AllocatePayoutRequest) -> dict[str, Any]:
    if request.amount <= 0:
        raise HTTPException(status_code=400, detail="amount must be greater than zero")
    manager = get_investment_manager()
    allocation = manager.allocate_payout(request.amount, request.source)
    return {"success": True, "allocation": allocation}


@router.get("/portfolio")
async def get_portfolio(manager=Depends(get_investment_manager)) -> dict[str, Any]:
    snap = manager.snapshot()
    return snap.to_dict()


@router.get("/exposure")
async def get_exposure() -> dict[str, Any]:
    manager = get_investment_manager()
    return {"success": True, "exposure": manager.get_exposure()}


@router.get("/status")
async def get_investment_status() -> dict[str, Any]:
    manager = get_investment_manager()
    status = manager.get_status()
    provenance = manager.metrics.data_provenance()
    return {
        "success": True,
        "status": status,
        "provenance_level": provenance["level"],
        "provenance_trades": provenance["trades"],
    }


@router.get("/metrics")
async def get_investment_metrics() -> dict[str, Any]:
    manager = get_investment_manager()
    return {
        "success": True,
        "metrics": manager.get_metrics(),
        "strategy_attribution": manager.get_strategy_attribution(),
        "pnl_chart": manager.get_pnl_chart(),
    }


@router.get("/events")
async def get_investment_events(limit: int = 50) -> dict[str, Any]:
    manager = get_investment_manager()
    return {"success": True, "events": manager.get_events(limit)}


@router.post("/pause")
async def pause_all(manager=Depends(get_investment_manager)) -> dict[str, Any]:
    manager.pause_all()
    return {"success": True, "paused": True}


@router.post("/resume")
async def resume_all(manager=Depends(get_investment_manager)) -> dict[str, Any]:
    manager.resume_all()
    return {"success": True, "paused": False}


# ─── OWNEX FreqAI pilot (paper-only) ─────────────────────────────────────────


@router.get("/freqai/status")
async def freqai_status() -> dict[str, Any]:
    from core.investment.adapters.freqtrade_adapter import FreqtradeAdapter

    adapter = FreqtradeAdapter()
    strategy_path = (
        Path(__file__).resolve().parents[2]
        / "core"
        / "investment"
        / "freqtrade_user_data"
        / "strategies"
        / "OwnexFreqAIStrategy.py"
    )
    return {
        "success": True,
        "mode": "PAPER_ONLY",
        "live_trading_enabled": False,
        "freqtrade_available": shutil.which("freqtrade") is not None,
        "config_initialized": adapter._config_file.is_file(),
        "strategy_available": strategy_path.is_file(),
        "bot": adapter.get_bot_status(),
        "strategy": "OwnexFreqAIStrategy",
        "model": "LightGBMRegressor",
        "paper_capital_usdt_default": 25.0,
        "maximum_stake_usdt": 10.0,
        "exchange": "binance",
        "market": "BTC/USDT",
    }


@router.post("/freqai/initialize")
async def freqai_initialize() -> dict[str, Any]:
    from core.investment.adapters.freqtrade_adapter import FreqtradeAdapter

    adapter = FreqtradeAdapter()
    success = await adapter.initialize()
    if not success:
        raise HTTPException(status_code=500, detail="FreqAI paper initialization failed; inspect OWNEX logs")
    return {"success": True, "mode": "PAPER_ONLY", "strategy": "OwnexFreqAIStrategy", "model": "LightGBMRegressor"}


@router.post("/freqai/paper/start")
async def freqai_paper_start() -> dict[str, Any]:
    from core.investment.adapters.freqtrade_adapter import FreqtradeAdapter

    adapter = FreqtradeAdapter()
    result = await adapter.start_bot("OwnexFreqAIStrategy", dry_run=True)
    if not result.get("success"):
        raise HTTPException(status_code=503, detail=result.get("error", "FreqAI paper bot could not start"))
    return result


@router.post("/freqai/paper/stop")
async def freqai_paper_stop() -> dict[str, Any]:
    from core.investment.adapters.freqtrade_adapter import FreqtradeAdapter

    adapter = FreqtradeAdapter()
    result = await adapter.stop_bot()
    if not result.get("success"):
        raise HTTPException(status_code=409, detail=result.get("error", "No managed paper bot is running"))
    return result
