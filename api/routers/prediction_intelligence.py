"""Prediction Intelligence API — isolated paper-only strategy lab."""

from __future__ import annotations

import os
from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from cores.connections import permissions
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
from cores.prediction_intelligence.providers.limitless import (
    LimitlessPublicDataClient,
    ProviderResponseError,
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
    yes_asks: list[BookLevel] = Field(default_factory=list)
    no_asks: list[BookLevel] = Field(default_factory=list)
    snapshot_id: str | None = Field(default=None, min_length=36, max_length=36)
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
    return model.model_dump()


def _persist(strategy: str, request: BaseModel, result: dict[str, object]) -> dict[str, object]:
    scenario = {
        "scenario_id": str(uuid4()),
        "created_at": datetime.now(UTC).isoformat(),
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


def _limitless_runtime_status() -> dict[str, object]:
    """Compute the fail-closed state of the optional public data connector."""
    legal_review_approved = os.getenv("OWNEX_PREDICTION_LIMITLESS_LEGAL_REVIEW_APPROVED", "0") == "1"
    try:
        permission_mode = str(permissions.get_mode("limitless"))
        public_data_allowed = permissions.allows("limitless", permissions.Capability.PUBLIC_DATA_READ)
    except Exception:
        permission_mode = "DISCONNECTED"
        public_data_allowed = False

    enabled = legal_review_approved and public_data_allowed
    if not legal_review_approved:
        reason = "Bloqueado: falta revisión legal de elegibilidad para Argentina."
    elif not public_data_allowed:
        reason = "Bloqueado: la conexión Limitless no tiene permiso READ_ONLY/PUBLIC_DATA_READ."
    else:
        reason = "Solo lectura pública habilitada; no existe ejecución ni conexión de wallet."

    return {
        "provider": "limitless",
        "enabled": enabled,
        "mode": "READ_ONLY" if enabled else "READ_ONLY_PENDING_REVIEW",
        "legal_review_approved": legal_review_approved,
        "permission_mode": permission_mode,
        "public_data_read_enabled": enabled,
        "live_orders_enabled": False,
        "funds_transfer_enabled": False,
        "withdraw_enabled": False,
        "reason": reason,
    }


def _require_limitless_read_only() -> None:
    status = _limitless_runtime_status()
    if not status["enabled"]:
        raise HTTPException(status_code=403, detail=str(status["reason"]))


def _limitless_client() -> LimitlessPublicDataClient:
    _require_limitless_read_only()
    return LimitlessPublicDataClient(enabled=True)


@router.get("/status")
def prediction_intelligence_status() -> dict[str, object]:
    limitless_status = _limitless_runtime_status()
    provider_policies = list_provider_policies()
    for provider in provider_policies:
        if provider.get("id") == "limitless":
            provider["mode"] = limitless_status["mode"]
            provider["public_data_read"] = limitless_status["public_data_read_enabled"]
            provider["reason"] = limitless_status["reason"]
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
        "limitless_read_only": limitless_status,
        "bots": [
            {
                "id": "complete_set_arbitrage",
                "label": "Complete-Set Arbitrage",
                "state": "PAPER_SIMULATION_READY",
                "automated": False,
                "live_orders_enabled": False,
                "input_mode": "MANUAL_OR_APPROVED_READ_ONLY_SNAPSHOT",
            },
            {
                "id": "market_making",
                "label": "Market Making",
                "state": "PAPER_SIMULATION_READY",
                "automated": False,
                "live_orders_enabled": False,
                "input_mode": "MANUAL_OR_APPROVED_READ_ONLY_SNAPSHOT",
            },
        ],
        "providers": provider_policies,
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
    data = request.model_dump()
    store = get_prediction_scenario_store()

    if request.snapshot_id:
        # A Limitless snapshot must be resolved from OWNEX's private append-only
        # store. Client-provided book levels, market id and captured timestamp
        # are deliberately ignored for this path.
        snapshot = store.find_market_snapshot(request.snapshot_id)
        if snapshot is None:
            raise HTTPException(status_code=404, detail="El snapshot local no existe o no es elegible para simulación.")
        raw_hash = snapshot.get("raw_response_sha256")
        if (
            not isinstance(raw_hash, str)
            or len(raw_hash) != 64
            or snapshot.get("source_freshness") != "UNKNOWN"
            or snapshot.get("source_timestamp_status") != "NOT_PROVIDED_BY_ORDERBOOK_ENDPOINT"
        ):
            raise HTTPException(status_code=422, detail="La procedencia del snapshot guardado no supera la validación.")
        try:
            yes_levels = [BookLevel.model_validate(item).model_dump() for item in snapshot.get("yes_asks", [])]
            no_levels = [BookLevel.model_validate(item).model_dump() for item in snapshot.get("no_asks", [])]
            captured_at = datetime.fromisoformat(str(snapshot["captured_at"]))
        except (KeyError, TypeError, ValueError) as exc:
            raise HTTPException(status_code=422, detail="El snapshot guardado está incompleto o dañado.") from exc
        if not yes_levels or not no_levels:
            raise HTTPException(status_code=422, detail="El snapshot guardado no contiene profundidad ask en ambas piernas.")

        data["market_id"] = f"limitless:{snapshot.get('market_slug', '')}"
        data["captured_at"] = captured_at
        data["source_snapshot_sha256"] = raw_hash
        data["yes_asks"] = yes_levels
        data["no_asks"] = no_levels
        data["source_provider"] = "limitless"
        data["snapshot_id"] = request.snapshot_id
        data["source_timestamp_status"] = "NOT_PROVIDED_BY_ORDERBOOK_ENDPOINT"
        data["source_freshness"] = "UNKNOWN"
    else:
        if not request.yes_asks or not request.no_asks:
            raise HTTPException(status_code=422, detail="Ingresá profundidad YES y NO o elegí un snapshot local guardado.")
        data["yes_asks"] = [item.model_dump() for item in request.yes_asks]
        data["no_asks"] = [item.model_dump() for item in request.no_asks]
        data["source_provider"] = "manual_snapshot"
        data["source_timestamp_status"] = "USER_SUPPLIED_TIMESTAMP"
        data["source_freshness"] = "UNKNOWN"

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
    data = request.model_dump()
    data["fee_schedule_verified"] = False
    data["rebate_schedule_verified"] = False
    data["gas_estimate_verified"] = False
    try:
        result = simulate_market_making(data)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    scenario = _persist("market_making", request, result)
    return {"success": True, "scenario": scenario}


@router.get("/providers/limitless/snapshots")
def list_limitless_saved_snapshots(limit: int = 25) -> dict[str, object]:
    """Read locally persisted provider snapshots without contacting the venue."""
    if limit < 1 or limit > 200:
        raise HTTPException(status_code=400, detail="limit must be between 1 and 200")
    items = get_prediction_scenario_store().recent_market_snapshots(limit)
    snapshots = [{key: value for key, value in item.items() if key != "raw_payload"} for item in items]
    return {
        "success": True,
        "count": len(snapshots),
        "snapshots": snapshots,
        "provider_contacted": False,
        "live_orders_enabled": False,
    }


@router.get("/providers/limitless/markets")
def list_limitless_active_clob_markets(limit: int = 10, page: int = 1) -> dict[str, object]:
    """Fetch public CLOB metadata only after both external and OWNEX gates pass."""
    client = _limitless_client()
    try:
        data = client.list_active_clob_markets(limit=limit, page=page)
        return {"success": True, **data, "live_orders_enabled": False}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Limitless public market-data request failed") from exc
    finally:
        client.close()


@router.post("/providers/limitless/capture/{slug}")
def capture_limitless_clob_snapshot(slug: str) -> dict[str, object]:
    """Capture one read-only CLOB snapshot, hash its raw response and persist it."""
    client = _limitless_client()
    try:
        snapshot = client.get_orderbook(slug)
        snapshot["snapshot_id"] = str(uuid4())
        get_prediction_scenario_store().append_market_snapshot(snapshot)
        public_snapshot = {key: value for key, value in snapshot.items() if key != "raw_payload"}
        return {"success": True, "snapshot": public_snapshot, "live_orders_enabled": False}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ProviderResponseError as exc:
        raise HTTPException(status_code=502, detail="Limitless returned an unsupported orderbook schema") from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Limitless read-only orderbook capture failed") from exc
    finally:
        client.close()
