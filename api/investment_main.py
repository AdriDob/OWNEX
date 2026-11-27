"""Mount investment engine routes onto the main FastAPI application.

This module is imported by ``desktop/native/services/backend.py`` during
backend startup so that ``/api/investment/*`` endpoints become available
 alongside the existing ``/api/*`` routes.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, FastAPI

from ownex_investment_engine import (
    get_investment_manager,
    get_investment_metrics,
    get_strategy,
    get_all_strategies,
)
from ownex_investment_engine.allocation import get_allocation_controller

logger = logging.getLogger("orion.api.investment-router")


def mount_investment_routes(app: FastAPI) -> None:
    """Mount all investment engine endpoints onto the given FastAPI app.

    The routes are prefixed internally by each router (e.g. ``/api/investment/...``),
    but we also add a top-level ``/api/investment`` prefix here for consistency
    with the rest of the OWNEX API surface.
    """

    # ── Build a minimal investment router ────────────────────────────────

    investment_router = APIRouter(prefix="/api/investment", tags=["investment"])

    # ── Global manager (lazy, thread‑safe) ───────────────────────────────

    _manager: any = None
    _metrics: any = None
    _alloc_ctrl: any = None

    def _get_manager():
        global _manager
        if _manager is None:
            from ownex_investment_engine.manager import get_investment_manager as _gm

            _manager = _gm()
        return _manager

    def _get_metrics():
        global _metrics
        if _metrics is None:
            from ownex_investment_engine.metrics import get_investment_metrics as _gm

            _metrics = _gm()
        return _metrics

    def _get_alloc():
        global _alloc_ctrl
        if _alloc_ctrl is None:
            from ownex_investment_engine.allocation import get_allocation_controller as _ac

            _alloc_ctrl = _ac()
        return _alloc_ctrl

    # ── Health ──────────────────────────────────────────────────────────

    @investment_router.get("/health", include_in_schema=False)
    async def health_check() -> dict[str, str]:
        return {"status": "healthy", "service": "investment-engine"}

    # ── Strategies ──────────────────────────────────────────────────────

    @investment_router.get("/strategies", include_in_schema=False)
    async def list_strategies() -> dict[str, Any]:
        manager = _get_manager()
        strategies = manager.list_strategies()
        return {"success": True, "strategies": strategies}

    @investment_router.get("/strategies/{strategy_id}", include_in_schema=False)
    async def get_strategy_detail(strategy_id: str) -> dict[str, Any]:
        from core.investment.models import get_strategy as _get_strategy

        sdef = _get_strategy(strategy_id)
        if not sdef:
            from fastapi import HTTPException

            raise HTTPException(status_code=404, detail=f"Strategy {strategy_id} not found")
        ctrl = _get_alloc()
        alloc = ctrl.get_strategy_allocation(strategy_id)
        active = strategy_id in _manager._active_strategies
        paused = _manager.is_strategy_paused(strategy_id)
        deploy_info = _manager._active_strategies.get(strategy_id, {})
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

    # ── Strategy Actions ────────────────────────────────────────────────

    @investment_router.post("/strategies/{strategy_id}/deploy", include_in_schema=False)
    async def deploy_strategy(strategy_id: str, amount: float) -> dict[str, Any]:
        if amount <= 0:
            from fastapi import HTTPException

            raise HTTPException(status_code=400, detail="amount must be greater than zero")
        if not get_strategy(strategy_id):
            from fastapi import HTTPException

            raise HTTPException(status_code=400, detail=f"Strategy {strategy_id} not found")
        manager = _get_manager()
        result = manager.deploy_strategy(strategy_id, amount)
        return {"success": result.get("success", False), "result": result}

    @investment_router.post("/strategies/{strategy_id}/pause", include_in_schema=False)
    async def pause_strategy(strategy_id: str) -> dict[str, Any]:
        manager = _get_manager()
        success = manager.pause_strategy(strategy_id)
        return {"success": True, "paused": success}

    @investment_router.post("/strategies/{strategy_id}/resume", include_in_schema=False)
    async def resume_strategy(strategy_id: str) -> dict[str, Any]:
        manager = _get_manager()
        success = manager.resume_strategy(strategy_id)
        return {"success": True, "paused": not success}

    # ── Allocation ──────────────────────────────────────────────────────

    @investment_router.get("/allocation", include_in_schema=False)
    async def get_allocation() -> dict[str, Any]:
        manager = _get_manager()
        return {
            "success": True,
            "allocation": manager.get_allocation(),
            "config": manager.get_config(),
        }

    @investment_router.post("/allocation/update-capital", include_in_schema=False)
    async def update_capital(total_usd: float) -> dict[str, Any]:
        manager = _get_manager()
        manager.update_total_capital(total_usd)
        return {"success": True, "total_capital_usd": total_usd}

    @investment_router.post("/allocation/allocate-payout", include_in_schema=False)
    async def allocate_payout(amount: float, source: str = "") -> dict[str, Any]:
        if amount <= 0:
            from fastapi import HTTPException

            raise HTTPException(status_code=400, detail="amount must be greater than zero")
        manager = _get_manager()
        allocation = manager.allocate_payout(amount, source)
        return {"success": True, "allocation": allocation}

    # ── Portfolio ────────────────────────────────────────────────────────

    @investment_router.get("/portfolio", include_in_schema=False)
    async def get_portfolio() -> dict[str, Any]:
        manager = _get_manager()
        snap = manager.snapshot()
        return {"success": True, "portfolio": snap.to_dict()}

    @investment_router.get("/exposure", include_in_schema=False)
    async def get_exposure() -> dict[str, Any]:
        manager = _get_manager()
        return {"success": True, "exposure": manager.get_exposure()}

    # ── System ────────────────────────────────────────────────────────────

    @investment_router.get("/status", include_in_schema=False)
    async def get_investment_status() -> dict[str, Any]:
        manager = _get_manager()
        status = manager.get_status()
        provenance = manager.metrics.data_provenance()
        return {
            "success": True,
            "status": status,
            "provenance_level": provenance["level"],
            "provenance_trades": provenance["trades"],
        }

    @investment_router.get("/metrics", include_in_schema=False)
    async def get_investment_metrics_endpoint() -> dict[str, Any]:
        manager = _get_manager()
        metrics = manager.get_metrics()
        pnl_chart = manager.get_pnl_chart()
        return {
            "success": True,
            "metrics": metrics,
            "strategy_attribution": manager.get_strategy_attribution(),
            "pnl_chart": pnl_chart,
        }

    @investment_router.get("/events", include_in_schema=False)
    async def get_investment_events(limit: int = 50) -> dict[str, Any]:
        manager = _get_manager()
        events = manager.get_events(limit)
        return {"success": True, "events": events}

    @investment_router.post("/pause", include_in_schema=False)
    async def pause_all() -> dict[str, Any]:
        manager = _get_manager()
        manager.pause_all()
        return {"success": True, "paused": True}

    @investment_router.post("/resume", include_in_schema=False)
    async def resume_all() -> dict[str, Any]:
        manager = _get_manager()
        manager.resume_all()
        return {"success": True, "paused": False}

    @investment_router.post("/max-revenue", include_in_schema=False)
    async def activate_max_revenue() -> dict[str, Any]:
        manager = _get_manager()
        return {"success": True, "result": manager.activate_max_revenue_mode()}

    @investment_router.post("/config", include_in_schema=False)
    async def update_config(total_usd: float) -> dict[str, Any]:
        manager = _get_manager()
        manager.update_total_capital(total_usd)
        return {"success": True, "config": manager.get_config()}

    # ── Include the sub-router into the app ─────────────────────────────

    app.include_router(investment_router)

    logger.info("Investment Engine routes mounted successfully")
