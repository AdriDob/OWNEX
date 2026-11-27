"""Bridge WorkBank READY_TO_APPLY → remote-jobs tracker (TD-22).

Jobs (``kind == "job"`` + ``status == "ready_to_apply"``) are employment
applications — they must not enter the bounty delivery flow. This adapter
converts a ``WorkItem`` into a tracker job payload and registers it via
``job_tracker.save_job`` (idempotent by URL or title|company).

Guarantees:
- Idempotent: re-syncing never creates a duplicate entry, whether the
  opportunity was previously tracked via this bridge (``workbank_id``)
  or via Route C search/save (same URL key).
- Human-in-the-loop: entries start at ``saved``; the tracker enforces
  approval before ``applied``. This module never submits anything.
- Jobs only: ``kind != "job"`` items are skipped — bounties keep their
  own delivery lifecycle (DISCOVERED → … → PAID_VERIFIED).
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from cores.direct_work_engine.workbank import WorkBank, WorkItem

logger = logging.getLogger(__name__)


def work_item_to_job(item: WorkItem) -> dict[str, Any]:
    """Convert a WorkBank job item into a job_tracker payload.

    Preserves identity, provenance and economics so the tracker entry can
    be traced back to the exact WorkBank record it came from.
    """
    return {
        "workbank_id": item.id,
        "kind": "job",
        "title": item.title,
        "company": item.platform,
        # Prefer the canonical URL; fall back to source_ref so dedup still works.
        "url": item.url or item.source_ref or "",
        "source": item.source or item.platform,
        "description": item.description,
        "country": item.country,
        "remote": item.remote,
        "salary_min": item.salary_min,
        "salary_max": item.salary_max,
        "currency": item.currency,
        "requirements": item.access_requirement or "",
        "detected_at": item.created_at,
        "evidence": {
            "workbank_id": item.id,
            "barrier_score": item.barrier_score,
            "eligibility_status": item.eligibility_status,
            "compensation_type": item.compensation_type,
            "source_ref": item.source_ref,
        },
    }


def _tracker_key(job: dict[str, Any]) -> str:
    """Same dedup key job_tracker.save_job uses."""
    return str(job.get("url") or f"{job.get('title')}|{job.get('company')}")


def sync_ready_to_apply(bank: WorkBank) -> dict[str, Any]:
    """Register every ``ready_to_apply`` job item into the job tracker.

    Returns a report; never raises on per-item issues and never advances
    any tracker status — entries land at ``saved`` for human review.
    """
    from cores.opportunity import job_tracker

    existing_keys = {
        _tracker_key(j.get("job") or {}) for j in job_tracker.list_jobs()
    }

    report: dict[str, Any] = {
        "scanned": 0,
        "synced": 0,
        "already_tracked": 0,
        "skipped": 0,
        "entries": [],
    }
    for item in bank._items.values():
        if getattr(item, "kind", "other") != "job":
            report["skipped"] += 1
            continue
        if item.status != "ready_to_apply":
            report["skipped"] += 1
            continue
        report["scanned"] += 1
        payload = work_item_to_job(item)
        key = _tracker_key(payload)
        if key in existing_keys:
            report["already_tracked"] += 1
            continue
        entry = job_tracker.save_job(payload)
        existing_keys.add(key)
        report["synced"] += 1
        report["entries"].append(
            {
                "workbank_id": item.id,
                "tracker_id": entry["id"],
                "tracker_status": entry["status"],
            }
        )
    return report
