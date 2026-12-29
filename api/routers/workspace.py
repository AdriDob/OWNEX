"""OWNEX Workspace facade — stable read-model for the new Workspace UI.

Composes existing routers/services into canonical endpoints so the frontend
does not depend on the ~150-router sprawl. Read-only v1: legacy routers are
not modified. All endpoints require a session.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import desc

from api.middleware.session_auth import require_session
from cores.events.event_bus import get_event_bus
from cores.notifications.inbox import InboxCategory
from database.db import SessionLocal
from database.models import Notification
from database.models_cycles import CycleOpportunity, CycleSyncLog

logger = logging.getLogger("ownex.api.workspace")

router = APIRouter(
    prefix="/api/workspace",
    tags=["workspace"],
    dependencies=[Depends(require_session)],
)

# ── Helpers ──────────────────────────────────────────────────────────


def _err(errors: list[str], label: str, exc: Exception) -> None:
    logger.warning("[WORKSPACE] %s failed: %s", label, exc)
    errors.append(f"{label}: {exc}")


def _finite_json(value: Any) -> Any:
    """Recursively replace non-finite floats (inf/nan) with None.

    Capital engines return ``float('inf')`` for unbounded runway, which
    strict JSON serializers reject.
    """
    import math

    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {k: _finite_json(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_finite_json(v) for v in value]
    return value


def _notification_dict(n: Notification) -> dict[str, Any]:
    ts = n.created_at
    return {
        "id": n.id,
        "category": n.category or "sistema",
        "severity": n.severity or "info",
        "priority": n.priority or "medium",
        "title": n.title,
        "body": n.message,
        "created_at": ts.isoformat() if ts else None,
        "read": n.is_read == "true",
        "archived": n.archived == "true",
        "pinned": n.pinned == "true",
        "link": n.link,
        "type": n.notification_type,
    }


# ── Health ───────────────────────────────────────────────────────────


@router.get("/health")
def workspace_health() -> dict[str, Any]:
    """Facade health: API + EventBus + scheduler + WorkBank count."""
    from api.scheduler import get_scheduler_stats
    from cores.direct_work_engine.workbank import get_workbank
    from cores.events.event_bus import get_event_bus

    bus = get_event_bus()
    workbank = get_workbank()
    return {
        "api": "ok",
        "eventbus": {
            "status": "connected",
            "handler_count": bus.handler_count(),
        },
        "scheduler": get_scheduler_stats(),
        "workbank_count": workbank.to_dict().get("total_in_bank", 0),
        "generated_at": datetime.now(UTC).isoformat(),
    }


# ── Earn ─────────────────────────────────────────────────────────────

_CREDENTIAL_STATUS = {
    "none": "public",
    "public": "public",
    "login": "needs_login",
    "api_key": "needs_api_key",
    "cookie": "needs_cookie",
    "direct_message": "manual",
}


@router.get("/earn/sources")
def earn_sources(limit: int = Query(500, ge=1, le=2000)) -> dict[str, Any]:
    """Merged normalized source status from catalog + vault + infinite engine."""
    sources: list[dict[str, Any]] = []
    errors: list[str] = []

    try:
        from cores.opportunity.sources_expansion import get_all_sources, get_credential_requirement

        for s in get_all_sources()[:limit]:
            req = get_credential_requirement(s) or {}
            kind = str(req.get("kind", "unknown"))
            category = getattr(s.category, "value", s.category)
            sources.append(
                {
                    "name": s.name,
                    "url": getattr(s, "url", "") or "",
                    "category": str(category),
                    "status": _CREDENTIAL_STATUS.get(kind, "unverified"),
                    "last_seen": s.last_verified,
                    "origin": "catalog",
                    "argentina_ok": bool(getattr(s, "argentina_ok", False)),
                    "description": getattr(s, "description", "") or "",
                    "type": getattr(s, "type", "") or "",
                    "apply_method": getattr(s, "apply_method", "") or "",
                    "quality_score": getattr(s, "quality_score", None),
                    "estimated_payout_range": getattr(s, "estimated_payout_range", "") or "",
                    "requires_account": bool(getattr(s, "requires_account", False)),
                    "requires_portfolio": bool(getattr(s, "requires_portfolio", False)),
                    "requires_interview": bool(getattr(s, "requires_interview", False)),
                    "language": getattr(s, "language", "") or "",
                    "region": getattr(s, "region", "") or "",
                    "tags": list(getattr(s, "tags", []) or []),
                    "credential_kind": kind,
                }
            )
    except Exception as exc:
        _err(errors, "catalog", exc)

    try:
        from api.routers.vault_app import VAULT_PLATFORMS

        session = SessionLocal()
        try:
            for platform in VAULT_PLATFORMS:
                last_log = (
                    session.query(CycleSyncLog)
                    .filter(CycleSyncLog.cycle_slug == "vault", CycleSyncLog.platform == platform)
                    .order_by(desc(CycleSyncLog.started_at))
                    .first()
                )
                status = last_log.status if last_log else "never_synced"
                last_seen = last_log.started_at.isoformat() if last_log and last_log.started_at else ""
                sources.append(
                    {
                        "name": platform,
                        "url": "",
                        "category": "vault",
                        "status": status,
                        "last_seen": last_seen,
                        "origin": "vault",
                        "argentina_ok": None,
                    }
                )
        finally:
            session.close()
    except Exception as exc:
        _err(errors, "vault", exc)

    try:
        from cores.financial_intelligence.infinite_source_discovery import get_infinite_source_discovery

        st = get_infinite_source_discovery().get_status()
        sources.append(
            {
                "name": "infinite_sources",
                "url": "",
                "category": "engine",
                "status": f"{st.get('total_discovered', 0)} discovered",
                "last_seen": st.get("last_scan_time") or "",
                "origin": "engine",
                "argentina_ok": None,
            }
        )
    except Exception as exc:
        _err(errors, "infinite_sources", exc)

    return {"sources": sources, "total": len(sources), "errors": errors}


def _wb_split_quarantine(
    items: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Split workbank items into (active, quarantined).

    Quarantined items are preserved in the store but must not surface as
    actionable opportunities — audits flag honeypots, dead repos and
    unverified rewards via ``item["quarantine"]``.
    """
    active = [i for i in items if not i.get("quarantine")]
    quarantined = [i for i in items if i.get("quarantine")]
    return active, quarantined


@router.get("/earn/workbank")
def earn_workbank(
    limit: int = Query(200, ge=1, le=1000),
    include_quarantined: bool = Query(False),
) -> dict[str, Any]:
    """WorkBank snapshot: persistence status + item counts by state."""
    from cores.direct_work_engine.workbank import get_workbank

    data = get_workbank().to_dict()
    all_items = data.get("items", [])
    items, quarantined = _wb_split_quarantine(all_items)
    counts: dict[str, int] = {}
    for item in items:
        state = str(item.get("status", "unknown"))
        counts[state] = counts.get(state, 0) + 1
    # A program page is not a deliverable: split ready items by record type.
    from cores.direct_work_engine.workbank import classify_record_type

    ready_by_type: dict[str, int] = {}
    for item in items:
        if item.get("status") != "ready_to_deliver":
            continue
        rtype = item.get("record_type") or classify_record_type(item.get("platform"), item.get("url"))
        ready_by_type[rtype] = ready_by_type.get(rtype, 0) + 1
    pending_payout = [
        {
            "id": i.get("id"),
            "title": i.get("title"),
            "platform": i.get("platform"),
            "reward": i.get("reward"),
            "currency": i.get("currency"),
            "url": i.get("url") or "",
        }
        for i in items
        if i.get("status") == "unpaid_evidence"
    ]
    by_class: dict[str, int] = {}
    for i in quarantined:
        qclass = str((i.get("quarantine") or {}).get("class") or "unknown")
        by_class[qclass] = by_class.get(qclass, 0) + 1
    return {
        "store_path": data.get("store_path"),
        "persistence_error": data.get("persistence_error"),
        "total": len(items),
        "counts_by_status": counts,
        "ready_to_deliver_by_record_type": ready_by_type,
        "pending_payout": {"count": len(pending_payout), "items": pending_payout[:50]},
        "progress": data.get("targets"),
        "items": items[:limit],
        "items_truncated": len(items) > limit,
        "quarantined": {
            "count": len(quarantined),
            "by_class": by_class,
            "items": quarantined
            if include_quarantined
            else [
                {
                    "id": i.get("id"),
                    "title": i.get("title"),
                    "platform": i.get("platform"),
                    "url": i.get("url"),
                    "quarantine": i.get("quarantine"),
                }
                for i in quarantined[:50]
            ],
        },
    }


@router.get("/earn/opportunities")
def earn_opportunities(limit: int = Query(50, ge=1, le=200)) -> dict[str, Any]:
    """Unified opportunity feed across the 4 existing surfaces, tagged by source."""
    feed: list[dict[str, Any]] = []
    errors: list[str] = []
    per_source: dict[str, int] = {}

    try:
        from cores.direct_work_engine.workbank import get_workbank

        count = 0
        for item in get_workbank().to_dict().get("items", [])[:limit]:
            if item.get("quarantine"):
                continue
            feed.append(
                {
                    "source": "workbank",
                    "id": item.get("id"),
                    "title": item.get("title"),
                    "platform": item.get("platform"),
                    "reward": item.get("reward"),
                    "currency": item.get("currency") or "USD",
                    "status": item.get("status"),
                    "category": item.get("category"),
                    "url": item.get("url") or "",
                    "created_at": item.get("created_at") or "",
                }
            )
            count += 1
        per_source["workbank"] = count
    except Exception as exc:
        _err(errors, "workbank", exc)

    try:
        from cores.opportunity.live_pipeline import get_live_opportunities

        count = 0
        for opp in get_live_opportunities(limit=limit):
            feed.append(
                {
                    "source": "discovery_live",
                    "id": opp.get("id"),
                    "title": opp.get("title"),
                    "platform": opp.get("platform"),
                    "reward": opp.get("reward", 0.0),
                    "currency": opp.get("currency") or "USD",
                    "status": opp.get("status"),
                    "category": opp.get("category"),
                    "url": opp.get("url") or "",
                    "created_at": opp.get("fetched_at") or "",
                }
            )
            count += 1
        per_source["discovery_live"] = count
    except Exception as exc:
        _err(errors, "discovery_live", exc)

    try:
        session = SessionLocal()
        try:
            rows = session.query(CycleOpportunity).filter(CycleOpportunity.cycle_slug == "vault").order_by(desc(CycleOpportunity.created_at)).limit(limit).all()
            count = 0
            for opp in rows:
                feed.append(
                    {
                        "source": "vault",
                        "id": opp.opportunity_id,
                        "title": opp.name,
                        "platform": opp.platform,
                        "reward": opp.reward,
                        # cycle_opportunities has no currency column: unknown stays None.
                        "currency": None,
                        "status": opp.status,
                        "category": opp.source_type or "",
                        "url": opp.url or "",
                        "created_at": opp.created_at.isoformat() if opp.created_at else "",
                    }
                )
                count += 1
            per_source["vault"] = count
        finally:
            session.close()
    except Exception as exc:
        _err(errors, "vault", exc)

    try:
        # NOTE: opportunity_intelligence.top_opportunities() expects scored
        # objects but engine.get_all() returns plain dicts — consume the
        # engine's stored entries directly and rank by reward range.
        from cores.opportunity import get_engine

        engine = get_engine()
        # Read-only facade: report stored entries; never trigger discovery
        # (discover_all performs network fetches — a mutation, not a read).
        opps = engine.get_all()
        ranked = sorted(
            opps,
            key=lambda o: (o.get("reward_max", 0) or 0) + (o.get("reward_min", 0) or 0),
            reverse=True,
        )[:limit]
        count = 0
        for opp in ranked:
            feed.append(
                {
                    "source": "opportunity_intelligence",
                    "id": opp.get("id"),
                    "title": opp.get("title"),
                    "platform": opp.get("source"),
                    "reward": opp.get("reward_max") or opp.get("reward_min") or 0,
                    "currency": opp.get("currency"),
                    "status": "discovered",
                    "category": opp.get("category"),
                    "url": opp.get("url") or "",
                    "created_at": "",
                }
            )
            count += 1
        per_source["opportunity_intelligence"] = count
    except Exception as exc:
        _err(errors, "opportunity_intelligence", exc)

    return {"opportunities": feed, "total": len(feed), "per_source": per_source, "errors": errors}


# ── Invest ───────────────────────────────────────────────────────────


def _provenance_label(provenance: str) -> str:
    from cores.ledger.provenance import DataProvenance, ProvenancedValue

    try:
        prov = DataProvenance(provenance)
    except ValueError:
        return provenance
    return ProvenancedValue(value=None, provenance=prov).display_label


@router.get("/invest/summary")
async def invest_summary() -> dict[str, Any]:
    """Normalized account cards composed from financial truth + crypto + DeFi + Atlas."""
    cards: list[dict[str, Any]] = []
    errors: list[str] = []

    try:
        from api.routers.financial_truth import get_financial_summary

        fs = get_financial_summary()
        healthy = fs.get("sync_health") == "healthy"
        provenance = "external_api" if healthy else "synced_cache"
        cards.append(
            {
                "name": "financial_truth",
                "title": " Finanzas verificadas",
                "balance": fs.get("real", fs.get("effective", 0.0)),
                "currency": "USD",
                "detail": fs,
                "provenance": provenance,
                "provenance_label": _provenance_label(provenance),
            }
        )
    except Exception as exc:
        _err(errors, "financial_truth", exc)

    try:
        from api.routers.crypto import crypto_summary

        cs = crypto_summary()
        cards.append(
            {
                "name": "crypto",
                "title": "Crypto wallets",
                "balance": cs.get("total_usd", 0.0),
                "currency": "USD",
                "detail": cs,
                "provenance": "synced_cache",
                "provenance_label": _provenance_label("synced_cache"),
            }
        )
    except Exception as exc:
        _err(errors, "crypto", exc)

    try:
        from api.routers.defi import get_summary

        ds = get_summary()
        cards.append(
            {
                "name": "defi",
                "title": "DeFi positions",
                "balance": ds.get("total_value", 0.0),
                "currency": "USD",
                "detail": ds,
                "provenance": "synced_cache",
                "provenance_label": _provenance_label("synced_cache"),
            }
        )
    except Exception as exc:
        _err(errors, "defi", exc)

    try:
        from apps.atlas.api.routers import get_portfolio

        portfolio = await get_portfolio()
        cards.append(
            {
                "name": "atlas",
                "title": "Atlas portfolio",
                "balance": portfolio.get("total_value", 0.0),
                "currency": "USD",
                "detail": portfolio,
                "provenance": "synced_cache",
                "provenance_label": _provenance_label("synced_cache"),
            }
        )
    except Exception as exc:
        _err(errors, "atlas", exc)

    return {"accounts": cards, "errors": errors, "generated_at": datetime.now(UTC).isoformat()}


# ── Invest portfolio ─────────────────────────────────────────────────


@router.get("/invest/portfolio")
def invest_portfolio() -> dict[str, Any]:
    """Investment manager snapshot + exposure + strategy count (read-only)."""
    out: dict[str, Any] = {"generated_at": datetime.now(UTC).isoformat()}
    errors: list[str] = []

    try:
        from core.investment.manager import get_investment_manager

        manager = get_investment_manager()
        snap = manager.snapshot()
        out["snapshot"] = snap.to_dict() if hasattr(snap, "to_dict") else snap
        try:
            out["exposure"] = manager.get_exposure()
        except Exception as exc:
            _err(errors, "exposure", exc)
        try:
            out["strategies"] = manager.list_strategies()
        except Exception as exc:
            _err(errors, "strategies", exc)
    except Exception as exc:
        _err(errors, "investment_manager", exc)

    out["errors"] = errors
    return out


@router.get("/invest/patrimony")
def invest_patrimony(record: bool = Query(True)) -> dict[str, Any]:
    """Unified patrimony: totals, FX with source+timestamp, distribution,
    available vs committed, history, internal transfers, unreconciled diffs.

    Internal transfers are surfaced as evidence and never counted as income.
    """
    try:
        from cores.connections.patrimony import build_patrimony

        return build_patrimony(record=record)
    except Exception as exc:
        logger.warning("[WORKSPACE] patrimony failed: %s", exc)
        raise HTTPException(status_code=503, detail=f"patrimonio no disponible: {exc}") from exc


@router.get("/invest/connections")
def invest_connections() -> dict[str, Any]:
    """Connected accounts from the Connection Manager (never returns secrets).

    Same payload as ``/api/connection-manager/accounts`` plus the domains the
    Workspace invest screen groups by (brokers AR, brokers global, wallets,
    prediction markets, fintech).
    """
    from api.routers.connection_manager import list_accounts

    payload = list_accounts()
    by_domain: dict[str, list[str]] = {}
    for account in payload.get("accounts", []):
        domain = str(account.get("domain") or "opportunity")
        by_domain.setdefault(domain, []).append(str(account.get("provider")))
    payload["by_domain"] = {k: sorted(v) for k, v in sorted(by_domain.items())}
    return payload


# ── Invest: trades / risk / lab ───────────────────────────────────────


@router.get("/invest/trades")
def invest_trades(limit: int = Query(20, ge=1, le=200)) -> dict[str, Any]:
    """Trade stats, per-strategy attribution, PnL curve and recent events.

    Read-only view over InvestmentManager — simulated/paper results are
    labeled via ``provenance`` and must never be presented as collected
    income.
    """
    out: dict[str, Any] = {"generated_at": datetime.now(UTC).isoformat()}
    errors: list[str] = []
    try:
        from core.investment.manager import get_investment_manager

        manager = get_investment_manager()
        out["status"] = manager.get_status()
        out["metrics"] = manager.get_metrics()
        try:
            out["attribution"] = manager.get_strategy_attribution()
        except Exception as exc:
            _err(errors, "attribution", exc)
        try:
            out["pnl_chart"] = manager.get_pnl_chart()
        except Exception as exc:
            _err(errors, "pnl_chart", exc)
        out["events"] = manager.get_events(limit)
        try:
            out["provenance"] = manager.metrics.data_provenance()
        except Exception as exc:
            _err(errors, "provenance", exc)
    except Exception as exc:
        _err(errors, "investment_manager", exc)
    out["errors"] = errors
    return out


@router.get("/invest/risk")
def invest_risk() -> dict[str, Any]:
    """Exposure, allocation config and global pause state (read-only)."""
    out: dict[str, Any] = {"generated_at": datetime.now(UTC).isoformat()}
    errors: list[str] = []
    try:
        from core.investment.manager import get_investment_manager

        manager = get_investment_manager()
        try:
            out["exposure"] = manager.get_exposure()
        except Exception as exc:
            _err(errors, "exposure", exc)
        try:
            out["allocation"] = manager.get_allocation()
        except Exception as exc:
            _err(errors, "allocation", exc)
        try:
            out["config"] = manager.get_config()
        except Exception as exc:
            _err(errors, "config", exc)
        try:
            status = manager.get_status()
            out["paused"] = status.get("paused")
            out["active_strategies"] = status.get("active_strategies", [])
            out["paused_strategies"] = status.get("paused_strategies", [])
        except Exception as exc:
            _err(errors, "status", exc)
    except Exception as exc:
        _err(errors, "investment_manager", exc)
    out["errors"] = errors
    return out


@router.get("/invest/lab")
def invest_lab() -> dict[str, Any]:
    """Income Lab state — honest capability report.

    The full research→evaluate→simulate→compare loop is specified in
    ``docs/architecture/OWNEX_INCOME_LAB_SPEC.md`` and still in WIP
    (``work/ownex-income-lab-*``). This endpoint reports what is REAL
    today: the strategy catalog, registered adapters and the deterministic
    MA-crossover backtest at ``POST /api/investment/backtest``.
    """
    out: dict[str, Any] = {
        "generated_at": datetime.now(UTC).isoformat(),
        "phase": "spec_wip",
        "spec": "docs/architecture/OWNEX_INCOME_LAB_SPEC.md",
        "loop_implemented": False,
        "capabilities": {
            "strategy_catalog": True,
            "ma_crossover_backtest": "POST /api/investment/backtest",
            "adapters_registered": [],
        },
    }
    errors: list[str] = []
    try:
        from api.routers.investment import get_registry

        registry = get_registry()
        out["capabilities"]["adapters_registered"] = registry.list_adapters()
    except Exception as exc:
        _err(errors, "adapters", exc)
    try:
        from core.investment.manager import get_investment_manager

        strategies = get_investment_manager().list_strategies()
        out["strategies_total"] = len(strategies)
        out["strategies"] = [
            {
                "id": s.get("id"),
                "name": s.get("name"),
                "strategy_type": s.get("strategy_type"),
                "risk_level": s.get("risk_level"),
                "active": s.get("active"),
                "paused": s.get("paused"),
            }
            for s in strategies
        ]
    except Exception as exc:
        _err(errors, "strategies", exc)
    out["errors"] = errors
    return out


@router.get("/earn/income")
def earn_income() -> dict[str, Any]:
    """Income ledger v1: reward sums by WorkBank status + revenue pipeline.

    Keeps announced vs delivered vs paid strictly separated — rewards are
    never presented as received income.
    """
    out: dict[str, Any] = {"generated_at": datetime.now(UTC).isoformat()}
    errors: list[str] = []

    try:
        from cores.direct_work_engine.workbank import get_workbank

        items = [i for i in get_workbank().to_dict().get("items", []) if not i.get("quarantine")]
        by_status: dict[str, dict[str, Any]] = {}
        currencies: dict[str, float] = {}
        for item in items:
            status = str(item.get("status", "unknown"))
            bucket = by_status.setdefault(status, {"count": 0, "reward_total": 0.0})
            bucket["count"] += 1
            reward = item.get("reward") or 0.0
            try:
                reward_f = float(reward)
            except (TypeError, ValueError):
                reward_f = 0.0
            bucket["reward_total"] = round(bucket["reward_total"] + reward_f, 2)
            cur = str(item.get("currency") or "USD")
            currencies[cur] = round(currencies.get(cur, 0.0) + reward_f, 2)
        out["workbank"] = {
            "by_status": by_status,
            "reward_by_currency": currencies,
            "note": "reward_total = recompensas anunciadas por estado, no ingresos cobrados",
        }
    except Exception as exc:
        _err(errors, "workbank_income", exc)

    try:
        from cores.revenue.pipeline import RevenuePipeline

        out["revenue_pipeline"] = RevenuePipeline().revenue_summary()
    except Exception as exc:
        _err(errors, "revenue_pipeline", exc)

    # ── Verified income ledger: PayoutRecord (confirmed = cobrado) ──
    try:
        from database.models_economic import PayoutRecord

        db = SessionLocal()
        try:
            payouts = db.query(PayoutRecord).order_by(desc(PayoutRecord.created_at)).limit(200).all()
            out["payouts"] = [
                {
                    "id": p.id,
                    "platform": p.platform,
                    "program": p.program,
                    "amount": p.amount,
                    "currency": p.currency,
                    "status": p.status,
                    "paid_at": p.paid_at.isoformat() if p.paid_at else None,
                    "created_at": p.created_at.isoformat() if p.created_at else None,
                    "external_id": p.external_id,
                }
                for p in payouts
            ]
            confirmed_by_currency: dict[str, float] = {}
            for p in payouts:
                if p.status == "confirmed":
                    confirmed_by_currency[p.currency or "USD"] = round(confirmed_by_currency.get(p.currency or "USD", 0.0) + (p.amount or 0.0), 2)
            thresholds = [1, 100, 500, 1000]
            out["milestones"] = {
                cur: [
                    {
                        "usd": t,
                        "reached": total >= t,
                        "progress_pct": round(min(100.0, total / t * 100.0), 1) if t else 0.0,
                    }
                    for t in thresholds
                ]
                for cur, total in confirmed_by_currency.items()
            }
            out["collected_by_currency"] = confirmed_by_currency
            out["milestones_note"] = (
                "Calculados exclusivamente sobre PayoutRecord con status=confirmed "
                "(ingresos cobrados y verificados). Nunca incluyen recompensas "
                "anunciadas, pendientes o aprobadas."
            )
        finally:
            db.close()
    except Exception as exc:
        _err(errors, "payouts", exc)

    # ── Rewards in review: SubmissionRecord (pending, not income) ──
    try:
        from cores.revenue.pipeline import RevenuePipeline

        out["submissions"] = RevenuePipeline().list_submissions(limit=100)
    except Exception as exc:
        _err(errors, "submissions", exc)

    out["errors"] = errors
    return out


# Delivery lifecycle states — workbank items in these states are "deliveries"
# the user must inspect/act on, grouped by pipeline stage.
_DELIVERY_STATES = {
    "preparing",
    "ready_to_apply",
    "ready_to_deliver",
    "needs_access",
    "delivered",
    "unpaid_evidence",
    "expired",
    "blocked",
    "needs_revalidation",
}

_PIPELINE_ACTIVE_STATES = {"executing", "waiting_human", "submitted", "verification"}


@router.get("/earn/deliveries")
def earn_deliveries() -> dict[str, Any]:
    """Delivery lifecycle view: workbank items + payment pipeline entries.

    Separates stages honestly — nothing here claims an external submission
    happened without the corresponding backend state.
    """
    out: dict[str, Any] = {"generated_at": datetime.now(UTC).isoformat()}
    errors: list[str] = []

    try:
        from cores.direct_work_engine.workbank import get_workbank

        bank = get_workbank()
        items = [i for i in bank.to_dict().get("items", []) if str(i.get("status", "")) in _DELIVERY_STATES and not i.get("quarantine")]
        out["workbank_items"] = [
            {
                "id": i.get("id"),
                "title": i.get("title"),
                "platform": i.get("platform"),
                "status": i.get("status"),
                "reward": i.get("reward"),
                "currency": i.get("currency"),
                "deliverables": i.get("deliverables") or [],
                "submission_url": i.get("submission_url"),
                "url": i.get("url"),
                "updated_at": i.get("updated_at"),
            }
            for i in items
        ]
        try:
            ready = bank.best_ready(limit=50)
            out["ready_to_deliver"] = [
                {
                    "id": i.id,
                    "title": i.title,
                    "platform": i.platform,
                    "reward": i.reward,
                    "deliverables": i.deliverables,
                    "url": i.url,
                }
                for i in ready
                if not i.quarantine
            ]
        except Exception as exc:
            _err(errors, "deliver_pending", exc)
    except Exception as exc:
        _err(errors, "workbank", exc)

    try:
        from cores.direct_work_engine.payment_pipeline import PaymentPipelineStore

        store = PaymentPipelineStore()
        out["pipeline"] = [
            {
                "item_id": p.item_id,
                "source": p.source,
                "state": p.state,
                "payload": p.payload,
                "updated_at": getattr(p, "updated_at", None),
            }
            for p in store.get_all()
            if p.state in _PIPELINE_ACTIVE_STATES or p.state in {"paid", "rejected"}
        ]
    except Exception as exc:
        _err(errors, "payment_pipeline", exc)

    out["errors"] = errors
    return out


@router.get("/earn/pipeline")
def earn_pipeline() -> dict[str, Any]:
    """Unified payment pipeline analytics (states, sources, conversion)."""
    try:
        from cores.direct_work_engine.payment_pipeline import get_pipeline_analytics

        return {"generated_at": datetime.now(UTC).isoformat(), **get_pipeline_analytics()}
    except Exception as exc:
        logger.warning("[WORKSPACE] earn pipeline failed: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


# ── Guided Earning (WorkBank execution) ─────────────────────────────


def _workbank_item_or_404(item_id: str) -> Any:
    from cores.direct_work_engine.workbank import get_workbank

    item = get_workbank().get_item(item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Work-bank item not found")
    return item


@router.get("/earn/next-action")
def earn_next_action() -> dict[str, Any]:
    """Single most useful next action toward first verified revenue."""
    from core.opportunity.guided_earning import next_best_action

    return next_best_action()


@router.get("/earn/workbank/{item_id}/guide")
def earn_workbank_guide(item_id: str) -> dict[str, Any]:
    """Opportunity Execution Guide: steps, URLs reales, payment guide."""
    from core.opportunity.guided_earning import build_execution_guide, get_guide_progress, start_guide

    item = _workbank_item_or_404(item_id)
    try:
        start_guide(item_id)
    except Exception as exc:
        logger.warning("[WORKSPACE] start_guide failed for %s: %s", item_id, exc)
    return build_execution_guide(item, get_guide_progress(item_id))


class SnoozeBody(BaseModel):
    hours: int = 24


class DismissBody(BaseModel):
    reason: str = ""


@router.post("/earn/workbank/{item_id}/steps/{step_id}/complete")
def earn_workbank_complete_step(item_id: str, step_id: str) -> dict[str, Any]:
    """Record owner-confirmed step completion (idempotent)."""
    from core.opportunity.guided_earning import complete_guide_step

    _workbank_item_or_404(item_id)
    try:
        return {"item_id": item_id, "progress": complete_guide_step(item_id, step_id)}
    except KeyError:
        raise HTTPException(status_code=404, detail="Work-bank item not found") from None
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None


@router.post("/earn/workbank/{item_id}/snooze")
def earn_workbank_snooze(item_id: str, body: SnoozeBody | None = None) -> dict[str, Any]:
    from core.opportunity.guided_earning import snooze_action

    _workbank_item_or_404(item_id)
    return {"item_id": item_id, "progress": snooze_action(item_id, hours=(body.hours if body else 24))}


@router.post("/earn/workbank/{item_id}/dismiss")
def earn_workbank_dismiss(item_id: str, body: DismissBody | None = None) -> dict[str, Any]:
    from core.opportunity.guided_earning import dismiss_action

    _workbank_item_or_404(item_id)
    return {"item_id": item_id, "progress": dismiss_action(item_id, reason=(body.reason if body else ""))}


# ── Agents / Devin Center ───────────────────────────────────────────


def _devin_task_dict(t: Any) -> dict[str, Any]:
    return {
        "task_id": t.task_id,
        "command_type": str(getattr(t.command_type, "value", t.command_type)),
        "prompt": t.prompt[:500] if t.prompt else "",
        "model": str(getattr(t.model, "value", t.model)),
        "status": t.status,
        "created_at": t.created_at.isoformat() if t.created_at else None,
        "completed_at": t.completed_at.isoformat() if t.completed_at else None,
        "duration_seconds": t.duration_seconds,
        "files": t.files,
        "error": t.error or None,
    }


@router.get("/agents/overview")
def agents_overview() -> dict[str, Any]:
    """Devin CLI + COPILOT + remote bridge status, composed read-only."""
    out: dict[str, Any] = {"generated_at": datetime.now(UTC).isoformat()}
    errors: list[str] = []

    try:
        from cores.ai.devin_tool import get_devin_tool

        tool = get_devin_tool()
        available = tool.check_devin_available()
        version = tool.get_devin_version() if available else None
        tasks = tool.get_recent_tasks(500)
        counts: dict[str, int] = {}
        for t in tasks:
            counts[t.status] = counts.get(t.status, 0) + 1
        out["devin"] = {
            "available": available,
            "version": version,
            "task_counts": counts,
            "recent_count": len(tasks),
        }
    except Exception as exc:
        _err(errors, "devin", exc)
        out["devin"] = {"available": False}

    try:
        from core.copilot.providers.router import get_provider_router

        prov = get_provider_router()
        out["copilot"] = {"provider_router": type(prov).__name__}
    except Exception as exc:
        _err(errors, "copilot", exc)

    try:
        from cores.remote_control.bridge import get_remote_bridge

        bridge = get_remote_bridge()
        out["remote_bridge"] = {"active_sessions": bridge.session_count}
    except Exception as exc:
        _err(errors, "remote_bridge", exc)

    out["errors"] = errors
    return out


@router.get("/agents/devin/tasks")
def agents_devin_tasks(
    status: str | None = Query(None),
    limit: int = Query(20, ge=1, le=200),
) -> dict[str, Any]:
    """Recent DevinTool tasks (in-memory store of this backend process)."""
    from cores.ai.devin_tool import get_devin_tool

    tool = get_devin_tool()
    tasks = tool.get_tasks_by_status(status) if status else tool.get_recent_tasks(limit)
    return {
        "tasks": [_devin_task_dict(t) for t in tasks[:limit]],
        "total": len(tasks),
        "note": "In-memory task store — history resets on backend restart.",
    }


@router.get("/agents/devin/models")
def agents_devin_models() -> dict[str, Any]:
    from cores.ai.devin_tool import DevinCommandType, DevinModel

    return {
        "models": [m.value for m in DevinModel],
        "command_types": [c.value for c in DevinCommandType],
    }


class DevinRunRequest(BaseModel):
    prompt: str
    command_type: str = "run"
    model: str | None = None
    files: list[str] = []
    working_dir: str | None = None
    timeout: int = 300


@router.post("/agents/devin/run")
def agents_devin_run(body: DevinRunRequest) -> dict[str, Any]:
    """Submit a Devin CLI task (executes locally — human-initiated only)."""
    if not body.prompt.strip():
        raise HTTPException(status_code=400, detail="Prompt cannot be empty")
    from cores.ai.devin_tool import DevinCommandType, DevinModel, get_devin_tool

    tool = get_devin_tool()
    if not tool.check_devin_available():
        raise HTTPException(status_code=503, detail="Devin CLI not available")
    try:
        task = tool.run_task(
            prompt=body.prompt,
            command_type=DevinCommandType(body.command_type),
            model=DevinModel(body.model) if body.model else None,
            files=body.files,
            working_dir=body.working_dir,
            timeout=body.timeout,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.warning("[WORKSPACE] devin run failed: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return {"task": _devin_task_dict(task)}


class AgentChatMessage(BaseModel):
    role: str
    content: str


class AgentChatAttachment(BaseModel):
    """Archivo adjunto al chat textual (código, documento, imagen o log).

    El contenido textual se incorpora al manifiesto del proveedor; los
    binarios (por ejemplo imágenes) viajan como base64 y se identifican por
    metadatos para conservar el contrato ``content: str`` de los proveedores.
    """

    name: str = Field(min_length=1, max_length=255)
    mime_type: str | None = None
    content: str = Field(default="", max_length=5_000_000)
    encoding: Literal["text", "base64"] = "text"
    size: int | None = Field(default=None, ge=0)


class AgentChatRequest(BaseModel):
    message: str
    history: list[AgentChatMessage] = Field(default_factory=list)
    task_type: str = "chat"
    context: str | None = None
    attachments: list[AgentChatAttachment] = Field(default_factory=list, max_length=12)


_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg", ".ico"}
_CODE_EXTENSIONS = {
    ".c",
    ".cpp",
    ".cs",
    ".css",
    ".go",
    ".h",
    ".html",
    ".java",
    ".js",
    ".jsx",
    ".kt",
    ".php",
    ".py",
    ".rb",
    ".rs",
    ".sh",
    ".sql",
    ".swift",
    ".ts",
    ".tsx",
    ".vue",
    ".xml",
    ".yaml",
    ".yml",
}
_DOCUMENT_EXTENSIONS = {".csv", ".doc", ".docx", ".md", ".pdf", ".ppt", ".pptx", ".rst", ".txt", ".xls", ".xlsx"}
_LOG_EXTENSIONS = {".log"}


def _attachment_kind(attachment: AgentChatAttachment) -> str:
    name = attachment.name.lower()
    mime = (attachment.mime_type or "").lower()
    suffix = Path(name).suffix
    if mime.startswith("image/") or suffix in _IMAGE_EXTENSIONS:
        return "imagen"
    if mime.startswith("text/x-python") or suffix in _CODE_EXTENSIONS:
        return "código"
    if suffix in _LOG_EXTENSIONS or mime in {"text/x-log", "application/x-log"}:
        return "log"
    if mime.startswith("text/") or mime in {"application/json", "application/xml"} or suffix in _DOCUMENT_EXTENSIONS:
        return "documento"
    return "archivo"


def _build_chat_user_message(message: str, attachments: list[AgentChatAttachment]) -> str:
    """Serializa adjuntos en un manifiesto textual para proveedores string-only."""
    if not attachments:
        return message
    lines = [message, "", f"Adjuntos del usuario ({len(attachments)}):"]
    for index, attachment in enumerate(attachments, start=1):
        mime = attachment.mime_type or "desconocido"
        size = f" · {attachment.size} bytes" if attachment.size is not None else ""
        lines.append(f"[{index}] {_attachment_kind(attachment)}: {attachment.name} ({mime}{size})")
        if attachment.encoding == "base64":
            lines.append(f"Contenido base64 adjunto ({len(attachment.content)} caracteres); el proveedor textual no decodifica binarios como imagen nativa.")
        else:
            lines.append("--- inicio adjunto ---")
            lines.append(attachment.content)
            lines.append("--- fin adjunto ---")
    return "\n".join(lines)


@router.post("/agents/chat")
async def agents_chat(body: AgentChatRequest) -> dict[str, Any]:
    """Chat via the COPILOT provider router (same path as /api/copilot/chat).

    Non-streaming v1; SSE streaming lands with the chat panel upgrade.
    """
    if not body.message.strip():
        raise HTTPException(status_code=400, detail="Message cannot be empty")
    try:
        from core.copilot.providers.router import get_provider_router

        router_prov = get_provider_router()
        history = [{"role": m.role, "content": m.content} for m in body.history]
        if body.context and body.context.strip():
            history = [{"role": "system", "content": body.context}] + history
        user_message = _build_chat_user_message(body.message, body.attachments)
        messages = history + [{"role": "user", "content": user_message}]
        result = await router_prov.route(task_type=body.task_type, messages=messages)
        return {
            "status": "ok" if not result.error else "error",
            "response": result.content,
            "provider": result.provider,
            "model": result.model,
            "duration_ms": result.duration_ms,
            "error": result.error,
        }
    except Exception as exc:
        logger.warning("[WORKSPACE] agents chat failed: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/agents/chat/stream")
async def agents_chat_stream(body: AgentChatRequest) -> StreamingResponse:
    """SSE streaming chat via the COPILOT provider router.

    Same contract as /api/copilot/chat/stream: ``data: <token>`` frames,
    terminated by ``data: [DONE]``.
    """
    if not body.message.strip():
        raise HTTPException(status_code=400, detail="Message cannot be empty")

    async def event_stream():
        try:
            from core.copilot.providers.router import get_provider_router

            router_prov = get_provider_router()
            history = [{"role": m.role, "content": m.content} for m in body.history]
            if body.context and body.context.strip():
                history = [{"role": "system", "content": body.context}] + history
            user_message = _build_chat_user_message(body.message, body.attachments)
            messages = history + [{"role": "user", "content": user_message}]
            async for token in router_prov.route_stream(task_type=body.task_type, messages=messages):
                yield f"data: {token}\n\n"
            if router_prov.last_stream_provider:
                yield f"data: [PROVIDER] {router_prov.last_stream_provider}\n\n"
        except Exception as exc:
            logger.warning("[WORKSPACE] agents chat stream failed: %s", exc)
            yield f"data: [ERROR] {exc}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )


# ── Remote Gateway ───────────────────────────────────────────────────


@router.get("/remote/overview")
def remote_overview(limit: int = Query(30, ge=1, le=200)) -> dict[str, Any]:
    """Remote Gateway status: bridge sessions + command audit trail (read-only)."""
    out: dict[str, Any] = {"generated_at": datetime.now(UTC).isoformat()}
    errors: list[str] = []

    try:
        from cores.remote_control.bridge import get_remote_bridge

        bridge = get_remote_bridge()
        out["sessions"] = [
            {
                "id": s.id,
                "device_id": s.device_id,
                "user_id": s.user_id,
                "created_at": s.created_at.isoformat(),
                "last_activity": s.last_activity.isoformat(),
                "active_commands": len(s.active_commands),
            }
            for s in bridge.list_sessions()
        ]
        out["session_count"] = bridge.session_count
    except Exception as exc:
        _err(errors, "bridge", exc)
        out["sessions"] = []
        out["session_count"] = 0

    try:
        commands, pending, count = _remote_command_audit(limit)
        out["commands"] = commands
        out["pending_commands"] = pending
        out["command_count"] = count
    except Exception as exc:
        _err(errors, "command_history", exc)
        out["commands"] = []
        out["pending_commands"] = 0
        out["command_count"] = 0

    out["errors"] = errors
    return out


def _remote_command_audit(limit: int) -> tuple[list[dict[str, Any]], int, int]:
    """Recent remote-command audit entries from the memory store.

    Returns (commands, pending_count, total_count)."""
    from cores.memory.system import MemoryNamespace, get_memory_store

    memory = get_memory_store()
    entries = memory.list(MemoryNamespace.CONVERSATION, tag="remote_command")
    entries.sort(key=lambda e: e.created_at, reverse=True)
    commands = []
    pending = 0
    for e in entries[:limit]:
        v = e.value or {}
        status = v.get("status", "unknown")
        if status == "pending":
            pending += 1
        commands.append(
            {
                "id": v.get("id") or e.key,
                "session_id": v.get("session_id"),
                "user_input": v.get("user_input"),
                "status": status,
                "risk_level": v.get("risk_level"),
                "requires_confirmation": v.get("requires_confirmation"),
                "created_at": v.get("created_at"),
                "completed_at": v.get("completed_at"),
            }
        )
    return commands, pending, len(entries)


# ── Audit ────────────────────────────────────────────────────────────


@router.get("/audit")
def audit_log(limit: int = Query(50, ge=1, le=500)) -> dict[str, Any]:
    """Unified audit trail: credential access + remote command history.

    Sources: ``core.credentials.vault`` JSONL audit (credential reads,
    rotations, secret reveals) and the remote-command memory store.
    """
    out: dict[str, Any] = {"generated_at": datetime.now(UTC).isoformat()}
    errors: list[str] = []

    try:
        from core.credentials.vault import get_audit_log

        out["credential_events"] = get_audit_log(limit)
    except Exception as exc:
        _err(errors, "credential_audit", exc)
        out["credential_events"] = []

    try:
        commands, pending, count = _remote_command_audit(limit)
        out["remote_commands"] = commands
        out["remote_pending"] = pending
        out["remote_command_count"] = count
    except Exception as exc:
        _err(errors, "remote_audit", exc)
        out["remote_commands"] = []
        out["remote_pending"] = 0
        out["remote_command_count"] = 0

    out["errors"] = errors
    return out


# ── Manage ───────────────────────────────────────────────────────────


@router.get("/manage/summary")
def manage_summary() -> dict[str, Any]:
    """Manage overview: unified capital snapshot + budgets + freedom progress."""
    out: dict[str, Any] = {"generated_at": datetime.now(UTC).isoformat()}
    errors: list[str] = []

    try:
        from api.routers.financial_truth import capital_snapshot

        out["capital"] = capital_snapshot()
    except Exception as exc:
        _err(errors, "capital_snapshot", exc)

    try:
        from cores.finance.store import get_finance_store

        store = get_finance_store()
        out["budgets"] = [b.to_dict() for b in store.get_all_budgets()]
        out["transaction_count"] = len(store.get_transactions(limit=10000))
    except Exception as exc:
        _err(errors, "finance_store", exc)

    try:
        from cores.finance.engine import get_finance_engine

        fp = get_finance_engine().calculate_freedom_progress()
        out["freedom"] = fp.to_dict() if hasattr(fp, "to_dict") else fp
    except Exception as exc:
        _err(errors, "freedom", exc)

    out["errors"] = errors
    return out


@router.get("/manage/transactions")
def manage_transactions(
    category: str | None = Query(None),
    limit: int = Query(50, ge=1, le=500),
) -> dict[str, Any]:
    """Recent finance transactions (read-only)."""
    from cores.finance.store import get_finance_store

    store = get_finance_store()
    txns = store.get_transactions(category=category, limit=limit)
    return {
        "transactions": [t.to_dict() for t in txns],
        "total": len(txns),
    }


@router.get("/manage/budgets")
def manage_budgets() -> dict[str, Any]:
    from cores.finance.store import get_finance_store

    store = get_finance_store()
    return {"budgets": [b.to_dict() for b in store.get_all_budgets()]}


class ManageBudgetCreate(BaseModel):
    category: str
    allocated: str
    period: str = "monthly"


@router.post("/manage/budgets")
def manage_budget_create(body: ManageBudgetCreate) -> dict[str, Any]:
    """Create or update a monthly budget for an expense category."""
    from decimal import Decimal, InvalidOperation

    from cores.finance.models import ExpenseCategory
    from cores.finance.store import get_finance_store

    try:
        category = ExpenseCategory(body.category)
    except ValueError as exc:
        valid = ", ".join(c.value for c in ExpenseCategory)
        raise HTTPException(status_code=422, detail=f"Unknown category '{body.category}'. Valid: {valid}") from exc
    try:
        allocated = Decimal(body.allocated)
    except (InvalidOperation, ValueError) as exc:
        raise HTTPException(status_code=422, detail="allocated must be a decimal string") from exc
    if allocated < 0:
        raise HTTPException(status_code=422, detail="allocated must be >= 0")
    if body.period not in {"weekly", "monthly", "yearly"}:
        raise HTTPException(status_code=422, detail="period must be weekly, monthly or yearly")

    store = get_finance_store()
    budget = store.set_budget(category, allocated, body.period)
    return {"budget": budget.to_dict()}


@router.get("/manage/ledger")
def manage_ledger(limit: int = Query(100, ge=1, le=500)) -> dict[str, Any]:
    """Canonical ledger entries (cores/ledger) for the Manage ledger view."""
    from cores.ledger import get_history

    entries = get_history(limit=limit)
    return {"entries": entries, "total": len(entries)}


@router.get("/manage/capital")
def manage_capital() -> dict[str, Any]:
    """Capital engines: runway, risk, allocation, forecast and diversification."""
    out: dict[str, Any] = {"generated_at": datetime.now(UTC).isoformat()}
    errors: list[str] = []

    capital_usd = 0.0
    cash_usd = 0.0
    try:
        from api.routers.financial_truth import capital_snapshot

        snap = capital_snapshot()
        capital_usd = float(snap.get("patrimonio_total") or 0.0)
        cash_usd = float((snap.get("liquidez") or {}).get("disponible") or 0.0)
        out["snapshot"] = {
            "patrimonio_total": capital_usd,
            "liquidez": snap.get("liquidez", {}),
            "canonical_pending_usd": snap.get("canonical_pending_usd", 0.0),
            "data_trust": snap.get("data_trust", {}),
            "objetivo_libertad": snap.get("objetivo_libertad", {}),
        }
    except Exception as exc:
        _err(errors, "capital_snapshot", exc)

    runway_months: float | None = None
    try:
        from cores.capital.runway import get_runway_engine

        runway = get_runway_engine().calculate_runway()
        runway_months = runway.get("runway_months")
        out["runway"] = _finite_json(runway)
    except Exception as exc:
        _err(errors, "capital_runway", exc)

    try:
        from cores.capital.risk import get_risk_engine

        risk = get_risk_engine().assess_risk(capital_usd=capital_usd)
        out["risk"] = _finite_json(risk)
    except Exception as exc:
        _err(errors, "capital_risk", exc)

    try:
        from cores.capital.allocation import get_allocation_engine

        allocation = get_allocation_engine().recommend_allocation(
            available_capital=cash_usd,
            runway_months=runway_months if runway_months is not None else float("inf"),
        )
        out["allocation"] = _finite_json(allocation)
    except Exception as exc:
        _err(errors, "capital_allocation", exc)

    try:
        from cores.capital.forecasting import get_forecasting_engine

        forecast = get_forecasting_engine().forecast(horizon_months=12)
        out["forecast"] = _finite_json(forecast)
    except Exception as exc:
        _err(errors, "capital_forecast", exc)

    try:
        from cores.capital.diversification import get_diversification_engine

        diversification = get_diversification_engine().analyze()
        out["diversification"] = _finite_json(diversification)
    except Exception as exc:
        _err(errors, "capital_diversification", exc)

    out["errors"] = errors
    return out


@router.get("/manage/financial-hub")
def manage_financial_hub() -> dict[str, Any]:
    """KYC, payout documents, tax notes and verification status."""
    out: dict[str, Any] = {"generated_at": datetime.now(UTC).isoformat()}
    errors: list[str] = []

    try:
        from core.financial_hub import KYCManager, VerificationTracker

        kyc = KYCManager()
        records = kyc.get_all()
        if not records:
            kyc.initialize_defaults()
            records = kyc.get_all()
        out["kyc"] = {"summary": kyc.get_summary(), "records": records}

        verification = VerificationTracker()
        out["verification"] = {
            "progress": verification.get_overall_progress(),
            "pending": verification.get_pending_verifications(),
        }
    except Exception as exc:
        _err(errors, "financial_hub_kyc", exc)

    try:
        from core.financial_hub import DocumentsChecklist

        docs = DocumentsChecklist()
        items = docs.list_all()
        if not items:
            docs.initialize_defaults()
            items = docs.list_all()
        out["documents"] = {"summary": docs.get_summary(), "items": items}
    except Exception as exc:
        _err(errors, "financial_hub_documents", exc)

    try:
        from core.financial_hub import TaxNotes

        tax = TaxNotes()
        notes = tax.list_all()
        if not notes:
            tax.initialize_defaults()
            notes = tax.list_all()
        out["tax"] = {"notes": notes}
    except Exception as exc:
        _err(errors, "financial_hub_tax", exc)

    out["errors"] = errors
    return out


@router.post("/manage/financial-hub/documents/{doc_id}/complete")
def manage_document_complete(doc_id: int) -> dict[str, Any]:
    from core.financial_hub import DocumentsChecklist

    doc = DocumentsChecklist().mark_completed(doc_id)
    if doc is None:
        raise HTTPException(status_code=404, detail=f"Document #{doc_id} not found")
    return {"document": doc}


@router.post("/manage/financial-hub/documents/{doc_id}/incomplete")
def manage_document_incomplete(doc_id: int) -> dict[str, Any]:
    from core.financial_hub import DocumentsChecklist

    doc = DocumentsChecklist().mark_incomplete(doc_id)
    if doc is None:
        raise HTTPException(status_code=404, detail=f"Document #{doc_id} not found")
    return {"document": doc}


# ── Notifications inbox ──────────────────────────────────────────────

_VALID_CATEGORIES = {c.value for c in InboxCategory}


@router.get("/notifications")
def list_notifications(
    category: str | None = Query(None),
    unread: bool | None = Query(None),
    archived: str = Query("false", pattern="^(true|false|all)$"),
    limit: int = Query(50, ge=1, le=200),
) -> dict[str, Any]:
    """Persistent in-app inbox. ``archived``: false (default) | true | all."""
    if category and category not in _VALID_CATEGORIES:
        raise HTTPException(status_code=422, detail=f"Unknown category: {category}")

    session = SessionLocal()
    try:
        query = session.query(Notification)
        if category:
            query = query.filter(Notification.category == category)
        if unread is True:
            query = query.filter(Notification.is_read != "true")
        elif unread is False:
            query = query.filter(Notification.is_read == "true")
        if archived == "true":
            query = query.filter(Notification.archived == "true")
        elif archived == "false":
            query = query.filter(Notification.archived == "false")

        rows = query.order_by(desc(Notification.pinned), desc(Notification.created_at)).limit(limit).all()
        return {"notifications": [_notification_dict(n) for n in rows], "total": len(rows)}
    finally:
        session.close()


@router.get("/notifications/stream")
async def notifications_stream(since_id: int = Query(0, ge=0)) -> StreamingResponse:
    """SSE stream of new inbox notifications (``id > since_id``).

    Frames: ``id: <notification_id>`` + ``data: <notification json>``;
    ``: keepalive`` comments while idle. The client resumes by passing the
    last seen id as ``since_id`` — pending entries are delivered on connect.
    """

    async def event_stream():
        last_id = since_id
        idle_ticks = 0
        while True:
            session = SessionLocal()
            try:
                rows = session.query(Notification).filter(Notification.id > last_id, Notification.archived != "true").order_by(Notification.id).limit(100).all()
                for n in rows:
                    last_id = n.id
                    payload = json.dumps(_notification_dict(n), default=str)
                    yield f"id: {n.id}\ndata: {payload}\n\n"
                idle_ticks = 0 if rows else idle_ticks + 1
            finally:
                session.close()
            if idle_ticks and idle_ticks % 8 == 0:
                yield ": keepalive\n\n"
            await asyncio.sleep(2)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )


@router.post("/notifications/read-all")
def mark_all_read() -> dict[str, Any]:
    session = SessionLocal()
    try:
        updated = session.query(Notification).filter(Notification.is_read != "true").update({"is_read": "true"}, synchronize_session=False)
        session.commit()
        return {"updated": updated}
    finally:
        session.close()


@router.post("/notifications/{notification_id}/{action}")
def update_notification(notification_id: int, action: str) -> dict[str, Any]:
    """``read`` marks read; ``archive``/``pin`` toggle their flag."""
    if action not in ("read", "archive", "pin"):
        raise HTTPException(status_code=404, detail="Unknown action")

    session = SessionLocal()
    try:
        row = session.query(Notification).filter(Notification.id == notification_id).first()
        if row is None:
            raise HTTPException(status_code=404, detail="Notification not found")

        if action == "read":
            row.is_read = "true"
        elif action == "archive":
            row.archived = "false" if row.archived == "true" else "true"
        else:
            row.pinned = "false" if row.pinned == "true" else "true"
        session.commit()
        return _notification_dict(row)
    finally:
        session.close()


# ── Autopilot job control (RAM/bandwidth) ────────────────────────────

_JOB_ROOTS = (
    Path.home() / ".ownex" / "makefun_autopilot" / "jobs",
    Path.home() / ".ownex" / "devbounty_autopilot" / "jobs",
    Path.home() / ".ownex" / "taskmarket" / "jobs",
    Path.home() / ".ownex" / "taskmarket_autopilot" / "jobs",
    Path.home() / ".ownex" / "security_research",
)


def _pid_alive(pid: int | None) -> bool:
    if not pid:
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _pid_is_ours(pid: int) -> bool:
    """Only allow killing processes that look like our agent workloads."""
    try:
        cmdline = Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\x00", b" ").decode(errors="ignore")
    except OSError:
        return False
    return "devin" in cmdline or "makefun" in cmdline or "autopilot" in cmdline


def _collect_jobs() -> list[dict[str, Any]]:
    """Scan autopilot job.json files across lanes with live pid status."""
    jobs: list[dict[str, Any]] = []
    for root in _JOB_ROOTS:
        if not root.is_dir():
            continue
        for jf in root.glob("*/job.json"):
            try:
                d = json.loads(jf.read_text())
            except Exception:
                continue
            pid = d.get("pid")
            jobs.append(
                {
                    "lane": root.parent.name,
                    "id": d.get("id") or jf.parent.name,
                    "title": d.get("title") or d.get("program") or jf.parent.name,
                    "status": d.get("status"),
                    "reward": d.get("reward") or d.get("reward_usd") or d.get("max_reward_usd"),
                    "pid": pid,
                    "alive": _pid_alive(pid) if isinstance(pid, int) else False,
                    "updated_at": d.get("updated_at") or d.get("finished_at"),
                }
            )
    jobs.sort(key=lambda j: (not j["alive"], str(j.get("updated_at") or "")), reverse=True)
    return jobs


@router.get("/jobs")
def list_jobs() -> dict[str, Any]:
    """Running/pending autopilot jobs across lanes, with live pid status."""
    jobs = _collect_jobs()
    return {"jobs": jobs, "running": sum(1 for j in jobs if j["alive"])}


@router.get("/agents/sessions")
def agents_sessions() -> dict[str, Any]:
    """Agent sessions: autopilot lanes + Devin + COPILOT + remote bridge.

    Each entry reports what is verifiably running right now — a lane with
    no alive pid is reported as idle, never as "working".
    """
    out: dict[str, Any] = {"generated_at": datetime.now(UTC).isoformat()}
    errors: list[str] = []
    sessions: list[dict[str, Any]] = []

    jobs = _collect_jobs()
    lanes: dict[str, list[dict[str, Any]]] = {}
    for j in jobs:
        lanes.setdefault(j["lane"], []).append(j)
    for lane, lane_jobs in sorted(lanes.items()):
        alive = [j for j in lane_jobs if j["alive"]]
        latest = lane_jobs[0]
        sessions.append(
            {
                "kind": "autopilot",
                "name": lane,
                "status": "running" if alive else "idle",
                "objective": latest.get("title"),
                "running_jobs": len(alive),
                "total_jobs": len(lane_jobs),
                "last_activity": latest.get("updated_at"),
                "latest_status": latest.get("status"),
                "reward": latest.get("reward"),
            }
        )

    try:
        from cores.ai.devin_tool import get_devin_tool

        tool = get_devin_tool()
        available = tool.check_devin_available()
        tasks = tool.get_recent_tasks(500)
        running = [t for t in tasks if t.status == "running"]
        sessions.append(
            {
                "kind": "devin",
                "name": "Devin CLI",
                "status": "available" if available else "unavailable",
                "objective": f"{len(running)} tarea(s) en ejecución" if running else "sin tareas activas",
                "running_jobs": len(running),
                "total_jobs": len(tasks),
                "version": tool.get_devin_version() if available else None,
            }
        )
    except Exception as exc:
        _err(errors, "devin", exc)

    try:
        from cores.remote_control.bridge import get_remote_bridge

        bridge = get_remote_bridge()
        sessions.append(
            {
                "kind": "remote_bridge",
                "name": "Remote Bridge (Omega→Alpha)",
                "status": "active" if bridge.session_count else "idle",
                "objective": f"{bridge.session_count} sesión(es) remota(s)",
                "running_jobs": bridge.session_count,
            }
        )
    except Exception as exc:
        _err(errors, "remote_bridge", exc)

    try:
        from core.copilot.providers.router import get_provider_router

        prov = get_provider_router()
        sessions.append(
            {
                "kind": "copilot",
                "name": "COPILOT ProviderRouter",
                "status": "ready",
                "objective": f"router: {type(prov).__name__}",
            }
        )
    except Exception as exc:
        _err(errors, "copilot", exc)

    out["sessions"] = sessions
    out["errors"] = errors
    return out


@router.get("/agents/queue")
def agents_queue(limit: int = Query(50, ge=1, le=200)) -> dict[str, Any]:
    """Execution queue state — grouped counts + most recent items.

    Read-only. The human-approval release lives at
    ``POST /api/execution-queue/{id}/approve`` and is intentionally not
    proxied here.
    """
    try:
        from core.execution_queue.models import ExecutionQueueStore

        store = ExecutionQueueStore()
        items = list(store._items.items())
        counts: dict[str, int] = {}
        for _, it in items:
            counts[it["state"]] = counts.get(it["state"], 0) + 1
        recent = [
            {
                "id": item_id,
                "state": it["state"],
                "source": (it.get("payload") or {}).get("source"),
                "last_transition": (it.get("history") or [None])[-1],
                "history_len": len(it.get("history") or []),
            }
            for item_id, it in items[:limit]
        ]
        return {
            "generated_at": datetime.now(UTC).isoformat(),
            "total": len(items),
            "counts": counts,
            "items": recent,
        }
    except Exception as exc:
        logger.warning("[WORKSPACE] agents queue failed: %s", exc)
        raise HTTPException(status_code=503, detail=f"execution queue no disponible: {exc}") from exc


_ACTIVITY_LOGS = (
    ("scheduler", Path.home() / ".ownex" / "runtime" / "scheduler_runs.jsonl"),
    ("payout_radar", Path.home() / ".ownex" / "payouts" / "radar.log"),
)


def _tail_lines(path: Path, n: int) -> list[str]:
    try:
        data = path.read_bytes()
    except OSError:
        return []
    lines = data.decode(errors="replace").splitlines()
    return lines[-n:]


@router.get("/agents/activity")
def agents_activity(lines: int = Query(20, ge=1, le=100)) -> dict[str, Any]:
    """Read-only execution monitor: scheduler runs + payout radar + newest
    autopilot build log. No shell, no command execution — tails only."""
    out: dict[str, Any] = {"generated_at": datetime.now(UTC).isoformat()}
    feeds: list[dict[str, Any]] = []

    for name, path in _ACTIVITY_LOGS:
        raw = _tail_lines(path, lines)
        if not raw:
            continue
        parsed: list[dict[str, Any]] = []
        for line in raw:
            e: dict[str, Any] = {"text": line[:500]}
            if name == "scheduler":
                try:
                    d = json.loads(line)
                    e.update(
                        {
                            "job_id": d.get("job_id"),
                            "status": d.get("status"),
                            "ts": d.get("started_at"),
                        }
                    )
                    e["text"] = f"{d.get('job_id')} → {d.get('status')}" + (f" ({d.get('error')})" if d.get("error") else "")
                except Exception:
                    pass
            parsed.append(e)
        feeds.append({"source": name, "path": str(path), "entries": parsed})

    # Newest build.log across autopilot lanes (bounded tail).
    best: tuple[float, Path] | None = None
    for root in _JOB_ROOTS:
        if not root.is_dir():
            continue
        for lf in root.glob("*/build.log"):
            try:
                mt = lf.stat().st_mtime
            except OSError:
                continue
            if best is None or mt > best[0]:
                best = (mt, lf)
    if best is not None:
        raw = _tail_lines(best[1], min(lines, 40))
        feeds.append(
            {
                "source": f"build_log:{best[1].parent.parent.parent.name}/{best[1].parent.name}",
                "path": str(best[1]),
                "entries": [{"text": ln[:500]} for ln in raw],
            }
        )

    out["feeds"] = feeds
    return out


class JobStopBody(BaseModel):
    pid: int


@router.post("/jobs/stop")
def stop_job(body: JobStopBody) -> dict[str, Any]:
    """SIGTERM an autopilot job pid. Refuses pids that don't look like ours."""
    pid = body.pid
    if not _pid_alive(pid):
        return {"stopped": False, "reason": "process not running"}
    if not _pid_is_ours(pid):
        raise HTTPException(status_code=403, detail="pid does not look like an OWNEX agent job")
    try:
        os.kill(pid, 15)
        return {"stopped": True, "pid": pid}
    except OSError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


# ── Realtime events (SSE) ─────────────────────────────────────────────

_SSE_HISTORY_LIMIT = 30
_SSE_QUEUE_MAX = 200
_SSE_HEARTBEAT_SECONDS = 15.0


@router.get("/events")
async def workspace_events(request: Request) -> StreamingResponse:
    """SSE stream of canonical EventBus events for live monitoring.

    Subscribes to the ``*`` wildcard so every published event reaches the
    Workspace. Events published from worker threads are marshalled onto the
    request loop via ``call_soon_threadsafe``. The stream replays the last
    ``_SSE_HISTORY_LIMIT`` persisted/in-memory events, then tails live ones
    with a heartbeat comment every ``_SSE_HEARTBEAT_SECONDS``.
    """
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=_SSE_QUEUE_MAX)

    def _enqueue(event: dict[str, Any]) -> None:
        try:
            queue.put_nowait(event)
        except asyncio.QueueFull:
            with contextlib.suppress(asyncio.QueueEmpty):
                queue.get_nowait()
            queue.put_nowait(event)

    def _on_event(**kwargs: Any) -> None:
        event = {
            "type": kwargs.get("event_type"),
            "priority": kwargs.get("priority", "medium"),
            "timestamp": time.time(),
            "payload": {
                k: v for k, v in kwargs.items() if k not in {"event_type", "priority"}
            },
        }
        try:
            json.dumps(event, default=str)
        except (TypeError, ValueError):
            return
        loop.call_soon_threadsafe(_enqueue, event)

    bus = get_event_bus()
    unsubscribe = bus.subscribe("*", _on_event)

    async def _stream():
        try:
            for past in bus.get_history(limit=_SSE_HISTORY_LIMIT):
                yield f"data: {json.dumps(past, default=str)}\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    event = await asyncio.wait_for(
                        queue.get(), timeout=_SSE_HEARTBEAT_SECONDS
                    )
                    yield f"data: {json.dumps(event, default=str)}\n\n"
                except TimeoutError:
                    yield ": ping\n\n"
        finally:
            unsubscribe()

    return StreamingResponse(
        _stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


# ── Platform connections (earn/security credentials) ──────────────────

# Presentation metadata per platform: ES label, category, and where to
# obtain the credential. Secret values are never returned by these
# endpoints — only field names and status.
_PLATFORM_CATALOG: dict[str, dict[str, str]] = {
    # forge — open source funding
    "algora": {"label": "Algora", "category": "forge", "how_to": "algora.io → Settings → API Keys"},
    "github": {"label": "GitHub", "category": "forge", "how_to": "github.com → Settings → Developer settings → Personal access tokens"},
    "opire": {"label": "Opire", "category": "forge", "how_to": "opire.dev → cuenta → API key"},
    "superteam": {"label": "Superteam Earn", "category": "forge", "how_to": "superteam.fun → earn → API key"},
    "issuehunt": {"label": "IssueHunt", "category": "forge", "how_to": "issuehunt.io → cuenta → API"},
    "issuehand": {"label": "IssueHunt", "category": "forge", "how_to": "issuehunt.io → cuenta → API"},
    "freelancer": {"label": "Freelancer", "category": "forge", "how_to": "freelancer.com → Settings → API"},
    "opencollective": {"label": "Open Collective", "category": "forge", "how_to": "opencollective.com → API"},
    # pulse — AI work / microtasks
    "outlier": {"label": "Outlier", "category": "pulse", "how_to": "platform.outlier.ai → API key"},
    "mindrift": {"label": "Mindrift", "category": "pulse", "how_to": "mindrift.com → API key"},
    "dataannotation": {"label": "DataAnnotation", "category": "pulse", "how_to": "dataannotation.tech → API key"},
    "remotasks": {"label": "Remotasks", "category": "pulse", "how_to": "remotasks.com → API key"},
    "freelancer_micro": {"label": "Freelancer Micro", "category": "pulse", "how_to": "freelancer.com → Settings → API"},
    "opyre_micro": {"label": "Opyre", "category": "pulse", "how_to": "opyre.com → API key"},
    "linkedin": {"label": "LinkedIn", "category": "pulse", "how_to": "LinkedIn Developer Portal → OAuth app"},
    # vault — bug bounty platforms
    "hackerone": {"label": "HackerOne", "category": "vault", "how_to": "hackerone.com → Settings → API Token"},
    "bugcrowd": {"label": "Bugcrowd", "category": "vault", "how_to": "bugcrowd.com → API credentials"},
    "intigriti": {"label": "Intigriti", "category": "vault", "how_to": "intigriti.com → API & webhooks"},
    "synack": {"label": "Synack", "category": "vault", "how_to": "platform.synack.com → API"},
    "yeswehack": {"label": "YesWeHack", "category": "vault", "how_to": "yeswehack.com → API access"},
    "immunefi": {"label": "Immunefi", "category": "vault", "how_to": "immunefi.com → API key (programa)"},
    # atlas — audit competitions
    "code4rena": {"label": "Code4rena", "category": "atlas", "how_to": "code4rena.com → API"},
    "cantina": {"label": "Cantina", "category": "atlas", "how_to": "cantina.xyz → API"},
    "sherlock": {"label": "Sherlock", "category": "atlas", "how_to": "audits.sherlock.xyz → API"},
    "codehawks": {"label": "CodeHawks", "category": "atlas", "how_to": "codehawks.cyfrin.io → API"},
}

_CATEGORY_LABELS = {
    "forge": "Forge — bounty de código abierto",
    "pulse": "Pulse — microtareas IA",
    "vault": "Vault — bug bounty",
    "atlas": "Atlas — auditorías",
}


@router.get("/earn/connections")
def earn_connections() -> dict[str, Any]:
    """Status of earn/security platform credentials (names only, never values)."""
    from core.credentials.vault import (
        REQUIRED_CREDENTIAL_FIELDS,
        get_platform_credentials,
        validate_credentials,
    )

    platforms = []
    for name, meta in _PLATFORM_CATALOG.items():
        valid, missing = validate_credentials(name)
        configured = sorted(get_platform_credentials(name).keys())
        required = REQUIRED_CREDENTIAL_FIELDS.get(name, [])
        if valid:
            status = "connected"
        elif configured:
            status = "partial"
        else:
            status = "missing"
        platforms.append(
            {
                "platform": name,
                "label": meta["label"],
                "category": meta["category"],
                "category_label": _CATEGORY_LABELS.get(meta["category"], meta["category"]),
                "how_to": meta["how_to"],
                "status": status,
                "required_fields": required,
                "missing_fields": missing,
                "configured_fields": configured,
            }
        )
    connected = sum(1 for p in platforms if p["status"] == "connected")
    return {"platforms": platforms, "connected": connected, "total": len(platforms)}


class PlatformCredentialsBody(BaseModel):
    credentials: dict[str, str] = Field(..., min_length=1)


@router.post("/earn/connections/{platform}")
def earn_connection_set(platform: str, body: PlatformCredentialsBody) -> dict[str, Any]:
    """Store credentials for an earn/security platform in the local vault.

    Values are written to ``~/.config/ownex/opportunity.env`` (chmod 600)
    and audit-logged; they are never echoed back.
    """
    from core.credentials.vault import set_platform_credential

    platform = platform.strip().lower()
    if platform not in _PLATFORM_CATALOG:
        raise HTTPException(status_code=404, detail=f"Unknown platform: {platform}")

    saved: list[str] = []
    for field, value in body.credentials.items():
        result = set_platform_credential(platform, field, value)
        if not result.get("success"):
            raise HTTPException(status_code=400, detail=result.get("error", "save failed"))
        saved.append(field)

    logger.info("[WORKSPACE] credentials set for %s: %s", platform, sorted(saved))
    return {"platform": platform, "saved": sorted(saved)}


@router.post("/earn/connections/{platform}/disconnect")
def earn_connection_disconnect(platform: str) -> dict[str, Any]:
    """Blank out all stored credentials for a platform (keeps ``*_url``)."""
    from core.credentials.vault import clear_platform_credentials

    platform = platform.strip().lower()
    if platform not in _PLATFORM_CATALOG:
        raise HTTPException(status_code=404, detail=f"Unknown platform: {platform}")
    result = clear_platform_credentials(platform)
    if not result.get("success"):
        raise HTTPException(status_code=400, detail=result.get("error", "clear failed"))
    logger.info("[WORKSPACE] credentials cleared for %s: %s", platform, result.get("cleared"))
    return {"platform": platform, "cleared": result.get("cleared", [])}


# Best-effort live validators. Only platforms with a cheap, safe public
# check are verified; everything else reports "unverified" honestly.
async def _verify_github(token: str) -> dict[str, Any]:
    import httpx

    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.get(
            "https://api.github.com/user",
            headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
        )
    if resp.status_code == 200:
        login = resp.json().get("login")
        return {"status": "valid", "detail": f"token válido (cuenta: {login})"}
    if resp.status_code in (401, 403):
        return {"status": "invalid", "detail": f"GitHub rechazó el token (HTTP {resp.status_code})"}
    return {"status": "unverified", "detail": f"GitHub respondió HTTP {resp.status_code}"}


_VERIFIERS = {"github": _verify_github}


@router.post("/earn/connections/{platform}/verify")
async def earn_connection_verify(platform: str) -> dict[str, Any]:
    """Best-effort validation of stored credentials against the platform.

    Only ``github`` has a live check today; other platforms return
    ``unverified`` — a saved key is not proof it works.
    """
    from core.credentials.vault import REQUIRED_CREDENTIAL_FIELDS, get_platform_credentials

    platform = platform.strip().lower()
    if platform not in _PLATFORM_CATALOG:
        raise HTTPException(status_code=404, detail=f"Unknown platform: {platform}")

    creds = get_platform_credentials(platform)
    required = REQUIRED_CREDENTIAL_FIELDS.get(platform) or []
    if not any(creds.get(f) for f in required):
        return {"platform": platform, "status": "missing", "detail": "sin credenciales guardadas"}

    verifier = _VERIFIERS.get(platform)
    if verifier is None:
        field = (REQUIRED_CREDENTIAL_FIELDS.get(platform) or ["api_key"])[0]
        return {
            "platform": platform,
            "status": "unverified",
            "detail": f"credencial '{field}' guardada; sin validador en vivo para esta plataforma",
        }

    token = creds.get("token") or creds.get("api_key", "")
    if not token:
        return {"platform": platform, "status": "missing", "detail": "campo de credencial vacío"}
    result = await verifier(token)
    result["platform"] = platform
    return result
