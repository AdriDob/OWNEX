from __future__ import annotations

import logging

from fastapi import APIRouter
from sqlalchemy import case
from sqlalchemy import func as sa_func

# Import HHD tracker
from core.system.hhd_tracker import get_hhd_summary, init_hhd_tracker
from cores.engine.unified_scoring import score_target as unified_score_target
from cores.gateway.schemas import safe_response
from cores.targets.models import TargetIntel
from database import db, models

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["overview"])

# Initialize HHD tracker on module load
init_hhd_tracker()

RISK_BUCKETS = ("critical", "high", "medium", "low", "info")

# Risk thresholds — single source of truth for the bucket boundaries.
RISK_CRITICAL = 50
RISK_HIGH = 25
RISK_MEDIUM = 10
RISK_LOW = 1

TOP_TARGETS_LIMIT = 10


def _risk_bucket_expr():
    """CASE expression mapping risk_score to its bucket."""
    return case(
        (models.Endpoint.risk_score >= RISK_CRITICAL, "critical"),
        (models.Endpoint.risk_score >= RISK_HIGH, "high"),
        (models.Endpoint.risk_score >= RISK_MEDIUM, "medium"),
        (models.Endpoint.risk_score >= RISK_LOW, "low"),
        else_="info",
    )


@router.get("/overview")
def get_overview():
    session = db.SessionLocal()
    try:
        target_count = session.query(models.Target).count()
        endpoint_count = session.query(models.Endpoint).count()
        finding_count = session.query(models.Finding).count()
        active_scans = session.query(models.ScanRun).filter(models.ScanRun.status.in_(["pending", "running"])).count()
        confirmed_count = session.query(models.Verdict).filter(models.Verdict.status == "confirmed").count()

        # Risk distribution — risk_score is materialized by
        # cores.engine.risk_backfill, so this is three SQL aggregates instead of
        # loading and scoring ~1M endpoints on every request.
        bucket_expr = _risk_bucket_expr()
        risk_buckets: dict[str, int] = dict.fromkeys(RISK_BUCKETS, 0)
        total_risk = 0.0
        scored_endpoints = 0
        high_signal = 0
        for bucket, count, risk_sum in (
            session.query(bucket_expr, sa_func.count(models.Endpoint.id), sa_func.sum(models.Endpoint.risk_score))
            .filter(models.Endpoint.risk_score.isnot(None))
            .group_by(bucket_expr)
            .all()
        ):
            risk_buckets[bucket] = int(count)
            scored_endpoints += int(count)
            total_risk += float(risk_sum or 0.0)
            if bucket in ("critical", "high"):
                high_signal += int(count)

        vector_dist: dict[str, int] = {}
        for vector, count in (
            session.query(models.Endpoint.risk_vector, sa_func.count(models.Endpoint.id))
            .filter(models.Endpoint.risk_score.isnot(None))
            .group_by(models.Endpoint.risk_vector)
            .all()
        ):
            vector_dist[str(vector or "Unknown")] = int(count)

        unscored_endpoints = max(endpoint_count - scored_endpoints, 0)
        avg_risk = round(total_risk / max(scored_endpoints, 1), 1)

        # Severity counts — SQL GROUP BY
        severity_counts: dict[str, int] = dict.fromkeys(RISK_BUCKETS, 0)
        for row in session.query(models.Finding.severity, sa_func.count(models.Finding.id)).group_by(models.Finding.severity).all():
            sev = (row[0] or "info").lower()
            severity_counts[sev] = row[1]

        # Pipeline stages — single query for finding + verdict status
        pipeline_stages = {"detected": 0, "validated": 0, "confirmed": 0, "reported": 0}
        confirmed_ep_ids = {
            v[0]
            for v in session.query(models.Verdict.endpoint_id)
            .filter(
                models.Verdict.status == "confirmed",
                models.Verdict.endpoint_id.isnot(None),
            )
            .distinct()
            .all()
        }
        validated_ep_ids = {
            v[0]
            for v in session.query(models.Verdict.endpoint_id)
            .filter(
                models.Verdict.status != "confirmed",
                models.Verdict.endpoint_id.isnot(None),
            )
            .distinct()
            .all()
        } - confirmed_ep_ids

        for f in session.query(models.Finding.endpoint_id).all():
            eid = f.endpoint_id
            if eid in confirmed_ep_ids:
                pipeline_stages["confirmed"] += 1
                pipeline_stages["reported"] += 1
            elif eid in validated_ep_ids:
                pipeline_stages["validated"] += 1
            else:
                pipeline_stages["detected"] += 1

        # Top targets — one grouped query for the top-10, no per-target endpoint loads
        targets = session.query(models.Target).limit(TOP_TARGETS_LIMIT).all()
        target_ids = [t.id for t in targets]
        target_stats: dict[int, dict[str, int]] = {}
        if target_ids:
            # Flags come from the materialized risk_surfaces column so this stays
            # an index-only scan (a path LIKE would force a table read per row).
            rows = (
                session.query(
                    models.Endpoint.target_id,
                    sa_func.count(models.Endpoint.id),
                    sa_func.sum(case((models.Endpoint.risk_surfaces.like("%graphql%"), 1), else_=0)),
                    sa_func.sum(case((models.Endpoint.risk_surfaces.like("%admin%"), 1), else_=0)),
                    sa_func.sum(case((models.Endpoint.risk_surfaces.like("%data_exfiltration%"), 1), else_=0)),
                )
                .filter(models.Endpoint.target_id.in_(target_ids))
                .group_by(models.Endpoint.target_id)
                .all()
            )
            for target_id, ep_count, graphql, admin, exports in rows:
                target_stats[target_id] = {
                    "endpoint_count": int(ep_count or 0),
                    "has_graphql": int(graphql or 0),
                    "has_admin": int(admin or 0),
                    "has_api": 0,
                    "has_exports": int(exports or 0),
                }

        top_targets = []
        for t in targets:
            stats = target_stats.get(t.id) or {}
            first_path = session.query(models.Endpoint.path).filter(models.Endpoint.target_id == t.id).limit(1).scalar()
            roi = unified_score_target(
                {
                    "api_count": stats.get("endpoint_count", 0),
                    "has_graphql": bool(stats.get("has_graphql")),
                    "has_admin": bool(stats.get("has_admin")),
                    "has_api": bool(stats.get("has_api")),
                    "has_exports": bool(stats.get("has_exports")),
                    "source": (t.name or "").lower(),
                }
            )
            top_targets.append(
                {
                    "id": t.id,
                    "name": t.name,
                    "domain": t.domain,
                    "endpoint_count": stats.get("endpoint_count", 0),
                    "roi_score": round(roi.get("roi_score", 0), 2),
                    "path": first_path or "/",
                }
            )

        # Platform distribution for opportunities + endpoint counts per platform type (insight for Forge)
        platform_counts: dict[str, int] = {}
        for t in targets:
            # Simplified: use target name as platform indicator (actual implementation would fetch from source)
            name = t.name or "Unknown"
            platform_counts[name] = platform_counts.get(name, 0) + 1

        # Target categories count (derived from target.name prefix)
        category_counts: dict[str, int] = {}
        for t in targets:
            # Example category based on first word of name
            first_word = (t.name or "").split()[0].lower() if t.name else "other"
            category_counts[first_word] = category_counts.get(first_word, 0) + 1

        # Build result payload for overview
        result = {
            "targets": target_count,
            "endpoints": endpoint_count,
            "scored_endpoints": scored_endpoints,
            "unscored_endpoints": unscored_endpoints,
            "findings": finding_count,
            "confirmed": confirmed_count,
            "active_scans": active_scans,
            "avg_risk_score": avg_risk,
            "risk_distribution": risk_buckets,
            "platform_distribution": platform_counts,
            "category_distribution": category_counts,
            "severity_counts": severity_counts,
            "pipeline_stages": pipeline_stages,
            "top_targets": top_targets,
            "vector_distribution": vector_dist,
            "high_signal_endpoints": high_signal,
        }

        return safe_response(result)
    finally:
        session.close()


@router.get("/system/health")
def get_system_health():
    session = db.SessionLocal()
    try:
        target_count = session.query(models.Target).count()
        endpoint_count = session.query(models.Endpoint).count()
        finding_count = session.query(models.Finding).count()
        verdict_count = session.query(models.Verdict).count()
        intel_count = session.query(TargetIntel).count()

        confirmed_verdicts = session.query(models.Verdict).filter(models.Verdict.status == "confirmed").count()
        active_scans = session.query(models.ScanRun).filter(models.ScanRun.status.in_(["pending", "running"])).count()

        last_scan = session.query(models.ScanRun).order_by(models.ScanRun.started_at.desc()).first()
        last_finding = session.query(models.Finding).order_by(models.Finding.created_at.desc()).first()

        result = {
            "status": "healthy",
            "uptime_hint": "API is running",
            "database": {
                "targets": target_count,
                "endpoints": endpoint_count,
                "findings": finding_count,
                "verdicts": verdict_count,
                "intel_programs": intel_count,
            },
            "pipeline": {
                "confirmed_verdicts": confirmed_verdicts,
                "active_scans": active_scans,
            },
            "last_activity": {
                "last_scan": last_scan.started_at.isoformat() if last_scan and last_scan.started_at else None,
                "last_finding": last_finding.created_at.isoformat() if last_finding and last_finding.created_at else None,
            },
            "human_time": get_hhd_summary(),
        }

        from cores.system_health import collect_health

        try:
            detailed = collect_health()
            result["detailed"] = detailed.to_dict()
        except Exception as e:
            logger.warning("Health check collection failed: %s", e)

        # Add loop engine status
        try:
            from core.loop.startup import get_loop_status

            result["loop_engines"] = get_loop_status()
        except Exception as e:
            logger.warning("Loop engine status failed: %s", e)

        # Add temp manager status
        try:
            from core.system.temp_manager import get_temp_manager

            result["temp_manager"] = get_temp_manager().health()
        except Exception as e:
            logger.warning("Temp manager status failed: %s", e)

        return safe_response(result)
    finally:
        session.close()
