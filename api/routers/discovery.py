"""Discovery router — bounty program discovery endpoints."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from cores.bounty_scraper.changes import get_change_tracker
from cores.bounty_scraper.monitor import get_discovery_monitor
from cores.bounty_scraper.scraper import BountyScraper

logger = logging.getLogger("ownex.api.discovery")
router = APIRouter(prefix="/api/discovery", tags=["discovery"])

_scraper = BountyScraper()


class ImportRequest(BaseModel):
    auto_recon: bool = False


class ImportAllRequest(BaseModel):
    platform: str | None = None


class ScanDomainsRequest(BaseModel):
    domains: list[str] = []


class SourceVerificationRequest(BaseModel):
    honeypot_pass: str
    funding_verified: str
    eligibility_verified: str


class SourceActivationRequest(BaseModel):
    approval_note: str


def _source_registry():
    from core.opportunity.source_discovery import SourceDiscoveryRegistry

    return SourceDiscoveryRegistry()


@router.get("/sources/candidates")
def list_source_candidates(limit: int = Query(100, ge=1, le=500)):
    """List persistent meta-discovery candidates and their lifecycle."""
    registry = _source_registry()
    candidates = registry.list(limit=limit)
    return {
        "candidates": [item.to_dict() for item in candidates],
        "total": len(candidates),
        "quarantined": registry.quarantined,
        "enabled_feeds": ["github_topic_search"],
        "unsupported_feeds": ["mcp_registries", "agent_bounty_feed", "ard_registries", "x402_facilitators"],
    }


@router.get("/sources/adaptation")
def source_adaptation_summary():
    """Catalog vs operational adaptation levels for curated sources."""
    from cores.opportunity.source_adaptation import catalog_adaptation_summary

    return catalog_adaptation_summary()


@router.get("/sources/families")
def source_family_summary():
    """Level-2 source family coverage across the deduplicated catalog."""
    from cores.opportunity.source_families import catalog_family_summary

    return catalog_family_summary()


@router.get("/sources/overview")
def source_catalog_overview():
    """Combined catalog adaptation + family coverage for Command Center."""
    from cores.opportunity.source_adaptation import catalog_adaptation_summary
    from cores.opportunity.source_families import catalog_family_summary

    return {
        "adaptation": catalog_adaptation_summary(),
        "families": catalog_family_summary(),
    }


@router.get("/sources/onboarding")
def source_onboarding_guide(limit: int = Query(200, ge=1, le=1000)):
    """Credential + payment setup guide for the expanded source catalog.

    Tells the frontend exactly which personal data (logins, API keys,
    cookies) each gated source needs before real work can be fetched —
    nothing is hardcoded; the user configures it manually.
    """
    from collections import Counter

    from cores.opportunity.sources_expansion import (
        get_credential_requirement,
        get_payment_fallback,
        sources_for_scan,
    )

    if not isinstance(limit, int):  # direct call bypasses FastAPI injection
        limit = 200
    catalog = list(sources_for_scan(eligible_only=False))
    sources = catalog[:limit]
    by_kind: Counter[str] = Counter()
    gated: list[dict] = []
    payment_fallbacks: list[dict] = []
    for s in sources:
        req = get_credential_requirement(s) or {"kind": "unknown"}
        kind = str(req.get("kind", "unknown"))
        by_kind[kind] += 1
        if kind not in ("none", "public"):
            gated.append(
                {
                    "name": s.name,
                    "category": str(s.category),
                    "kind": kind,
                    "notes": req.get("notes", ""),
                }
            )
        fb = get_payment_fallback(s)
        if fb:
            payment_fallbacks.append({"name": s.name, "fallback": fb.get("method", fb)})
    return {
        "catalog_total": len(catalog),
        "shown": len(sources),
        "credential_kinds": dict(by_kind),
        "gated_sources": gated,
        "payment_fallback_sources": payment_fallbacks,
        "instructions": [
            "Sources with kind 'none' work without any credentials.",
            "kind 'login': create an account on the platform, then store email/password or session cookie via the connection manager.",
            "kind 'api_key': generate a key in the platform settings and store it as a credential — never commit keys to the repo.",
            "kind 'cookie': export the session cookie from your browser after logging in; store it via the connection manager.",
            "kind 'direct_message': no platform account needed — negotiate payment via the platform's private-message channel.",
            "payment_fallback entries are not Argentina-compatible "
            "directly; use the listed alternative (e.g. private message, "
            "crypto, Payoneer) before applying.",
        ],
    }


@router.post("/sources/discover")
def discover_source_candidates():
    """Run a bounded GitHub repository search; candidates remain inactive."""
    from core.opportunity.source_discovery import discover_github_repositories

    return discover_github_repositories(registry=_source_registry())


@router.post("/sources/{source_id}/probe")
def probe_source_candidate(source_id: str):
    """Fetch public protocol metadata only; declared operations are never invoked."""
    from core.opportunity.source_discovery import UniversalSourceAdapter

    registry = _source_registry()
    candidate = registry.get(source_id)
    if candidate is None:
        raise HTTPException(status_code=404, detail="Source candidate not found")
    try:
        profile = UniversalSourceAdapter().probe(candidate.source_url)
        updated = registry.set_profile(source_id, profile)
    except (ValueError, OSError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "candidate": updated.to_dict(),
        "adapter_descriptor": UniversalSourceAdapter().generate_adapter(profile) if profile.adapter_type != "unknown" else None,
    }


@router.post("/sources/{source_id}/verify")
def verify_source_candidate(source_id: str, body: SourceVerificationRequest):
    """Record explicit human-reviewed evidence for safety, funding, and eligibility."""
    try:
        item = _source_registry().mark_verified(source_id, body.model_dump())
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"candidate": item.to_dict(), "activation_requires_human": True}


@router.post("/sources/{source_id}/activate")
def activate_source_candidate(source_id: str, body: SourceActivationRequest):
    """Require a separate authenticated approval step before source activation."""
    try:
        item = _source_registry().activate(source_id, approval_note=body.approval_note)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {
        "candidate": item.to_dict(),
        "workbank_connected": False,
        "activation_note": "Metadata is approved. Task retrieval and Work Bank wiring remain blocked until a read-only task schema is mapped and verified.",
    }


@router.get("/programs")
def list_programs(
    platform: str | None = Query(None),
    source: str | None = Query(None),
    imported: bool | None = Query(None),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    """List discovered bounty programs."""
    programs = _scraper.get_programs() if hasattr(_scraper, "get_programs") else _scraper._programs
    filtered = list(programs)
    if platform:
        filtered = [p for p in filtered if p.platform == platform]
    if source:
        filtered = [p for p in filtered if hasattr(p, "source") and p.source == source]
    total = len(filtered)
    return {
        "programs": [
            {
                "name": p.name,
                "platform": p.platform,
                "source": getattr(p, "source", p.platform),
                "program_url": p.program_url,
                "has_rewards": p.has_rewards,
                "estimated_payout": p.estimated_payout,
                "is_new": p.is_new,
                "domains": p.domains,
            }
            for p in filtered[offset : offset + limit]
        ],
        "total": total,
        "offset": offset,
        "limit": limit,
    }


@router.get("/stats")
def discovery_stats():
    """Get discovery statistics."""
    monitor = get_discovery_monitor()
    programs = getattr(_scraper, "_programs", [])
    platforms: dict[str, int] = {}
    sources: dict[str, int] = {}
    for p in programs:
        platforms[p.platform] = platforms.get(p.platform, 0) + 1
        src = getattr(p, "source", p.platform)
        sources[src] = sources.get(src, 0) + 1
    source_status = {}
    if hasattr(_scraper, "get_source_status"):
        source_status = _scraper.get_source_status()
    return {
        "stats": {
            "total_discovered": len(programs),
            "by_platform": platforms,
            "by_source": sources,
            "source_status": source_status,
        },
        "monitor": monitor.get_status(),
    }


@router.post("/scan")
async def run_discovery(body: ScanDomainsRequest | None = None):
    """Run all discovery sources now with change detection."""
    domains = body.domains if body else []
    programs, diff = _scraper.scrape_with_changes(domains=domains)
    return {
        "total": len(programs),
        "programs": [p.name for p in programs],
        "new_programs": len(diff.new_programs),
        "removed_programs": len(diff.removed_programs),
        "updated_programs": len(diff.updated_programs),
        "changes": {
            "new": [{"name": p.name, "platform": p.platform, "payout": p.estimated_payout} for p in diff.new_programs[:20]],
            "updated": diff.updated_programs[:20],
        },
    }


@router.get("/changes")
def get_changes():
    """Get the latest discovery change diff."""
    tracker = get_change_tracker()
    return {
        "tracked_programs": tracker.get_known_count(),
        "tracker": tracker.to_dict(),
    }


@router.get("/programs/ranked")
def list_ranked_programs(
    platform: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
):
    """List discovered programs ranked by estimated value."""
    programs = getattr(_scraper, "_programs", [])
    if platform:
        programs = [p for p in programs if p.platform == platform]
    ranked = _scraper.prioritize(programs)
    return {
        "ranked": [
            {
                "name": p.name,
                "platform": p.platform,
                "program_url": p.program_url,
                "estimated_payout": p.estimated_payout,
                "average_payout": p.estimated_payout,
                "is_new": p.is_new,
                "has_rewards": p.has_rewards,
                "technologies": p.technologies,
                "confidence": p.confidence,
            }
            for p in ranked[:limit]
        ],
        "total": len(ranked),
    }


@router.post("/programs/{program_url:path}/import")
async def import_program(program_url: str, body: ImportRequest | None = None):
    """Import a discovered program into the database."""
    from database import db, models

    session = db.SessionLocal()
    try:
        existing = session.query(models.Target).filter(models.Target.name == program_url).first()
        if existing:
            return {"success": True, "message": "Already imported"}
        target = models.Target(
            name=program_url,
            in_scope=True,
        )
        session.add(target)
        session.commit()
        return {"success": True, "target_id": target.id}
    except Exception as e:
        session.rollback()
        raise HTTPException(status_code=400, detail=str(e)) from e
    finally:
        session.close()


@router.post("/import-all")
async def import_all_programs(body: ImportAllRequest | None = None):
    """Import all non-imported discovered programs."""
    programs = getattr(_scraper, "_programs", [])
    if body and body.platform:
        programs = [p for p in programs if p.platform == body.platform]
    from database import db, models

    session = db.SessionLocal()
    imported = 0
    try:
        for prog in programs:
            existing = session.query(models.Target).filter(models.Target.name == prog.program_url).first()
            if not existing:
                target = models.Target(name=prog.program_url, in_scope=True)
                session.add(target)
                imported += 1
        session.commit()
    except Exception:
        session.rollback()
    finally:
        session.close()
    return {"imported": imported, "total": len(programs)}


@router.get("/monitor")
def monitor_status():
    """Get discovery monitor status."""
    monitor = get_discovery_monitor()
    return monitor.get_status()


@router.post("/monitor/start")
async def start_monitor():
    """Start the background discovery monitor."""
    monitor = get_discovery_monitor()
    await monitor.start()
    return {"status": "started"}


@router.post("/monitor/stop")
async def stop_monitor():
    """Stop the background discovery monitor."""
    monitor = get_discovery_monitor()
    await monitor.stop()
    return {"status": "stopped"}


# --- Live opportunity pipeline (fetch-confirmed, never catalog leads) ---


@router.get("/live/stats")
def live_opportunity_stats():
    """Counts + provenance for fetch-confirmed live opportunities."""
    from cores.opportunity.live_pipeline import live_opportunity_stats as _stats

    return _stats()


@router.get("/live/opportunities")
def list_live_opportunities(
    status: str | None = Query(None, description="discovered|verified|ready|expired|rejected"),
    platform: str | None = Query(None),
    limit: int = Query(200, ge=1, le=1000),
):
    """Live opportunities discovered by real adapter fetches (deduped)."""
    from cores.opportunity.live_pipeline import get_live_opportunities

    return {"opportunities": get_live_opportunities(status=status, platform=platform, limit=limit)}


class LiveScanRequest(BaseModel):
    fetchers: list[str] | None = None


@router.post("/live/scan")
async def run_live_scan(request: LiveScanRequest | None = None):
    """Run real platform fetchers and persist confirmed opportunities.

    Only fetchers wired to public APIs run without credentials; gated ones
    report errors instead of fabricating results.
    """
    from cores.opportunity.live_pipeline import run_live_scan as _scan

    return await _scan(fetchers=request.fetchers if request else None)


@router.get("/live/eligibility")
def live_eligibility_summary():
    """Eligibility evaluation summary across stored live opportunities."""
    from collections import Counter

    from cores.opportunity.live_pipeline import LiveStore, _catalog_index, evaluate_eligibility

    store = LiveStore()
    catalog = _catalog_index()
    buckets: Counter[str] = Counter()
    blockers: Counter[str] = Counter()
    for opp in store.all():
        report = opp.raw.get("eligibility") or evaluate_eligibility(opp, catalog)
        buckets[f"AR={report['argentina_compatible']}/pay={report['payment_method']}"] += 1
        for b in report.get("blockers", []):
            blockers[b] += 1
    return {
        "total": store.stats()["total"],
        "by_eligibility": dict(buckets),
        "blockers": dict(blockers),
        "note": "unknown != no; blockers are advisory pending per-platform payment verification",
    }


@router.post("/live/eligibility/check")
def live_eligibility_check():
    """Run eligibility evaluation over discovered opportunities."""
    from cores.opportunity.live_pipeline import run_eligibility_check

    return run_eligibility_check()


@router.post("/live/promote")
def live_promote_to_workbank(target: int | None = Query(None, ge=1, le=500)):
    """Run the canonical Work Bank cycle over live opportunities.

    Items that pass ZeroBarrierScorer + StrictFilter and get
    ``ready_to_deliver`` are marked ``ready`` — real evidence, not a
    status flip.
    """
    from cores.opportunity.live_pipeline import promote_live_to_workbank

    return promote_live_to_workbank(target=target)


@router.post("/live/ethics-screen")
def live_ethics_screen():
    """Reject stored opportunities that fail the ethics blocklist."""
    from cores.opportunity.live_pipeline import screen_store

    return screen_store()


@router.get("/live/task-queue")
def live_task_queue(limit: int = Query(50, ge=1, le=200), plans: bool = Query(True)):
    """Semi-automatic work queue: opportunities executable end-to-end.

    Only in-scope kinds (OSS issue bounties, audit contests) with enough
    autonomy score; each entry includes a detailed execution plan. The
    human validates and submits — OWNEX does the rest.
    """
    from cores.opportunity.live_pipeline import autonomous_task_queue

    return autonomous_task_queue(limit=limit, include_plans=plans)


@router.get("/live/connections")
def live_connections_status():
    """Connection state per live-opportunity source. Never returns secrets."""
    from cores.opportunity.live_connections import connection_status

    return connection_status()


@router.post("/live/connections/{env_var}")
def live_connection_set(env_var: str, data: dict[str, Any]):
    """Store a credential for a managed env var (allowlist enforced)."""
    from cores.opportunity.live_connections import set_credential

    value = str(data.get("value", ""))
    result = set_credential(env_var, value)
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    return result


@router.delete("/live/connections/{env_var}")
def live_connection_revoke(env_var: str):
    """Revoke a managed credential (backs up opportunity.env first)."""
    from cores.opportunity.live_connections import revoke_credential

    result = revoke_credential(env_var)
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    return result


@router.post("/live/connections/test/{source}")
async def live_connection_test(source: str):
    """Probe a source's credentials. Only real auth checks set verified=true."""
    from cores.opportunity.live_connections import test_connection

    return await test_connection(source)


@router.get("/live/revenue/summary")
def live_revenue_summary():
    """Revenue ledger totals. ``verified_income`` only counts paid+evidence."""
    from cores.opportunity.revenue_ledger import get_earnings_summary, get_financial_summary

    return {"financial": get_financial_summary(), "lifecycle": get_earnings_summary()}


@router.post("/live/revenue/{item_id:path}/amount")
def live_revenue_record_amount(item_id: str, data: dict[str, Any]):
    """Record a money claim. ``paid`` requires evidence or returns 400."""
    from cores.opportunity.revenue_ledger import AMOUNT_BUCKETS, record_amount

    bucket = str(data.get("bucket", ""))
    if bucket not in AMOUNT_BUCKETS:
        raise HTTPException(status_code=400, detail=f"bucket must be one of {list(AMOUNT_BUCKETS)}")
    result = record_amount(
        item_id,
        bucket,
        float(data.get("amount", 0)),
        currency=str(data.get("currency", "USD")),
        fees=float(data.get("fees", 0) or 0),
        payout_method=data.get("payout_method"),
        paid_at=data.get("paid_at"),
        evidence=data.get("evidence"),
    )
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    if bucket == "paid":
        # Economic events (V4 §6): the paid bucket already required
        # evidence; emit PAYMENT_CONFIRMED deduped, then publish
        # CAPITAL_AVAILABLE (orchestrator-reconciled, verified only).
        # Event failures are reported, never silent.
        try:
            from cores.economy import events as eco_events
            from cores.economy import orchestrator as eco_orchestrator

            entry = result.get("entry") or {}
            eco_events.emit_payment_confirmed(
                item_id,
                float(entry.get("amount", 0.0)),
                str(entry.get("currency", "USD")),
                evidence={
                    "bucket": "paid",
                    "evidence": entry.get("evidence"),
                    "paid_at": entry.get("paid_at"),
                    "payout_method": entry.get("payout_method"),
                    "source": "revenue_ledger_api",
                },
                idempotency_key=(
                    f"ledger_paid:{item_id}:{entry.get('amount')}:{entry.get('currency')}:"
                    f"{entry.get('paid_at')}"
                ),
            )
            eco_orchestrator.publish_capital_event()
            result["events"] = "emitted"
        except Exception as exc:  # noqa: BLE001 — audit side-channel must not break the ledger write
            logger.warning("economic event emission failed for %s: %s", item_id, exc)
            result["events"] = f"failed: {exc}"
    return result


@router.get("/live/rank")
def live_rank_opportunities(limit: int = 50, min_score: float = 0.0):
    """Rank live opportunities by revenue-first viability (score + confidence)."""
    from cores.opportunity.live_pipeline import rank_opportunities

    return rank_opportunities(limit=max(1, min(limit, 500)), min_score=min_score)


@router.post("/live/{opportunity_key:path}/analyze")
async def live_analyze_workspace(opportunity_key: str, run_tests: bool = Query(False)):
    """Analyze the cloned repo in a prepared workspace (RepoAnalyzer).

    ``run_tests=true`` also executes the detected test command via the
    canonical TestRunner (120s timeout). Results persist to ANALYSIS.md /
    TEST_RESULTS.md — evidence, not claims.
    """
    from cores.opportunity.live_pipeline import analyze_workspace

    result = await analyze_workspace(opportunity_key, run_tests=run_tests)
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    return result


@router.post("/live/{opportunity_key:path}/status")
def live_record_external_status(opportunity_key: str, data: dict[str, Any]):
    """Record an externally-observed status. Evidence is mandatory.

    submitted/accepted/paid/rejected/expired transitions are validated
    against the lifecycle; ``paid`` also mirrors into the Revenue Ledger.
    """
    from cores.opportunity.live_pipeline import record_external_status

    result = record_external_status(
        opportunity_key,
        status=str(data.get("status", "")),
        evidence=data.get("evidence") or {},
        amount=data.get("amount"),
        currency=data.get("currency"),
    )
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    return result


@router.post("/live/{opportunity_key:path}/payment-inquiry")
def live_payment_inquiry(opportunity_key: str):
    """Draft (never send) a private message confirming payment terms."""
    from cores.opportunity.live_pipeline import draft_payment_inquiry

    result = draft_payment_inquiry(opportunity_key)
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    return result


@router.post("/live/{opportunity_key:path}/approve")
def live_record_approval(opportunity_key: str, data: dict[str, Any]):
    """Record human approval for a prepared opportunity.

    The only gate before any future submission path. Records the decision
    with timestamp + actor; performs no submission itself.
    """
    from cores.opportunity.live_pipeline import record_approval

    result = record_approval(
        opportunity_key,
        approved=bool(data.get("approved", False)),
        approved_by=str(data.get("approved_by", "user")),
        note=str(data.get("note", "")),
    )
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    return result


@router.post("/live/{opportunity_key:path}/prepare")
async def live_prepare_execution(opportunity_key: str):
    """Prepare a live opportunity for assisted execution.

    Fetches public evidence (GitHub issue/PR), creates an isolated
    workspace with the evidence pack, marks in_progress. Human approval
    is still required before any claim/submission.
    """
    from cores.opportunity.live_pipeline import prepare_execution

    result = await prepare_execution(opportunity_key)
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    return result
