"""API endpoints for the OWNEX Investment Engine."""

from __future__ import annotations

from fastapi import APIRouter, Depends

router = APIRouter(prefix="/api/investment", tags=["investment"])

_investment_manager = None
_investment_metrics = None
_alloc_ctrl = None


def _get_manager():
    global _investment_manager
    if _investment_manager is None:
        from ownex_investment_engine.manager import get_investment_manager as _gm

        _investment_manager = _gm()
    return _investment_manager


def _get_metrics():
    global _investment_metrics
    if _investment_metrics is None:
        from ownex_investment_engine.metrics import get_investment_metrics as _gm

        _investment_metrics = _gm()
    return _investment_metrics


def _get_alloc():
    global _alloc_ctrl
    if _alloc_ctrl is None:
        from ownex_investment_engine.allocation import get_allocation_controller as _ac

        _alloc_ctrl = _ac()
    return _alloc_ctrl


@router.get("/status", response_model=None)
async def get_investment_status(
    manager=Depends(_get_manager),
):
    """Get investment status - same contract as legacy /api/investment/status."""
    from ownex_investment_engine.manager import get_investment_manager as _gm

    m = _gm() if _get_manager() is None else _get_manager()
    snap = m.snapshot()
    return {"success": True, "snapshot": snap.to_dict()}


@router.get("/metrics", response_model=None)
async def get_investment_metrics_endpoint(
    manager=Depends(_get_manager),
):
    """Get investment metrics - same contract as legacy /api/investment/metrics."""
    from ownex_investment_engine.manager import get_investment_manager as _gm

    m = _gm() if _get_manager() is None else _get_manager()
    metrics = m.metrics()
    return {"success": True, "metrics": metrics.to_dict()}


@router.get("/strategies", response_model=None)
async def list_strategies(
    manager=Depends(_get_manager),
):
    """List all available strategies - same contract as legacy /api/investment/strategies."""
    from ownex_investment_engine.manager import get_investment_manager as _gm

    m = _gm() if _get_manager() is None else _get_manager()
    strategies = m.list_strategies()
    return {"success": True, "strategies": strategies}


@router.get("/allocation", response_model=None)
async def get_allocation(
    manager=Depends(_get_manager),
):
    """Get allocation - same contract as legacy /api/investment/allocation."""
    from ownex_investment_engine.manager import get_investment_manager as _gm

    m = _gm() if _get_manager() is None else _get_manager()
    alloc = m.allocation()
    return {"success": True, "allocation": alloc.to_dict()}


@router.post("/allocation/update-capital", response_model=None)
async def update_investment_capital(
    capital: float,
    manager=Depends(_get_manager),
):
    """Update investment capital - same contract as legacy /api/investment/allocation/update-capital."""
    from ownex_investment_engine.manager import get_investment_manager as _gm

    m = _gm() if _get_manager() is None else _get_manager()
    result = m.update_capital(capital)
    return {"success": True, "result": result}


@router.post("/allocation/allocate-payout", response_model=None)
async def allocate_payout(
    manager=Depends(_get_manager),
):
    """Allocate payout - same contract as legacy /api/investment/allocation/allocate-payout."""
    from ownex_investment_engine.manager import get_investment_manager as _gm

    m = _gm() if _get_manager() is None else _get_manager()
    result = m.allocate_payout()
    return {"success": True, "result": result}


@router.get("/portfolio", response_model=None)
async def get_portfolio(
    manager=Depends(_get_manager),
):
    """Get portfolio - same contract as legacy /api/investment/portfolio."""
    from ownex_investment_engine.manager import get_investment_manager as _gm

    m = _gm() if _get_manager() is None else _get_manager()
    portfolio = m.portfolio()
    return {"success": True, "portfolio": portfolio.to_dict()}
