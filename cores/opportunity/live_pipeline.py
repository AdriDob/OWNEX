"""Live opportunity pipeline — turn catalog sources into verified work.

Bridges the gap between the 1,000-source catalog (leads) and real,
fetch-confirmed opportunities: runs the registered platform fetchers
(``core.opportunity.adapters.forge.*`` module functions hit real public
APIs), normalizes results into the canonical DWE ``Opportunity`` model,
deduplicates against a persistent store, and records provenance so every
record is a ``live_opportunity`` — never a catalog guess.

Honesty contract:
- A record only exists here because a fetcher returned it from a real
  HTTP call in this process.
- ``fetched_at`` + ``adapter`` + ``evidence_url`` are stored per record.
- Dedup key is ``(platform, external_id)``; closed/expired items are kept
  with ``status="expired"`` rather than deleted (audit trail).
- Upwork is excluded by policy.
"""

from __future__ import annotations

import asyncio
import importlib
import json
import logging
import math
import os
import re
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

logger = logging.getLogger("ownex.opportunity.live_pipeline")


def _positive_finite_amount(amount: Any) -> float | None:
    """Normalize a finite positive numeric amount without accepting booleans."""
    if isinstance(amount, bool) or not isinstance(amount, (int, float)):
        return None
    try:
        value = float(amount)
    except (OverflowError, TypeError, ValueError):
        return None
    return value if math.isfinite(value) and value > 0 else None


def _usd_native_amount(amount: Any, currency: str | None) -> float | None:
    """Return a comparable USD amount only for native USD-denominated values.

    No implicit FX or crypto/stablecoin peg is assumed. Non-USD nominal
    amounts remain visible to the caller but receive no USD ranking credit.
    """
    if str(currency or "").strip().upper() != "USD":
        return None
    return _positive_finite_amount(amount)


# Module-path fetchers that hit real public APIs. Each returns
# ``list[dict]`` in the forge RawOpportunity-dict shape. Credential-gated
# fetchers already degrade to [] when keys are absent.
LIVE_FETCHERS: dict[str, str] = {
    "algora": "core.opportunity.adapters.forge.algora:fetch_opportunities",
    "opire": "core.opportunity.adapters.forge.opire:fetch_opportunities",
    "issuehunt": "core.opportunity.adapters.forge.issuehunt:fetch_opportunities",
    "superteam": "core.opportunity.adapters.forge.superteam:fetch_opportunities",
    "github_bounties": "core.opportunity.adapters.forge.github_bounties:fetch_opportunities",
    "github_sponsors": "core.opportunity.adapters.forge.github_sponsors:fetch_opportunities",
    "onlydust": "core.opportunity.adapters.forge.onlydust:fetch_opportunities",
    "ethglobal": "core.opportunity.adapters.forge.ethglobal:fetch_opportunities",
    "codeforai": "core.opportunity.adapters.forge.codeforai:fetch_opportunities",
    "freelancer": "core.opportunity.adapters.forge.freelancer:fetch_opportunities",
    "opencollective": "core.opportunity.adapters.forge.opencollective:fetch_opportunities",
    "opencollective_projects": "core.opportunity.adapters.forge.opencollective_projects:fetch_opportunities",
    "makefun": "core.opportunity.adapters.forge.makefun:fetch_opportunities",
    # Agent-native markets (class-based adapters, public read-only APIs).
    # Registration/claim/submission stays blocked on user authorization.
    "taskmarket": "core.opportunity.adapters.agent_markets:TaskmarketAdapter",
    "agent_hansa": "core.opportunity.adapters.agent_markets:AgentHansaAdapter",
    "agentics": "core.opportunity.adapters.agent_markets:AgenticsAdapter",
}

# Class-based security adapters (OpportunityAdapter → list[RawOpportunity]).
# Spec format: "module.path:ClassName". Many work unauthenticated via public
# program listings; credential-gated ones degrade gracefully.
SECURITY_FETCHERS: dict[str, str] = {
    "hackerone": "cores.opportunity.adapters.security.hackerone:HackerOneAdapter",
    "bugcrowd": "cores.opportunity.adapters.security.bugcrowd:BugcrowdAdapter",
    "intigriti": "cores.opportunity.adapters.security.intigriti:IntigritiAdapter",
    "yeswehack": "cores.opportunity.adapters.security.yeswehack:YesWeHackAdapter",
    "immunefi": "cores.opportunity.adapters.security.immunefi:ImmunefiAdapter",
    "synack": "cores.opportunity.adapters.security.synack:SynackAdapter",
    "cantina": "cores.opportunity.adapters.security.cantina:CantinaAdapter",
    "sherlock": "cores.opportunity.adapters.security.sherlock:SherlockAdapter",
    "code4rena": "cores.opportunity.adapters.security.code4rena:Code4renaAdapter",
    "codehawks": "cores.opportunity.adapters.security.codehawks:CodeHawksAdapter",
}

# Platforms whose fetchers require user credentials — surfaced honestly
# instead of silently returning [].
CREDENTIAL_GATED_FETCHERS: dict[str, str] = {
    "algora": "ALGORA_API_KEY (optional; public bounties work without)",
    "opire": "none for public board",
    "issuehunt": "none for public board",
    "superteam": "SUPERTEAM_API_KEY (optional)",
    "github_bounties": "GITHUB_TOKEN (raises rate limit; public search works without)",
    "github_sponsors": "GITHUB_TOKEN (optional)",
    "onlydust": "none for public board",
    "ethglobal": "none for public listings",
    "codeforai": "none for public board",
    "freelancer": "FREELANCER_API_KEY + secret (required for project search)",
    "opencollective": "none for public API",
    "opencollective_projects": "none for public API",
    # Agent markets: discovery is public; acting on tasks requires the
    # user's own account registration on each platform.
    "taskmarket": "TASKMARKET agent registration (user authorization required)",
    "agent_hansa": "AGENT_HANSA account registration (user authorization required)",
    "agentics": "per-origin market registration via agentics.page (user authorization required)",
    # Security platforms: public program listings work without auth;
    # researcher API tokens unlock private/triage data.
    "hackerone": "HACKERONE_API_USERNAME + HACKERONE_API_TOKEN (optional enrichment)",
    "bugcrowd": "BUGCROWD_API_TOKEN (optional)",
    "intigriti": "INTIGRITI_API_TOKEN (optional)",
    "yeswehack": "YESWEHACK_API_TOKEN (optional)",
    "immunefi": "IMMUNEFI_API_TOKEN (optional)",
    "synack": "SYNCACK credentials via application (invite-only platform)",
    "cantina": "none for public contests",
    "sherlock": "none for public contests",
    "code4rena": "none for public contests",
    "codehawks": "none for public contests",
}

#: Platforms dropped from the live feed per the owner's Income Engine rule
#: ("sin Upwork ni Fiverr"): their opportunities map to platform "other".
EXCLUDED_PLATFORMS = {"upwork", "fiverr"}

# LiveStore categories that are bounty work by platform definition, even
# when the sanitizer flattened employment_type to "contract".
_BOUNTY_LIKE_CATEGORIES = {"dev_bounty", "oss_bounties", "bug_bounty", "security_research"}


def _default_store_path() -> Path:
    base = os.environ.get("OWNEX_DATA_DIR")
    root = Path(base) if base else Path(__file__).resolve().parents[2] / "data"
    return root / "live_opportunities.json"


@dataclass(slots=True)
class LiveOpportunity:
    """A fetch-confirmed opportunity with provenance."""

    id: str
    platform: str
    adapter: str
    title: str
    url: str
    description: str = ""
    reward: float = 0.0
    currency: str = "USD"
    effort_hours: float = 0.0
    tags: list[str] = field(default_factory=list)
    category: str = "dev_bounty"
    employment_type: str = "bounty"
    # discovered|eligibility_checked|ready|in_progress|submitted|accepted|
    # paid|rejected|expired — external states require evidence (see
    # EXTERNAL_TRANSITIONS); advertised reward is never income.
    status: str = "discovered"
    # Canonical payment lifecycle (V5.2, see
    # cores.opportunity.payment_evidence.PaymentLifecycleState):
    # advertised → awarded → pending → paid_verified → withdrawn_verified
    # (+ rejected/expired/failed). Only paid_verified/withdrawn_verified
    # are verified money states; advertised/awarded NEVER emit
    # PAYMENT_CONFIRMED nor count as income.
    payment_state: str = "advertised"
    # Curated reward terms. Never populated from an unverified badge or
    # arbitrary scraped claim; source verification is required by policy.
    reward_terms: dict[str, Any] | None = None
    # Independently curated payout evidence; adapters cannot set this field.
    payout_terms: dict[str, Any] | None = None
    fetched_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    last_seen_at: str = ""
    evidence_url: str = ""
    raw: dict[str, Any] = field(default_factory=dict, repr=False)

    def dedup_key(self) -> str:
        return f"{self.platform}:{self.id}"

    def to_dict(self) -> dict[str, Any]:
        out = asdict(self)
        out.pop("raw", None)
        return out


class LiveStore:
    """Persistent dedup + status store for live opportunities."""

    def __init__(self, store_path: str | Path | None = None) -> None:
        self._path = Path(store_path) if store_path else _default_store_path()
        self._items: dict[str, LiveOpportunity] = {}
        self._load()

    def _load(self) -> None:
        try:
            data = json.loads(self._path.read_text())
        except Exception:
            return
        for item in data.get("items", []):
            try:
                opp = LiveOpportunity(**{k: v for k, v in item.items() if k != "raw"})
                opp.raw = item.get("raw") or {}
                self._items[opp.dedup_key()] = opp
            except Exception:
                continue

    def save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"items": [{**opp.to_dict(), "raw": opp.raw} for opp in self._items.values()]}
        self._path.write_text(json.dumps(payload, indent=2, default=str))

    def upsert(self, opp: LiveOpportunity) -> bool:
        """Insert or refresh ``last_seen_at``. Returns True if new."""
        key = opp.dedup_key()
        existing = self._items.get(key)
        if existing is None:
            self._items[key] = opp
            return True
        existing.last_seen_at = opp.fetched_at
        # Refresh mutable fields but keep status/history.
        existing.title = opp.title or existing.title
        existing.url = opp.url or existing.url
        existing.reward = opp.reward or existing.reward
        existing.description = opp.description or existing.description
        existing.tags = opp.tags or existing.tags
        if opp.reward_terms:
            existing.reward_terms = opp.reward_terms
        if opp.payout_terms:
            existing.payout_terms = opp.payout_terms
        # Reappeared in a fresh fetch → live evidence again.
        if existing.status == "expired":
            existing.status = "discovered"
        return False

    def mark_expired_missing(self, seen_keys: set[str], scanned_adapters: set[str] | None = None) -> int:
        """Mark items not seen in the latest scan as expired.

        Only items produced by adapters that actually ran are eligible —
        a partial scan must not expire platforms it never queried.
        """
        count = 0
        for key, opp in self._items.items():
            if scanned_adapters is not None and opp.adapter not in scanned_adapters:
                continue
            if key not in seen_keys and opp.status not in ("expired", "rejected"):
                opp.status = "expired"
                count += 1
        return count

    def all(self, status: str | None = None) -> list[LiveOpportunity]:
        items = list(self._items.values())
        if status:
            items = [i for i in items if i.status == status]
        items.sort(key=lambda i: i.fetched_at, reverse=True)
        return items

    def stats(self) -> dict[str, Any]:
        by_status: dict[str, int] = {}
        by_platform: dict[str, int] = {}
        for opp in self._items.values():
            by_status[opp.status] = by_status.get(opp.status, 0) + 1
            by_platform[opp.platform] = by_platform.get(opp.platform, 0) + 1
        return {
            "total": len(self._items),
            "by_status": by_status,
            "by_platform": by_platform,
        }


def _resolve_fetcher(spec: str) -> Any:
    """Resolve ``module:attr`` to a zero-arg async callable.

    Supports both module-level ``fetch_opportunities`` functions and
    class-based ``OpportunityAdapter`` implementations (``module:ClassName``
    → instantiate, then call ``fetch_opportunities()``).
    """
    module_path, _, attr = spec.partition(":")
    module = importlib.import_module(module_path)
    target = getattr(module, attr)
    if isinstance(target, type):
        adapter = target()

        async def _call() -> list[Any]:
            items = await adapter.fetch_opportunities()
            return [_raw_to_dict(i) for i in items]

        return _call
    return target


def _raw_to_dict(item: Any) -> dict[str, Any]:
    """Normalize RawOpportunity dataclass (or dict) into a plain dict."""
    if isinstance(item, dict):
        return item
    if hasattr(item, "__dataclass_fields__"):
        from dataclasses import asdict

        return asdict(item)
    return dict(vars(item)) if hasattr(item, "__dict__") else {"id": str(item)}


def _platform_for(raw: dict[str, Any]) -> str:
    """Map the fetcher's platform/source_name onto a stable platform key."""
    platform = str(raw.get("platform") or raw.get("source_name") or "other").lower()
    source_name = str(raw.get("source_name") or "").lower()
    # github_bounties aggregates per bounty platform; prefer the real one.
    if source_name.startswith("github_") and platform not in EXCLUDED_PLATFORMS:
        return platform if platform != "github" else source_name.removeprefix("github_")
    if platform in EXCLUDED_PLATFORMS:
        return "other"
    return platform


async def _fetch_one(fetcher_key: str, spec: str) -> tuple[str, list[dict[str, Any]], str | None]:
    """Run one fetcher; return (key, raw_items, error)."""
    try:
        fn = _resolve_fetcher(spec)
        items = await fn()
        return fetcher_key, list(items or []), None
    except Exception as exc:  # fetchers must never crash the scan
        logger.warning("live fetcher %s failed: %s", fetcher_key, exc)
        return fetcher_key, [], str(exc)


def _best_category(raw: dict[str, Any]) -> str:
    """Pick the most specific known category from cycle/source_type/platform."""
    for key in (raw.get("cycle"), raw.get("source_type"), raw.get("platform")):
        k = str(key or "").lower()
        if k in _CATEGORY_MAP:
            return k
        if k in ("security", "platform"):
            return "bug_bounty"  # security-cycle items are vulnerability work
    return "dev_bounty"


def _to_live(fetcher_key: str, raw: dict[str, Any]) -> LiveOpportunity | None:
    """Normalize a forge fetch dict into a LiveOpportunity.

    Security: All external content is sanitized before being included
    in the agent's context to prevent prompt injection attacks.
    Uses SafeLiveOpportunity wrapper to enforce trust boundaries.
    """
    from core.security.sanitization import safe_to_live, sanitize_opportunity_for_agent

    # Create base opportunity with sanitization
    opp = safe_to_live(raw, sanitize=True)
    if opp is None:
        return None

    # Additional sanitization layer for agent delivery
    safe_opp = sanitize_opportunity_for_agent(opp)

    # Return the sanitized opportunity
    # Extract the underlying LiveOpportunity but with sanitized fields
    result = LiveOpportunity(
        id=safe_opp.id,
        platform=safe_opp.platform,
        adapter=fetcher_key,
        title=safe_opp.title,
        url=safe_opp.url,
        description=safe_opp.description,
        reward=safe_opp.reward,
        currency=safe_opp.currency,
        effort_hours=safe_opp.effort_hours,
        tags=safe_opp.tags,
        category=safe_opp.category,
        employment_type=safe_opp.employment_type,
        status=safe_opp.status,
        fetched_at=safe_opp.fetched_at,
        evidence_url=safe_opp.evidence_url,
        # raw is intentionally omitted - never embed raw external data in agent context
    )
    return result


async def run_live_scan(
    fetchers: list[str] | None = None,
    store: LiveStore | None = None,
    mark_expired: bool = True,
) -> dict[str, Any]:
    """Run all (or selected) live fetchers, dedup, persist, report.

    Returns a report dict; never raises — per-fetcher errors are collected.
    """
    store = store or LiveStore()
    registry = {**LIVE_FETCHERS, **SECURITY_FETCHERS}
    keys = fetchers or list(registry)
    unknown = [k for k in keys if k not in registry]
    if unknown:
        return {"error": f"unknown fetchers: {unknown}", "known": sorted(registry)}

    results = await asyncio.gather(*(_fetch_one(k, registry[k]) for k in keys))

    new_count = 0
    refreshed = 0
    errors: list[str] = []
    seen_keys: set[str] = set()
    per_fetcher: dict[str, int] = {}

    for key, items, error in results:
        if error:
            errors.append(f"{key}: {error}")
        per_fetcher[key] = len(items)
        for raw in items:
            opp = _to_live(key, raw)
            if opp is None:
                continue
            seen_keys.add(opp.dedup_key())
            if store.upsert(opp):
                new_count += 1
            else:
                refreshed += 1

    # Only expire items from adapters that ran successfully — a failed or
    # unscanned fetcher must not mass-expire its platform's items.
    healthy_adapters = {key for key, _, error in results if error is None}
    expired = store.mark_expired_missing(seen_keys, scanned_adapters=healthy_adapters) if mark_expired else 0
    store.save()

    return {
        "fetchers_run": len(keys),
        "fetched_raw": sum(per_fetcher.values()),
        "per_fetcher": per_fetcher,
        "new_opportunities": new_count,
        "refreshed": refreshed,
        "marked_expired": expired,
        "errors": errors,
        "store": str(store._path),
        "stats": store.stats(),
    }


def get_live_opportunities(
    status: str | None = None,
    platform: str | None = None,
    limit: int = 200,
    store: LiveStore | None = None,
) -> list[dict[str, Any]]:
    """Read-back for API/frontend: live opportunities with provenance."""
    store = store or LiveStore()
    items = store.all(status=status)
    if platform:
        items = [i for i in items if i.platform == platform.lower()]
    return [i.to_dict() for i in items[:limit]]


def live_opportunity_stats(store: LiveStore | None = None) -> dict[str, Any]:
    store = store or LiveStore()
    return {
        **store.stats(),
        "fetchers_available": sorted({**LIVE_FETCHERS, **SECURITY_FETCHERS}),
        "credential_gated": CREDENTIAL_GATED_FETCHERS,
        "excluded_platforms": sorted(EXCLUDED_PLATFORMS),
    }


# --- V4.2/V5: queue eligibility gate + competition-aware ranking ---
#
# Eligibility vocabulary for the autonomous queue (stricter than the DWE
# ``EligibilityStatus`` — adds ``HUMAN_ONBOARDING_REQUIRED`` for sources
# whose account/registration the system cannot create, per
# ``task_classifier._ONBOARDING_GATED``). ``INELIGIBLE`` and
# ``HUMAN_ONBOARDING_REQUIRED`` never reach the ranked queue: a high
# autonomy/reward score must never make them executable.

ELIGIBILITY_FULLY_ELIGIBLE = "FULLY_ELIGIBLE"
ELIGIBILITY_CONDITIONAL = "CONDITIONAL"
ELIGIBILITY_UNKNOWN = "UNKNOWN"
ELIGIBILITY_INELIGIBLE = "INELIGIBLE"
ELIGIBILITY_ONBOARDING = "HUMAN_ONBOARDING_REQUIRED"

# Worst-wins merge order: lower rank = harder blocker.
_ELIGIBILITY_RANK = {
    ELIGIBILITY_INELIGIBLE: 0,
    ELIGIBILITY_ONBOARDING: 0,
    ELIGIBILITY_UNKNOWN: 1,
    ELIGIBILITY_CONDITIONAL: 2,
    ELIGIBILITY_FULLY_ELIGIBLE: 3,
}

# Reward-basis multipliers for queue ordering. A contest's total pool is
# not an individual reward; program maxima are not per-task EV.
_REWARD_BASIS_FACTORS = {
    "task_amount": 1.0,
    "fixed_reward_schedule": 1.0,
    # Pools and program ceilings are not attributable to an individual task.
    "shared_prize_pool": 0.0,
    "program_max_payout": 0.0,
    "unknown": 0.0,
    "not_task_reward": 0.0,
}

# Ranking-only nudge: better-evidenced eligibility ranks slightly higher.
# This is a heuristic ordering factor, never an eligibility upgrade.
_ELIGIBILITY_SORT_FACTOR = {
    ELIGIBILITY_FULLY_ELIGIBLE: 1.0,
    ELIGIBILITY_CONDITIONAL: 0.85,
    ELIGIBILITY_UNKNOWN: 0.7,
}

# Extra negative signal for winner-take-all bounties: merged/closed
# competing PRs or an already-resolved issue halve the EV proxy on top of
# the open-PR penalty.
_CLOSED_SIGNAL_FACTOR = 0.5


def _worse_eligibility(current: str, candidate: str) -> str:
    return candidate if _ELIGIBILITY_RANK[candidate] < _ELIGIBILITY_RANK[current] else current


def _report_eligibility_status(opp: LiveOpportunity) -> str:
    """Stored/catalog eligibility report → queue vocabulary string."""
    status = _eligibility_status_from_report((opp.raw or {}).get("eligibility"))
    return str(getattr(status, "value", status) or ELIGIBILITY_UNKNOWN)


def _catalog_eligibility(opp: LiveOpportunity, catalog: dict[str, Any] | None) -> tuple[str, list[str]]:
    """Derive eligibility evidence from source-catalog fields.

    Uses ``argentina_ok`` / ``payment_methods`` / ``PAYMENT_FALLBACKS``
    plus barrier dimensions. ``argentina_ok=None`` stays UNKNOWN — catalog
    defaults are never promoted to verified eligibility.
    """
    if not catalog:
        return ELIGIBILITY_UNKNOWN, []
    src = _match_source(opp, catalog)
    if src is None:
        return ELIGIBILITY_UNKNOWN, ["no_catalog_match"]

    reasons: list[str] = []
    worst = ELIGIBILITY_FULLY_ELIGIBLE
    ar = getattr(src, "argentina_ok", None)
    payment_methods = str(getattr(src, "payment_methods", "") or "")
    try:
        from cores.opportunity.sources_expansion import PAYMENT_FALLBACKS

        has_fallback = bool(PAYMENT_FALLBACKS.get(str(getattr(src, "name", "")).strip().lower()))
    except Exception:
        has_fallback = False

    if ar is False and not payment_methods and not has_fallback:
        # Verified-restricted source with no reachable payout rail.
        worst = _worse_eligibility(worst, ELIGIBILITY_INELIGIBLE)
        reasons.append("no_argentina_payout_path")
    elif ar is None and not payment_methods and not has_fallback:
        # No Argentina evidence at all — stays UNKNOWN, never promoted.
        worst = _worse_eligibility(worst, ELIGIBILITY_UNKNOWN)
        reasons.append("argentina_compatibility_unknown")
    else:
        # A payout path is listed (argentina_ok, payment_methods or a
        # documented fallback). Catalog evidence alone never proves
        # FULLY_ELIGIBLE — ``queue_eligibility`` still requires a fully
        # resolved stored report — but it does not downgrade either.
        reasons.append("payout_path_catalog")

    for dim, label in (
        ("requires_interview", "requires_interview"),
        ("requires_experience", "requires_experience"),
        ("requires_portfolio", "requires_portfolio"),
        ("requires_assessment", "requires_assessment"),
        ("requires_account", "requires_account"),
    ):
        if getattr(src, dim, None) is True:
            worst = _worse_eligibility(worst, ELIGIBILITY_CONDITIONAL)
            reasons.append(label)

    return worst, reasons


def queue_eligibility(
    opp: LiveOpportunity,
    meta: dict[str, Any],
    catalog: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Map a live opportunity onto the V5 queue-eligibility vocabulary.

    Combines classifier metadata (``queue_category``, ``onboarding_required``),
    the stored eligibility report (``raw["eligibility"]``), and source-catalog
    fields. Worst evidence wins; UNKNOWN is never promoted.
    """
    qcat = str(meta.get("queue_category") or "UNKNOWN")
    kind = str(meta.get("kind") or "unknown")
    reasons: list[str] = []

    if qcat == "INELIGIBLE" or kind == "out_of_scope" or meta.get("in_scope") is False:
        return {"status": ELIGIBILITY_INELIGIBLE, "reasons": ["out_of_scope_or_ineligible"]}
    if qcat == "HUMAN_ONBOARDING_REQUIRED" or meta.get("onboarding_required"):
        return {
            "status": ELIGIBILITY_ONBOARDING,
            "reasons": ["platform_registration_or_invite_required"],
        }

    # Classifier-implied floor.
    if qcat == "NEEDS_EXTERNAL_ACCESS":
        worst = ELIGIBILITY_CONDITIONAL
        reasons.append("needs_external_access")
    elif qcat in ("UNKNOWN", "BLOCKED") or kind == "unknown":
        worst = ELIGIBILITY_UNKNOWN
        reasons.append("unclassified_or_blocked")
    else:
        worst = ELIGIBILITY_FULLY_ELIGIBLE

    # Stored eligibility report (UNKNOWN never promotes). A CONDITIONAL
    # report is the ceiling ``_eligibility_status_from_report`` can emit;
    # when it is fully resolved AND requires no account, it is treated as
    # FULLY_ELIGIBLE evidence for queue ranking (still gated below).
    report = (opp.raw or {}).get("eligibility")
    report_status = _report_eligibility_status(opp)
    fully_evidence = bool(
        isinstance(report, dict)
        and report.get("evidence") not in (None, "", "no_catalog_match")
        and report.get("argentina_compatible") == "yes"
        and report.get("payment_method") in ("platform_supported", "fallback_available")
        and report.get("requires_account") == "no"
        and "no_argentina_path" not in (report.get("blockers") or [])
    )
    if report_status == ELIGIBILITY_CONDITIONAL and fully_evidence:
        reasons.append("eligibility_report:resolved_no_account")
    else:
        worst = _worse_eligibility(worst, report_status)
        if report_status != ELIGIBILITY_FULLY_ELIGIBLE:
            reasons.append(f"eligibility_report:{report_status.lower()}")

    # Source-catalog evidence (argentina_ok / payment_methods / fallbacks).
    cat_status, cat_reasons = _catalog_eligibility(opp, catalog)
    worst = _worse_eligibility(worst, cat_status)
    reasons.extend(cat_reasons)

    # FULLY_ELIGIBLE is only reachable when every evidence layer resolved
    # cleanly: autonomous-ready kind, fully resolved report with no
    # account requirement, Argentina-compatible payout path, and no
    # catalog or classifier blocker.
    if worst == ELIGIBILITY_FULLY_ELIGIBLE and not (qcat == "AUTONOMOUS_READY" and fully_evidence):
        worst = ELIGIBILITY_CONDITIONAL
        reasons.append("account_or_payment_verification_pending")

    return {"status": worst, "reasons": reasons}


def _competition_signals(opp: LiveOpportunity) -> dict[str, Any]:
    """Extract competition signals from stored raw metadata.

    Sources (first checked wins): ``raw["competition"]``,
    ``raw["estimate"]["competition"]``, ``raw["execution"]["estimate"]
    ["competition"]`` — the shape written by ``_fetch_competing_prs`` in
    ``prepare_execution``. Top-level raw counters are a fallback.
    """
    raw = opp.raw or {}
    comp: dict[str, Any] = {}
    for container in (
        raw.get("competition"),
        (raw.get("estimate") or {}).get("competition"),
        ((raw.get("execution") or {}).get("estimate") or {}).get("competition"),
    ):
        if isinstance(container, dict) and container.get("checked"):
            comp = container
            break
    if not comp:
        comp = raw.get("competition") if isinstance(raw.get("competition"), dict) else {}

    def _num(key: str) -> int:
        for src in (comp, raw):
            v = src.get(key) if isinstance(src, dict) else None
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                return int(v)
        return 0

    issue_state = str(comp.get("issue_state") or comp.get("state") or raw.get("issue_state") or "").lower()
    resolved = bool(comp.get("resolved") or comp.get("merged") or issue_state in ("closed", "resolved", "merged", "completed"))
    return {
        "checked": bool(comp.get("checked")),
        "open_prs": _num("open_prs"),
        "closed_prs": _num("closed_prs"),
        "merged_prs": _num("merged_prs"),
        "resolved": resolved,
        "issue_state": issue_state or None,
    }


def _competition_multiplier(kind: str, signals: dict[str, Any]) -> tuple[float, dict[str, Any]]:
    """EV-proxy penalty for winner-take-all bounty competition.

    Progressive decay with ``open_prs`` (``1/(1+n)``); closed/merged PRs
    and resolved issues are stronger negative signals (extra halving).
    Audit contests are a shared prize-pool model — PR counts do not
    apply and are never penalized here.
    """
    if kind == "audit_contest":
        return 1.0, {"applied": False, "reason": "audit_contest_prize_pool_model"}
    open_prs = int(signals.get("open_prs") or 0)
    closed_prs = int(signals.get("closed_prs") or 0)
    merged_prs = int(signals.get("merged_prs") or 0)
    resolved = bool(signals.get("resolved"))
    if open_prs <= 0 and closed_prs <= 0 and merged_prs <= 0 and not resolved:
        return 1.0, {"applied": False}
    mult = 1.0 / (1.0 + open_prs) if open_prs > 0 else 1.0
    if closed_prs > 0 or merged_prs > 0 or resolved:
        mult *= _CLOSED_SIGNAL_FACTOR
    return max(0.05, round(mult, 4)), {
        "applied": True,
        "open_prs": open_prs,
        "closed_prs": closed_prs,
        "merged_prs": merged_prs,
        "resolved": resolved,
        "multiplier": max(0.05, round(mult, 4)),
    }


def _audit_contest_economics(opp: LiveOpportunity, kind: str) -> dict[str, Any] | None:
    """Surface the audit-contest economics block for queue entries.

    Prefers the block persisted by ``prepare_execution``
    (``raw.execution.estimate.economics`` / ``raw.estimate.economics`` /
    ``raw.economics``). When absent, emits a minimal honest block: the
    advertised reward is the TOTAL prize pool — never an individual
    reward — and EV stays ``EV_UNKNOWN`` without grounded probabilities.
    """
    if kind != "audit_contest":
        return None
    raw = opp.raw or {}
    est = (raw.get("execution") or {}).get("estimate") or raw.get("estimate") or {}
    econ = est.get("economics") or raw.get("economics")
    if isinstance(econ, dict) and econ:
        normalized_econ = dict(econ)
        # The canonical opportunity currency is authoritative. A stale
        # derived economics payload cannot relabel a non-USD source as USD.
        pool_currency = str(
            opp.currency or normalized_econ.get("total_prize_pool_currency") or "USD"
        ).strip().upper()
        if pool_currency != "USD":
            # Older prepared workspaces may have mislabeled a nominal pool
            # as USD. Preserve the nominal amount, but fail closed on USD.
            pool_amount = (
                _positive_finite_amount(normalized_econ.get("total_prize_pool_amount"))
                or _positive_finite_amount(opp.reward)
            )
            normalized_econ["total_prize_pool_amount"] = pool_amount
            normalized_econ["total_prize_pool_currency"] = pool_currency
            normalized_econ["total_prize_pool_usd"] = None
            normalized_econ["reward_value_status"] = (
                "UNCONVERTED_CURRENCY" if pool_amount is not None else "AMOUNT_UNKNOWN"
            )
        return normalized_econ
    pool_amount = _positive_finite_amount(opp.reward) or _positive_finite_amount(est.get("effective_reward_amount"))
    pool_usd = _usd_native_amount(pool_amount, opp.currency)
    pool_currency = str(opp.currency or "").strip().upper() or None
    return {
        "kind": "AUDIT_CONTEST",
        "total_prize_pool_usd": pool_usd,
        "total_prize_pool_amount": pool_amount,
        "total_prize_pool_currency": pool_currency,
        "reward_value_status": "USD_NATIVE" if pool_usd is not None else "UNCONVERTED_CURRENCY" if pool_amount else "AMOUNT_UNKNOWN",
        "individual_reward_range_usd": None,
        "entry_fee_usd": None,
        "entry_fee_currency": None,
        "estimated_execution_cost_usd": None,
        "payout_cost_usd": None,
        "eligibility": "UNKNOWN",
        "competition_level": "UNKNOWN",
        "effort_estimate": est.get("estimated_effort_hours"),
        "autonomy_score": None,
        "ev_status": "EV_UNKNOWN",
        "note": "prize pool is shared across all valid findings; never treat as individual expected reward",
    }


def autonomous_task_queue(
    limit: int = 50,
    store: LiveStore | None = None,
    include_plans: bool = True,
) -> dict[str, Any]:
    """Semi-automatic work queue: opportunities OWNEX can execute end-to-end.

    Classifies every stored opportunity (``task_classifier``), keeps only
    in-scope kinds with sufficient autonomy (OSS issue bounties and audit
    contests — cloneable repo or downloadable scope, internal test
    verification), and returns them ranked by autonomy_score then
    advertised reward. Each entry carries a detailed execution plan; the
    human only validates and submits. Out-of-scope kinds (sponsorships,
    freelance, employment) and program listings are excluded from the
    queue but counted in ``summary``.

    V4.2/V5 additions (additive fields only):
    - ``eligibility`` gate BEFORE ranking: each candidate is mapped to
      FULLY_ELIGIBLE / CONDITIONAL / UNKNOWN / INELIGIBLE /
      HUMAN_ONBOARDING_REQUIRED from classifier metadata + the stored
      eligibility report + source-catalog fields. INELIGIBLE and
      HUMAN_ONBOARDING_REQUIRED never enter the ranked queue.
    - Competition-aware ranking: winner-take-all bounties with competing
      open PRs (or closed/merged PRs / resolved issues in stored
      metadata) get a progressive EV-proxy penalty. Audit contests are
      exempt — their economics are a shared prize pool, not per-PR.
    - ``economics`` is surfaced on audit_contest entries when available
      (``total_prize_pool_usd`` is never an individual reward;
      ``ev_status`` stays ``EV_UNKNOWN``).
    """
    from cores.opportunity.task_classifier import build_plan, classify, is_autonomous

    store = store or LiveStore()
    items = [opp for opp in store.all() if opp.status in ("discovered", "eligibility_checked", "ready")]
    catalog = _catalog_index()
    classified: list[dict[str, Any]] = []
    excluded_eligibility: dict[str, int] = {}
    summary: dict[str, int] = {}
    for opp in items:
        meta = classify(opp)
        kind = meta["kind"]
        qcat = meta.get("queue_category", "UNKNOWN")
        summary[qcat] = summary.get(qcat, 0) + 1
        if not is_autonomous(meta):
            continue
        # Eligibility gate BEFORE ranking — a high score must never make
        # an ineligible or onboarding-gated source executable.
        elig = queue_eligibility(opp, meta, catalog)
        if elig["status"] in (ELIGIBILITY_INELIGIBLE, ELIGIBILITY_ONBOARDING):
            excluded_eligibility[elig["status"]] = excluded_eligibility.get(elig["status"], 0) + 1
            continue
        signals = _competition_signals(opp)
        comp_mult, comp_detail = _competition_multiplier(kind, signals)
        entry: dict[str, Any] = {
            "key": opp.dedup_key(),
            "title": opp.title,
            "platform": opp.platform,
            "url": opp.url,
            "reward": opp.reward,
            "currency": opp.currency,
            "status": opp.status,
            "kind": kind,
            "reward_class": meta.get("reward_class"),
            "reward_basis": meta["reward_basis"],
            "autonomy_score": meta["autonomy_score"],
            "queue_category": qcat,
            "eligibility": elig["status"],
            "eligibility_reasons": elig["reasons"],
            "competition": comp_detail,
        }
        econ = _audit_contest_economics(opp, kind)
        if econ is not None:
            entry["economics"] = econ
        if include_plans:
            entry["plan"] = build_plan(opp, meta)
        reward_basis = meta.get("reward_basis", "unknown")
        reward_basis_factor = _REWARD_BASIS_FACTORS.get(reward_basis, 0.0)
        advertised_reward_usd = _usd_native_amount(opp.reward, opp.currency)
        nominal_reward = _positive_finite_amount(opp.reward)
        if reward_basis == "fixed_reward_schedule":
            ranking_reward_usd = _positive_finite_amount(meta.get("typical_reward_usd"))
            ranking_value_status = "VERIFIED_FIXED_SCHEDULE_USD" if ranking_reward_usd is not None else "USD_TASK_REWARD_UNAVAILABLE"
        elif reward_basis == "task_amount":
            ranking_reward_usd = advertised_reward_usd
            ranking_value_status = (
                "USD_NATIVE" if ranking_reward_usd is not None
                else "UNCONVERTED_CURRENCY" if nominal_reward is not None
                else "AMOUNT_UNKNOWN"
            )
        else:
            ranking_reward_usd = None
            ranking_value_status = (
                "UNCONVERTED_CURRENCY" if nominal_reward is not None and advertised_reward_usd is None
                else "USD_TASK_REWARD_UNAVAILABLE"
            )
        entry["advertised_reward_usd"] = advertised_reward_usd
        entry["ranking_reward_usd"] = ranking_reward_usd
        entry["reward_value_status"] = ranking_value_status
        # A nominal amount in EUR, SOL, USDC, or any other non-USD unit is
        # not comparable to USD tasks until an evidence-backed FX layer exists.
        # Fixed schedules use the verified typical tier, never the program max.
        reward_ev = meta["autonomy_score"] * (ranking_reward_usd or 0.0) * reward_basis_factor
        entry["reward_basis_factor"] = reward_basis_factor
        entry["rank_score"] = round(
            reward_ev * _ELIGIBILITY_SORT_FACTOR.get(elig["status"], 0.7) * comp_mult,
            4,
        )
        classified.append(entry)

    # EV-aware ranking (V3 §3.1/§9): autonomy_score × advertised reward is
    # a crude expected-value proxy until calibrated acceptance
    # probabilities exist. Reward=0 sinks to the bottom; the note field
    # keeps the honesty contract (advertised ≠ verified income).
    # V5: eligibility factor + competition penalty applied pre-ranking.
    classified.sort(key=lambda e: e["rank_score"], reverse=True)
    return {
        "queue": classified[:limit],
        "total_candidates": len(classified),
        "summary_by_kind": summary,
        "excluded_by_eligibility": excluded_eligibility,
        "note": (
            "reward is advertised, never confirmed income; reward_basis "
            "program_max_payout means the figure is the program ceiling, "
            "not a task amount; audit_contest economics.total_prize_pool_usd "
            "is a shared pool, never an individual reward (ev_status "
            "EV_UNKNOWN until grounded probabilities exist)"
        ),
    }


# --- Bridge into the canonical Work Bank (DWE Opportunity) ---

_PLATFORM_MAP = {
    "algora": "algora",
    "opire": "opire",
    "issuehunt": "issuehunt",
    "superteam": "superteam",
    "github": "github",
    "github_sponsors": "github",
    "onlydust": "other",
    "ethglobal": "other",
    "codeforai": "other",
    "freelancer": "freelancer",
    "opencollective": "opencollective",
    "polar": "other",
    "bountysource": "other",
    # Security platforms — WorkPlatform enum supports these natively.
    "hackerone": "hackerone",
    "bugcrowd": "bugcrowd",
    "intigriti": "intigriti",
    "yeswehack": "yeswehack",
    "synack": "synack",
    "immunefi": "immunefi",
}

_CATEGORY_MAP = {
    "dev_bounty": "dev_bounty",
    "bounty": "dev_bounty",
    "oss_bounties": "oss_bounties",
    "open_source": "open_source",
    "bug_bounty": "bug_bounty",
    "security": "security_research",
    "security_research": "security_research",
    "challenge": "challenge",
    "web3": "web3",
    "data": "data_science",
}

_EMPLOYMENT_MAP = {
    "bounty": "bounty",
    "contract": "contract",
    "freelance": "freelance",
    "prize": "prize",
    "challenge": "challenge",
    "gig": "freelance",
}


_ELIGIBILITY_DIMS = (
    "argentina_compatible",
    "payment_method",
    "requires_account",
    "requires_interview",
    "requires_experience",
    "requires_portfolio",
    "requires_assessment",
)


def _eligibility_status_from_report(report: dict[str, Any] | None):
    """Map a catalog eligibility report to ``EligibilityStatus``.

    Conservative by contract: catalog-level evidence can never produce
    FULLY_ELIGIBLE (that requires account-level verification). Unknown
    dimensions keep the status UNKNOWN; a hard blocker is INELIGIBLE;
    fully resolved dimensions without blockers are CONDITIONAL.
    """
    from cores.direct_work_engine.models import EligibilityStatus

    if not report or report.get("evidence") == "no_catalog_match":
        return EligibilityStatus.UNKNOWN
    if "no_argentina_path" in (report.get("blockers") or []):
        return EligibilityStatus.INELIGIBLE
    dims = [report.get(dim) for dim in _ELIGIBILITY_DIMS]
    if any(dim in (None, "unknown") for dim in dims):
        return EligibilityStatus.UNKNOWN
    return EligibilityStatus.CONDITIONAL


def to_dwe_opportunity(opp: LiveOpportunity):
    """Convert a fetch-confirmed live opportunity into the canonical DWE
    ``Opportunity`` so Work Bank's real ZeroBarrierScorer/StrictFilter decide
    readiness — no invented eligibility."""
    from cores.direct_work_engine.models import (
        CompensationType,
        DifficultyLevel,
        EmploymentType,
        ExperienceLevel,
        Opportunity,
        OpportunityCategory,
        PaymentMethod,
        WorkPlatform,
    )

    platform_key = _PLATFORM_MAP.get(opp.platform, "other")
    try:
        platform = WorkPlatform(platform_key)
    except ValueError:
        platform = WorkPlatform.OTHER

    cat_key = _CATEGORY_MAP.get(opp.category, "dev_bounty")
    try:
        category = OpportunityCategory(cat_key)
    except ValueError:
        category = OpportunityCategory.DEV_BOUNTY

    emp_key = _EMPLOYMENT_MAP.get(opp.employment_type, "contract")
    try:
        employment = EmploymentType(emp_key)
    except ValueError:
        employment = EmploymentType.CONTRACT

    # The sanitizer flattens employment_type to "contract" for non-forge
    # sources; bounty-platform categories are bounty work by definition.
    # Reward>0 on a bounty shape is BOUNTY_REWARD compensation evidence;
    # reward==0 stays UNKNOWN — never promoted to proven payment.
    if cat_key in _BOUNTY_LIKE_CATEGORIES and emp_key == "contract":
        emp_key = "bounty"
        employment = EmploymentType.BOUNTY
    comp_type = CompensationType.BOUNTY_REWARD if opp.reward > 0 and emp_key == "bounty" else CompensationType.UNKNOWN

    pay_method = (
        PaymentMethod.PLATFORM_CREDIT
        if platform
        in (
            WorkPlatform.GITHUB,
            WorkPlatform.ALGORA,
            WorkPlatform.OPIRE,
            WorkPlatform.ISSUE_HUNT,
        )
        else PaymentMethod.OTHER
    )

    return Opportunity(
        id=f"live:{opp.dedup_key()}",
        title=opp.title,
        platform=platform,
        category=category,
        url=opp.url,
        description=opp.description,
        company=opp.platform,
        payment=opp.reward,
        currency=opp.currency,
        payment_method=pay_method,
        difficulty=DifficultyLevel.INTERMEDIATE,
        estimated_time_hours=opp.effort_hours,
        experience_required=ExperienceLevel.NONE,
        employment_type=employment,
        compensation_type=comp_type,
        eligibility_status=_eligibility_status_from_report((opp.raw or {}).get("eligibility")),
        technology_tags=opp.tags,
        # Advertised reward is never proven payment (Phase A truth rule):
        # listings show a published amount, not a verified payout.
        payment_proven=False,
        accepts_beginner=True,
        accepts_freelancers=True,
        accepts_individuals=True,
        accepts_ai_tools=True,
    )


def live_candidates_for_workbank(
    status: str | set[str] | None = None,
    store: LiveStore | None = None,
    limit: int = 500,
) -> list[Any]:
    """DWE Opportunities ready for ``WorkBank.daily_cycle`` scoring.

    Defaults to all actionable states (``discovered`` +
    ``eligibility_checked``) — ``ready``/``expired``/``rejected`` are
    terminal-ish and excluded.
    """
    store = store or LiveStore()
    statuses = {status} if isinstance(status, str) else (status or {"discovered", "eligibility_checked"})
    items = [opp for opp in store.all() if opp.status in statuses][:limit]
    return [to_dwe_opportunity(opp) for opp in items]


def promote_live_to_workbank(
    store: LiveStore | None = None,
    target: int | None = None,
) -> dict[str, Any]:
    """Run the canonical Work Bank cycle over live opportunities.

    ``WorkBank.daily_cycle`` applies the real ZeroBarrierScorer +
    StrictFilter and creates WorkItems (``ready_to_deliver`` /
    ``needs_access``). Live items that land ``ready_to_deliver`` are
    marked ``ready`` in the live store — evidence: the real scorer and
    access-check accepted them. Never raises.
    """
    store = store or LiveStore()
    try:
        from cores.direct_work_engine.workbank import get_workbank

        candidates = live_candidates_for_workbank(store=store)
        if not candidates:
            return {"promoted": 0, "reason": "no_candidates"}
        bank = get_workbank()
        summary = bank.daily_cycle(candidates, target=target or len(candidates))
        ready_ids = {item_id for item_id, item in bank._items.items() if getattr(item, "ready_to_deliver", False)}
        marked = mark_ready_from_workbank([SimpleNamespace(id=i) for i in ready_ids], store)
        ledger_sync = _sync_advertised_to_ledger(store)
        return {
            "candidates": len(candidates),
            "workbank_summary": summary if isinstance(summary, dict) else str(summary),
            "ready_to_deliver": len(ready_ids),
            "marked_ready": marked,
            "ledger_advertised": ledger_sync,
        }
    except Exception as exc:
        logger.warning("promote_live_to_workbank failed: %s", exc)
        return {"error": str(exc)}


def _sync_advertised_to_ledger(store: LiveStore) -> int:
    """Record advertised rewards in the Revenue Ledger (never as income).

    Only items with a numeric reward and an actionable status get an
    ``advertised`` entry — estimates stay in the advertised bucket.
    """
    try:
        from cores.opportunity.revenue_ledger import RevenueLedger

        ledger = RevenueLedger()
        count = 0
        for key, opp in store._items.items():
            if opp.status in ("expired", "rejected"):
                continue
            reward = opp.reward
            if not isinstance(reward, (int, float)) or reward <= 0:
                continue
            item_id = f"live:{key}"
            existing = ledger._store.get(item_id)
            latest = ((existing or {}).get("payload") or {}).get("finance", {}).get("latest", {})
            if "advertised" in latest:
                continue
            res = ledger.record_amount(
                item_id,
                "advertised",
                float(reward),
                currency=opp.currency or "USD",
                evidence={"source": "live_pipeline", "url": opp.url},
            )
            if "entry" in res:
                count += 1
        return count
    except Exception as exc:
        logger.warning("ledger advertised sync failed: %s", exc)
        return -1


def mark_ready_from_workbank(
    scored: list[Any],
    store: LiveStore | None = None,
) -> int:
    """Mark live opportunities whose DWE twin passed Work Bank selection.

    ``scored`` are the WorkItems/opportunities returned by a daily_cycle run;
    we match on the ``live:platform:id`` id prefix and flip status to
    ``ready`` — evidence: the real scorer accepted them.
    """
    store = store or LiveStore()
    ready_ids = {getattr(item, "opportunity_id", None) or getattr(item, "id", "") for item in scored}
    count = 0
    for key, opp in store._items.items():
        if f"live:{key}" in ready_ids and opp.status in (
            "discovered",
            "eligibility_checked",
        ):
            opp.status = "ready"
            count += 1
    if count:
        store.save()
    return count


# --- Eligibility evaluation (evidence-based, unknown stays unknown) ---

# Platform key → likely catalog source names (fuzzy match fallback).
_PLATFORM_SOURCE_HINTS: dict[str, list[str]] = {
    "algora": ["Algora"],
    "opire": ["Opire"],
    "issuehunt": ["IssueHunt"],
    "superteam": ["Superteam Earn", "Superteam"],
    "github": ["GitHub"],
    "github_sponsors": ["GitHub Sponsors"],
    "onlydust": ["OnlyDust"],
    "ethglobal": ["ETHGlobal", "DoraHacks"],
    "codeforai": ["Code4AI", "CodeForAI"],
    "freelancer": ["Freelancer"],
    "opencollective": ["Open Collective", "OpenCollective"],
    "polar": ["Polar"],
    "bountysource": ["BountySource"],
    "hackerone": ["HackerOne"],
    "bugcrowd": ["Bugcrowd"],
    "intigriti": ["Intigriti"],
    "yeswehack": ["YesWeHack"],
    "immunefi": ["Immunefi"],
    "synack": ["Synack"],
    "cantina": ["Cantina"],
    "sherlock": ["Sherlock"],
    "code4rena": ["Code4rena", "Code4RENA"],
    "codehawks": ["CodeHawks", "Cyfrin"],
    "makefun": ["make.fun"],
}


def _catalog_index() -> dict[str, Any]:
    """name-lowered → SourceDefinition from the canonical catalog."""
    try:
        from cores.opportunity.sources_expansion import get_all_sources

        return {s.name.strip().lower(): s for s in get_all_sources()}
    except Exception:
        return {}


def _match_source(opp: LiveOpportunity, index: dict[str, Any]) -> Any | None:
    for hint in _PLATFORM_SOURCE_HINTS.get(opp.platform, []):
        src = index.get(hint.lower())
        if src is not None:
            return src
    # Fallback: substring match on platform name
    for name, src in index.items():
        if opp.platform in name or name in opp.platform:
            return src
    return None


def evaluate_eligibility(opp: LiveOpportunity, catalog: dict[str, Any] | None = None) -> dict[str, Any]:
    """Evaluate one live opportunity against catalog eligibility metadata.

    Returns per-dimension status: ``yes`` / ``no`` / ``unknown`` — unknown
    is never collapsed into no. Evidence cites the catalog source used.
    """
    catalog = catalog if catalog is not None else _catalog_index()
    src = _match_source(opp, catalog)

    def _tri(state: bool | None) -> str:
        return "unknown" if state is None else ("yes" if state else "no")

    report: dict[str, Any] = {
        "opportunity_id": opp.dedup_key(),
        "platform": opp.platform,
        "argentina_compatible": "unknown",
        "payment_method": "unknown",
        "requires_account": "unknown",
        "requires_interview": "unknown",
        "requires_experience": "unknown",
        "requires_portfolio": "unknown",
        "requires_assessment": "unknown",
        "blockers": [],
        "evidence": "no_catalog_match",
    }
    if src is None:
        return report

    report["evidence"] = f"catalog:{src.name}"
    report["argentina_compatible"] = _tri(getattr(src, "argentina_ok", None))
    report["requires_account"] = _tri(getattr(src, "requires_account", None))
    report["requires_interview"] = _tri(getattr(src, "requires_interview", None))
    report["requires_experience"] = _tri(getattr(src, "requires_experience", None))
    report["requires_portfolio"] = _tri(getattr(src, "requires_portfolio", None))
    report["requires_assessment"] = _tri(getattr(src, "requires_assessment", None))

    # Payment fallback evidence from expansion metadata (keyed by
    # lowercase source name; value is a dict with a "fallback" strategy).
    try:
        from cores.opportunity.sources_expansion import PAYMENT_FALLBACKS

        fb = PAYMENT_FALLBACKS.get(src.name.lower())
        if fb:
            report["payment_method"] = "fallback_available"
            report["payment_fallbacks"] = fb
        elif getattr(src, "argentina_ok", False):
            report["payment_method"] = "platform_supported"
    except Exception:
        pass

    if report["argentina_compatible"] == "no" and report["payment_method"] == "unknown":
        report["blockers"].append("no_argentina_path")
    return report


def run_eligibility_check(store: LiveStore | None = None, limit: int = 1000) -> dict[str, Any]:
    """Evaluate eligibility for all discovered opportunities; persist results.

    Transitions ``discovered`` → ``eligibility_checked`` only when a catalog
    match produced evidence; unmatched items stay ``discovered``.
    """
    store = store or LiveStore()
    catalog = _catalog_index()
    checked = 0
    matched = 0
    for opp in store.all(status="discovered")[:limit]:
        report = evaluate_eligibility(opp, catalog)
        opp.raw["eligibility"] = report
        if report["evidence"] != "no_catalog_match":
            matched += 1
            opp.status = "eligibility_checked"
            checked += 1
    store.save()
    return {
        "evaluated": len(store.all(status="discovered")) + checked,
        "catalog_matched": matched,
        "moved_to_eligibility_checked": checked,
        "catalog_size": len(catalog),
    }


async def scheduled_live_scan() -> dict[str, Any]:
    """Scheduler entry point: full live scan + eligibility refresh.

    Runs all fetchers, dedups, then re-evaluates eligibility for items
    still in ``discovered``. Never raises — failures are in the report.
    """
    try:
        report = await run_live_scan()
        report["ethics_screen"] = screen_store()
        elig = run_eligibility_check()
        report["eligibility"] = elig
        # Bridge the scan→work gap: scored live items must reach WorkBank
        # automatically — promotion was manual-API-only and starved the
        # pipeline (V6.1 audit: 0 ready_to_deliver items ever produced).
        report["workbank_promotion"] = promote_live_to_workbank()
        return report
    except Exception as exc:  # pragma: no cover - scheduler safety
        logger.exception("scheduled_live_scan failed")
        return {"error": str(exc)}


# --- Ethics screen + execution preparation ---

# Patterns that disqualify an opportunity regardless of reward: abuse,
# evasion, or work OWNEX must never automate.
# Substrings that mark abuse/evasion work. Kept specific: generic terms
# like "bypass" or "spam" appear legitimately in security assessments.
ETHICS_BLOCKLIST: tuple[str, ...] = (
    "solve captcha",
    "captcha solving",
    "solve hcaptcha",
    "solve recaptcha",
    "hcaptcha",
    "hcapcha",
    "recaptcha",
    "auto solve",
    "credential stuffing",
    "account takeover",
    "ddos attack",
    "astroturf",
    "fake reviews",
    "evade detection",
    "bypass paywall",
    "scrape.*bypass",
)


def ethics_screen(opp: LiveOpportunity) -> list[str]:
    """Return block reasons; empty list = passes the ethics screen."""
    haystack = f"{opp.title} {opp.description} {' '.join(opp.tags)}".lower()
    return [p for p in ETHICS_BLOCKLIST if p in haystack]


# Test/junk hygiene: placeholder repos, demo projects and literal "test"
# bounty listings must never reach the execution queue. Conservative —
# matches repo slug or title markers, not generic words like "testing".
_JUNK_REPO_SLUGS = {"test", "testing", "demo", "sample", "example", "project-a", "test-repo"}
_JUNK_TITLE_MARKERS = ("test bug bounty", "test bounty", "bounty test", "demo bounty")


def quality_screen(opp: LiveOpportunity) -> list[str]:
    """Return hygiene rejection reasons; empty = passes."""
    reasons: list[str] = []
    title = (opp.title or "").lower()
    url = (opp.url or "").lower()
    for marker in _JUNK_TITLE_MARKERS:
        if marker in title:
            reasons.append(f"junk_title:{marker}")
    # github.com/{owner}/{repo}/... → repo slug check
    if "github.com/" in url:
        parts = url.split("github.com/", 1)[1].split("/")
        if len(parts) >= 2:
            repo = parts[1].split("?")[0].split("#")[0]
            if repo in _JUNK_REPO_SLUGS:
                reasons.append(f"junk_repo:{repo}")
    return reasons


def screen_store(store: LiveStore | None = None) -> dict[str, Any]:
    """Reject stored items that fail the ethics or quality screens."""
    store = store or LiveStore()
    rejected = 0
    quality_rejected = 0
    for opp in store.all():
        if opp.status in ("expired", "rejected"):
            continue
        reasons = ethics_screen(opp)
        qreasons = quality_screen(opp)
        if qreasons:
            quality_rejected += 1
        if reasons or qreasons:
            opp.status = "rejected"
            opp.raw["rejection"] = {
                "reason": "ethics_screen" if reasons else "quality_screen",
                "matched": reasons + qreasons,
            }
            rejected += 1
    store.save()
    return {"rejected": rejected, "quality_rejected": quality_rejected}


def _default_workspaces_dir() -> Path:
    base = os.environ.get("OWNEX_DATA_DIR")
    root = Path(base) if base else Path(__file__).resolve().parents[2] / "data"
    return root / "workspaces"


_GITHUB_ISSUE_RE = __import__("re").compile(r"github\.com/([^/]+/[^/]+)/(?:issues|pull)/(\d+)", __import__("re").I)


async def _fetch_github_issue(url: str) -> dict[str, Any] | None:
    """Fetch public GitHub issue/PR metadata (no auth needed for public repos)."""
    import httpx

    m = _GITHUB_ISSUE_RE.search(url)
    if not m:
        return None
    repo, number = m.group(1), m.group(2)
    kind = "issues" if "/issues/" in url else "pulls"
    api = f"https://api.github.com/repos/{repo}/{kind}/{number}"
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.get(api, headers={"Accept": "application/vnd.github+json"})
            if resp.status_code != 200:
                return {
                    "error": f"github_api_{resp.status_code}",
                    "repo": repo,
                    "number": number,
                }
            data = resp.json()
            return {
                "repo": repo,
                "number": int(number),
                "kind": kind,
                "title": data.get("title"),
                "body": (data.get("body") or "")[:8000],
                "state": data.get("state"),
                "labels": [label.get("name") for label in data.get("labels", [])],
                "html_url": data.get("html_url"),
                "comments": data.get("comments"),
                "created_at": data.get("created_at"),
                "bounty_hint": _extract_bounty_amount(data.get("body") or ""),
            }
    except Exception as exc:
        return {"error": str(exc), "repo": repo, "number": number}


def _extract_bounty_amount(text: str) -> float | None:
    """Best-effort bounty amount from issue body (USD markers)."""
    import re

    for pat in (r"\$\s?(\d[\d,]*)", r"(\d[\d,]*)\s?(?:USD|usd|dollars)"):
        m = re.search(pat, text)
        if m:
            try:
                return float(m.group(1).replace(",", ""))
            except ValueError:
                continue
    return None


_DIFFICULTY_SIGNALS = {
    "easy": (
        "good first issue",
        "good-first-issue",
        "documentation",
        "typo",
        "beginner",
    ),
    "hard": ("security", "crypto", "performance", "refactor", "breaking"),
}


def estimate_task(opp: LiveOpportunity, issue: dict[str, Any] | None = None) -> dict[str, Any]:
    """Heuristic difficulty/effort/reward estimate — honest guess, not a promise."""
    labels = " ".join((issue or {}).get("labels") or []).lower()
    title = f"{opp.title} {opp.description}".lower()
    haystack = f"{labels} {title}"
    if any(s in haystack for s in _DIFFICULTY_SIGNALS["hard"]):
        difficulty = "hard"
    elif any(s in haystack for s in _DIFFICULTY_SIGNALS["easy"]):
        difficulty = "easy"
    else:
        difficulty = "medium"
    effort_hours = {"easy": 1.0, "medium": 4.0, "hard": 12.0}[difficulty]
    reward = _positive_finite_amount(opp.reward)
    bounty = (issue or {}).get("bounty_hint")
    effective_reward_amount = _positive_finite_amount(bounty) or reward
    currency = str(opp.currency or "USD").strip().upper()
    effective_reward_usd = _usd_native_amount(effective_reward_amount, currency)
    reward_value_status = (
        "USD_NATIVE" if effective_reward_usd is not None
        else "UNCONVERTED_CURRENCY" if effective_reward_amount is not None
        else "AMOUNT_UNKNOWN"
    )
    return {
        "difficulty": difficulty,
        "estimated_effort_hours": effort_hours,
        "advertised_reward": reward,
        "currency": currency,
        "bounty_hint": bounty,
        "effective_reward_amount": effective_reward_amount,
        "effective_reward_usd": effective_reward_usd,
        "reward_value_status": reward_value_status,
        "note": "heuristic effort estimate; only native USD amounts are comparable in USD until an evidence-backed FX conversion is available",
    }


async def _fetch_github_repo(repo: str) -> dict[str, Any] | None:
    """Public repo metadata for execution planning (no auth)."""
    import httpx

    try:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.get(
                f"https://api.github.com/repos/{repo}",
                headers={"Accept": "application/vnd.github+json"},
            )
            if resp.status_code != 200:
                return {"error": f"github_api_{resp.status_code}", "repo": repo}
            d = resp.json()
            return {
                "repo": repo,
                "language": d.get("language"),
                "default_branch": d.get("default_branch"),
                "stars": d.get("stargazers_count"),
                "open_issues": d.get("open_issues_count"),
                "archived": d.get("archived"),
                "clone_url": d.get("clone_url"),
            }
    except Exception as exc:
        return {"error": str(exc), "repo": repo}


_GITHUB_TIMELINE_RE = re.compile(r"github\.com/([^/]+/[^/]+)/issues/(\d+)", re.I)


async def _fetch_competing_prs(url: str) -> dict[str, Any]:
    """Count open PRs cross-referencing a GitHub issue (bounty competition).

    Winner-take-all bounty platforms (IssueHunt, Algora) lose EV when
    several PRs already compete — V4 requires checking before investing
    agent execution time. Returns counts only; never raises.
    """
    m = _GITHUB_TIMELINE_RE.search(url or "")
    if not m:
        return {"checked": False}
    repo, number = m.group(1), m.group(2)
    try:
        import httpx

        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(
                f"https://api.github.com/repos/{repo}/issues/{number}/timeline",
                headers={
                    "Accept": "application/vnd.github.mockingbird-preview+json",
                    "User-Agent": "OWNEX-bounty-discovery/1.0",
                },
                params={"per_page": 100},
            )
        if resp.status_code != 200:
            return {"checked": False, "error": f"HTTP {resp.status_code}"}
        events = resp.json() if isinstance(resp.json(), list) else []
        open_prs = closed_prs = 0
        for e in events:
            if e.get("event") != "cross-referenced":
                continue
            src = (e.get("source") or {}).get("issue") or {}
            if not src.get("pull_request"):
                continue
            if src.get("state") == "open":
                open_prs += 1
            else:
                closed_prs += 1
        return {
            "checked": True,
            "open_prs": open_prs,
            "closed_prs": closed_prs,
            "competition": "high" if open_prs >= 3 else "medium" if open_prs >= 1 else "low",
        }
    except Exception as exc:
        logger.warning("competing PR check failed for %s: %s", url, exc)
        return {"checked": False, "error": str(exc)}


_CONTEST_REPO_RE = re.compile(r"Repository:\s*([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)", re.I)
_CONTEST_COMMIT_RE = re.compile(r"Commit:\s*([0-9a-f]{40})", re.I)


async def _fetch_contest_scope(url: str) -> dict[str, Any]:
    """Extract repository + pinned commit from a contest page (Cantina etc.).

    Returns ``{repo, commit, scope_text}`` or ``{error}``. Read-only GET;
    never raises.
    """
    try:
        import httpx

        async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
            resp = await client.get(url, headers={"User-Agent": "OWNEX-audit-prep/1.0"})
        if resp.status_code != 200:
            return {"error": f"HTTP {resp.status_code}"}
        text = re.sub(r"<[^>]+>", " ", resp.text)
        text = re.sub(r"\s+", " ", text)
        repo_m = _CONTEST_REPO_RE.search(text)
        commit_m = _CONTEST_COMMIT_RE.search(text)
        if not repo_m or not commit_m:
            return {"error": "scope fields not found on page"}
        scope_m = re.search(r"Files / directories in scope:([^|]{0,300})", text, re.I)
        # Entry fee (e.g. Cantina "$30 USDC one-time"): parsed, never paid.
        fee_m = re.search(r"\$\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*(USDC|USD|USDT)", text, re.I)
        return {
            "repo": repo_m.group(1),
            "commit": commit_m.group(1),
            "scope_text": (scope_m.group(1).strip() if scope_m else ""),
            "entry_fee_usd": float(fee_m.group(1).replace(",", "")) if fee_m else None,
            "entry_fee_currency": fee_m.group(2).upper() if fee_m else None,
            "page_url": url,
        }
    except Exception as exc:
        logger.warning("contest scope fetch failed for %s: %s", url, exc)
        return {"error": str(exc)}


async def _clone_at_commit(repo: str, commit: str, dest: Path, timeout: int = 300) -> dict[str, Any]:
    """Clone a public repo and checkout an exact commit (audit scope).

    Never overwrites an existing non-empty dest. Verifies HEAD matches
    the requested commit — evidence, not assumption.
    """
    import asyncio

    if dest.exists() and any(dest.iterdir()):
        return {"cloned": True, "path": str(dest), "note": "already present"}
    dest.mkdir(parents=True, exist_ok=True)
    clone_url = f"https://github.com/{repo}.git"
    proc = await asyncio.create_subprocess_exec(
        "git",
        "clone",
        clone_url,
        str(dest),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        _, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except TimeoutError:
        proc.kill()
        return {"cloned": False, "error": f"clone timeout after {timeout}s"}
    if proc.returncode != 0:
        return {"cloned": False, "error": (stderr or b"").decode(errors="replace")[:300]}

    proc = await asyncio.create_subprocess_exec(
        "git",
        "-C",
        str(dest),
        "checkout",
        commit,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    _, stderr = await asyncio.wait_for(proc.communicate(), timeout=60)
    if proc.returncode != 0:
        return {"cloned": False, "error": f"checkout failed: {(stderr or b'').decode(errors='replace')[:300]}"}

    proc = await asyncio.create_subprocess_exec(
        "git",
        "-C",
        str(dest),
        "rev-parse",
        "HEAD",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    out, _ = await proc.communicate()
    head = (out or b"").decode().strip()
    return {
        "cloned": head == commit,
        "path": str(dest),
        "head": head,
        "expected_commit": commit,
        "error": None if head == commit else f"HEAD mismatch: {head}",
    }


async def _clone_repo(clone_url: str, dest: Path, timeout: int = 120) -> dict[str, Any]:
    """Shallow-clone a public repo into the workspace (read-only prep step).

    Never raises — clone failure is evidence, not a crash. Uses
    ``--depth 1`` to keep it fast; no credentials, public repos only.
    """
    import asyncio

    if dest.exists() and any(dest.iterdir()):
        return {"cloned": True, "path": str(dest), "note": "already present"}
    dest.mkdir(parents=True, exist_ok=True)
    proc = await asyncio.create_subprocess_exec(
        "git",
        "clone",
        "--depth",
        "1",
        clone_url,
        str(dest),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        _, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except TimeoutError:
        proc.kill()
        return {"cloned": False, "error": f"clone timeout after {timeout}s"}
    if proc.returncode != 0:
        return {
            "cloned": False,
            "error": (stderr or b"").decode(errors="replace")[:300],
        }
    return {"cloned": True, "path": str(dest)}


async def prepare_execution(
    opportunity_key: str,
    store: LiveStore | None = None,
    workspaces_dir: str | Path | None = None,
    clone: bool = True,
) -> dict[str, Any]:
    """Prepare a READY/verified opportunity for assisted execution.

    Fetches public issue metadata when the URL is a GitHub issue/PR,
    creates an isolated workspace with the evidence pack, and marks the
    opportunity ``in_progress``. No submission, claim, or external write
    happens here — delivery requires explicit human approval.
    """
    store = store or LiveStore()
    opp = store._items.get(opportunity_key)
    if opp is None:
        return {"error": f"unknown opportunity: {opportunity_key}"}
    if opp.status in ("expired", "rejected"):
        return {"error": f"opportunity is {opp.status}", "key": opportunity_key}

    reasons = ethics_screen(opp)
    if reasons:
        opp.status = "rejected"
        opp.raw["rejection"] = {"reason": "ethics_screen", "matched": reasons}
        store.save()
        return {"error": "ethics_screen", "matched": reasons}

    from cores.opportunity.task_classifier import classify as _classify_task

    task_kind = _classify_task(opp)["kind"]
    if task_kind == "out_of_scope":
        return {
            "error": "out_of_scope",
            "key": opportunity_key,
            "kind": task_kind,
            "detail": "Sponsorships/freelance/employment are outside the Income Engine scope",
        }

    ws_root = Path(workspaces_dir) if workspaces_dir else _default_workspaces_dir()
    ws_dir = ws_root / opportunity_key.replace(":", "_").replace("/", "_")
    ws_dir.mkdir(parents=True, exist_ok=True)

    evidence: dict[str, Any] = {"url": opp.url, "platform": opp.platform}
    issue: dict[str, Any] | None = None
    repo_info: dict[str, Any] | None = None
    if "github.com" in opp.url:
        issue = await _fetch_github_issue(opp.url)
        evidence["github_issue"] = issue
        m = _GITHUB_ISSUE_RE.search(opp.url)
        if m and issue and not issue.get("error"):
            repo_info = await _fetch_github_repo(m.group(1))
            evidence["github_repo"] = repo_info
    estimate = estimate_task(opp, issue)

    # Bounty competition check — open PRs already targeting the same issue.
    competing = await _fetch_competing_prs(opp.url)
    if competing.get("checked"):
        estimate["competition"] = competing
        estimate["note"] += f"; {competing['open_prs']} open competing PR(s) — winner-take-all platforms lose EV under high competition"

    # Assisted execution step 1: shallow-clone the target repo so the
    # executor/human works on real code, not just metadata.
    clone_result: dict[str, Any] | None = None
    if clone and repo_info and repo_info.get("clone_url") and not repo_info.get("archived"):
        clone_result = await _clone_repo(repo_info["clone_url"], ws_dir / "repo")
        evidence["clone"] = clone_result

    # Audit contests: scope lives on the contest page, not a GitHub issue —
    # fetch repository + pinned commit and clone at that exact commit.
    contest_scope: dict[str, Any] | None = None
    if task_kind == "audit_contest" and clone:
        contest_scope = await _fetch_contest_scope(opp.url)
        evidence["contest_scope"] = contest_scope
        if contest_scope.get("repo") and contest_scope.get("commit"):
            scope_clone = await _clone_at_commit(contest_scope["repo"], contest_scope["commit"], ws_dir / "repo")
            evidence["clone"] = scope_clone
            clone_result = scope_clone
        estimate["scope"] = contest_scope
        # ETAPA 8 (V4.3): prize pool is NOT an individual reward. Without
        # grounded win/acceptance probabilities EV stays UNKNOWN — the pool
        # only ranks relative attractiveness, never expected payout.
        pool_amount = _positive_finite_amount(estimate.get("effective_reward_amount")) or _positive_finite_amount(opp.reward)
        pool_usd = _usd_native_amount(pool_amount, opp.currency)
        pool_currency = str(opp.currency or "").strip().upper() or None
        estimate["economics"] = {
            "kind": "AUDIT_CONTEST",
            "total_prize_pool_usd": pool_usd,
            "total_prize_pool_amount": pool_amount,
            "total_prize_pool_currency": pool_currency,
            "reward_value_status": "USD_NATIVE" if pool_usd is not None else "UNCONVERTED_CURRENCY" if pool_amount is not None else "AMOUNT_UNKNOWN",
            "individual_reward_range_usd": None,
            "entry_fee_usd": contest_scope.get("entry_fee_usd"),
            "entry_fee_currency": contest_scope.get("entry_fee_currency"),
            "estimated_execution_cost_usd": None,
            "payout_cost_usd": None,
            "eligibility": "HUMAN_ONBOARDING_REQUIRED" if contest_scope.get("entry_fee_usd") else "UNKNOWN",
            "competition_level": "UNKNOWN",
            "effort_estimate": estimate.get("estimated_effort_hours"),
            "autonomy_score": None,
            "ev_status": "EV_UNKNOWN",
            "note": "prize pool is shared across all valid findings; never treat as individual expected reward",
        }

    # Evidence pack — everything the executor/human needs, persisted.
    (ws_dir / "opportunity.json").write_text(__import__("json").dumps({**opp.to_dict(), "raw_keys": list(opp.raw.keys())}, indent=2, default=str))
    lines = [
        f"# {opp.title}",
        "",
        f"- Platform: {opp.platform}",
        f"- Reward (advertised): {opp.reward} {opp.currency}",
        f"- URL: {opp.url}",
        f"- Status: {opp.status}",
        f"- Prepared at: {datetime.now(UTC).isoformat()}",
        "",
        "## Description",
        "",
        opp.description or "(none)",
        "",
    ]
    if issue and not issue.get("error"):
        lines += [
            "## GitHub Issue (fetched)",
            "",
            f"- Repo: {issue['repo']} · #{issue['number']} ({issue['kind']})",
            f"- State: {issue['state']} · Labels: {', '.join(issue.get('labels') or [])}",
            f"- Bounty hint in body: {issue.get('bounty_hint')}",
            "",
            "### Body",
            "",
            issue.get("body") or "(empty)",
            "",
        ]
    if repo_info and not repo_info.get("error"):
        lines += [
            "## Repository (fetched)",
            "",
            f"- Repo: {repo_info['repo']} · Language: {repo_info.get('language')} · Branch: {repo_info.get('default_branch')}",
            f"- Stars: {repo_info.get('stars')} · Open issues: {repo_info.get('open_issues')} · Archived: {repo_info.get('archived')}",
            f"- Clone: `{repo_info.get('clone_url')}`",
            "",
        ]
    if clone_result:
        lines += [
            "## Workspace clone",
            "",
            f"- Status: {'cloned' if clone_result.get('cloned') else 'FAILED'}",
            f"- Path: `{clone_result.get('path', 'n/a')}`",
            f"- Error: {clone_result.get('error', 'none')}",
            "",
        ]
    lines += [
        "## Execution plan",
        "",
        f"- Estimated difficulty: **{estimate['difficulty']}** (~{estimate['estimated_effort_hours']}h heuristic)",
        f"- Advertised reward: {estimate['advertised_reward']} {estimate['currency']} (bounty hint: {estimate['bounty_hint']}) — NOT confirmed income",
        "",
        "1. Clone repo / access platform",
        "2. Reproduce or understand the task",
        "3. Implement minimal fix/feature",
        "4. Run tests",
        "5. Prepare delivery (PR/issue comment/proposal)",
        "6. **Human approval required before any submission**",
        "",
    ]
    (ws_dir / "ISSUE.md").write_text("\n".join(lines))
    # Detailed per-kind execution plan (task_classifier): OWNEX-owned steps
    # vs human touchpoints — the semi-automatic cycle contract.
    from cores.opportunity.task_classifier import build_plan, classify

    task_meta = classify(opp)
    detailed_plan = build_plan(opp, task_meta)
    (ws_dir / "PLAN.md").write_text(
        __import__("json").dumps(
            {
                "estimate": estimate,
                "kind": task_meta["kind"],
                "reward_basis": task_meta["reward_basis"],
                "autonomy_score": task_meta["autonomy_score"],
                "human_touchpoints": detailed_plan["human_touchpoints"],
                "steps": detailed_plan["steps"],
            },
            indent=2,
        )
    )

    opp.status = "in_progress"
    opp.raw["execution"] = {
        "workspace": str(ws_dir),
        "prepared_at": datetime.now(UTC).isoformat(),
        "evidence": evidence,
        "estimate": estimate,
        "clone": clone_result,
        "task_kind": task_meta["kind"],
        "reward_basis": task_meta["reward_basis"],
        "detailed_plan": detailed_plan,
        "approval_required": True,
        "approval": {"approved": False},
    }
    store.save()
    return {
        "key": opportunity_key,
        "workspace": str(ws_dir),
        "status": "in_progress",
        "estimate": estimate,
        "clone": clone_result,
        "github_issue": issue,
        "github_repo": repo_info,
        "task_kind": task_meta["kind"],
        "detailed_plan": detailed_plan,
        "approval_required": True,
    }


async def analyze_workspace(
    opportunity_key: str,
    run_tests: bool = False,
    store: LiveStore | None = None,
) -> dict[str, Any]:
    """Analyze the cloned repo in a prepared workspace.

    Reuses the canonical ``RepoAnalyzer`` (language, test/build commands,
    frameworks, entry points) and optionally ``TestRunner``. Results are
    persisted to ``ANALYSIS.md``/``TEST_RESULTS.md`` in the workspace and
    into ``execution.analysis`` — real evidence, no claims.
    """
    store = store or LiveStore()
    opp = store._items.get(opportunity_key)
    if opp is None:
        return {"error": f"unknown opportunity: {opportunity_key}"}
    execution = (opp.raw or {}).get("execution") or {}
    ws = execution.get("workspace")
    repo = Path(ws) / "repo" if ws else None
    if not repo or not repo.exists():
        return {"error": "no cloned repo in workspace", "key": opportunity_key}

    from core.autonomy.repo_analyzer import RepoAnalyzer
    from core.autonomy.test_runner import TestRunner

    analyzer = RepoAnalyzer()
    info = await analyzer.analyze_repo(repo)
    analysis = {
        "language": info.language,
        "package_manager": info.package_manager,
        "test_command": info.test_command,
        "build_command": info.build_command,
        "framework": info.framework,
        "git_remote": info.git_remote,
        "test_files": len(info.test_files or []),
        "entry_points": (info.entry_points or [])[:10],
    }

    test_summary = None
    if run_tests:
        runner = TestRunner({"timeout": 120})
        summary = await runner.run_tests(repo, repo_info=info)
        test_summary = {
            "overall_success": summary.overall_success,
            "duration_s": round(summary.total_duration, 2),
            "best": (
                {
                    "command": summary.best_result.command,
                    "returncode": summary.best_result.returncode,
                    "passed": summary.best_result.passed,
                    "failed": summary.best_result.failed,
                    "skipped": summary.best_result.skipped,
                }
                if summary.best_result
                else None
            ),
            "commands_tried": summary.test_commands_tried,
        }

    ws_path = Path(ws)
    (ws_path / "ANALYSIS.md").write_text("# Repo analysis\n\n" + "\n".join(f"- {k}: {v}" for k, v in analysis.items()) + "\n")
    if test_summary:
        import json as _json

        (ws_path / "TEST_RESULTS.md").write_text(_json.dumps(test_summary, indent=2))

    execution["analysis"] = analysis
    if test_summary:
        execution["tests"] = test_summary
    opp.raw["execution"] = execution
    store.save()
    return {
        "key": opportunity_key,
        "analysis": analysis,
        "tests": test_summary,
        "workspace": ws,
    }


# External lifecycle states that require platform evidence to enter.
# ``prepared``/``in_progress`` are local; everything past them must cite
# an external source (URL, API response id, message screenshot ref).
EXTERNAL_TRANSITIONS: dict[str, set[str]] = {
    "in_progress": {"submitted", "rejected", "expired"},
    "submitted": {"accepted", "rejected", "expired"},
    "accepted": {"paid"},
    "paid": {"withdrawn"},
    "ready": {"in_progress", "rejected", "expired"},
    "eligibility_checked": {"ready", "in_progress", "rejected", "expired"},
    "discovered": {"in_progress", "rejected", "expired"},
}

# External status → canonical payment lifecycle state (V5.2).
# ``paid``/``withdrawn`` are resolved dynamically: they land on
# ``paid_verified``/``withdrawn_verified`` only when the method-specific
# evidence verifier passes, otherwise ``pending`` (paid claim unverified)
# or stay ``paid_verified`` (withdrawal claim unverified).
_EXTERNAL_STATIC_PAYMENT_STATE = {
    "accepted": "awarded",
    "rejected": "rejected",
    "expired": "expired",
}


def record_external_status(
    opportunity_key: str,
    status: str,
    evidence: dict[str, Any],
    store: LiveStore | None = None,
    amount: float | None = None,
    currency: str | None = None,
) -> dict[str, Any]:
    """Record an externally-observed lifecycle transition.

    ``submitted``/``accepted``/``paid``/``withdrawn``/``rejected``
    (external) require non-empty ``evidence`` — e.g.
    ``{"url": "...", "external_id": "..."}`` or ``{"api_response": {...}}``.

    V5.2 payment-state model: ``paid``/``withdrawn`` claims are routed
    through the method-specific evidence verifiers in
    ``cores.opportunity.payment_evidence`` (keyed by ``payout_method`` /
    ``payment_method`` inside evidence). Only a ``VERIFIED`` verdict moves
    ``payment_state`` to ``paid_verified``/``withdrawn_verified`` and only
    then does the amount reach the Revenue Ledger ``paid`` bucket and emit
    ``PAYMENT_CONFIRMED``. Anything else stays ``pending`` — an estimate,
    never income.
    """
    store = store or LiveStore()
    opp = store._items.get(opportunity_key)
    if opp is None:
        return {"error": f"unknown opportunity: {opportunity_key}"}
    if status not in {"submitted", "accepted", "rejected", "paid", "withdrawn", "expired"}:
        return {"error": f"invalid external status: {status}"}
    if not evidence:
        return {"error": "external status requires evidence", "status": status}
    allowed = EXTERNAL_TRANSITIONS.get(opp.status, set())
    if status not in allowed:
        return {
            "error": f"invalid transition {opp.status} → {status}",
            "allowed": sorted(allowed),
        }

    # Resolve the claimed amount + run method-specific verification BEFORE
    # mutating state, so the recorded payment_state is honest.
    amount_source = None
    paid_amount = None
    paid_currency = None
    verification = None
    verified = False
    if status in ("paid", "withdrawn"):
        paid_amount = amount
        if paid_amount is None and isinstance(evidence.get("amount"), (int, float)):
            paid_amount = float(evidence["amount"])
        if paid_amount is not None:
            amount_source = "explicit"
        else:
            paid_amount = opp.reward if isinstance(opp.reward, (int, float)) else 0.0
            amount_source = "advertised_fallback"
        paid_currency = currency or opp.currency or "USD"
        try:
            from cores.opportunity.payment_evidence import verify_payment_evidence

            verification = verify_payment_evidence(
                evidence.get("payout_method") or evidence.get("payment_method"),
                evidence,
                amount=float(paid_amount) if paid_amount else None,
                currency=paid_currency,
            )
            verified = verification.verified
        except Exception as exc:  # verifier failure must fail closed
            logger.warning("payment evidence verification failed for %s: %s", opportunity_key, exc)
            verified = False

    # Canonical payment lifecycle mapping (V5.2). ``paid_verified`` — the
    # income-recognition point — requires BOTH a verified payment event AND
    # an explicit amount: an advertised-fallback amount stays ``pending``
    # even when the payment itself verifies (V5.1 contract preserved).
    income_confirmed = verified and amount_source == "explicit"
    if status == "paid":
        opp.payment_state = "paid_verified" if income_confirmed else "pending"
    elif status == "withdrawn":
        # Funds reaching the destination is treasury movement, not new
        # income. Unverified withdrawal claim keeps paid_verified.
        opp.payment_state = "withdrawn_verified" if verified else "paid_verified"
    elif status in _EXTERNAL_STATIC_PAYMENT_STATE:
        opp.payment_state = _EXTERNAL_STATIC_PAYMENT_STATE[status]
    # "submitted" keeps the current payment_state (still advertised/awarded
    # until the platform adjudicates).

    opp.status = status
    opp.raw.setdefault("external_events", []).append(
        {
            "status": status,
            "payment_state": opp.payment_state,
            "evidence": evidence,
            "verification": verification.to_dict() if verification else None,
            "recorded_at": datetime.now(UTC).isoformat(),
        }
    )
    store.save()

    ledger_note = None
    if status == "paid":
        try:
            from cores.opportunity.revenue_ledger import RevenueLedger

            # Paid bucket ONLY on the income-recognition point: verified
            # evidence AND explicit amount. Advertised-fallback and
            # unverified claims stay in ``pending`` (estimates, never
            # income — V5.1 ``recorded_unverified_amount`` contract).
            amount_bucket = "paid" if income_confirmed else "pending"
            res = RevenueLedger().record_amount(
                f"live:{opportunity_key}",
                amount_bucket,
                float(paid_amount),
                currency=paid_currency,
                evidence={**evidence, "amount_source": amount_source},
                payout_method=evidence.get("payout_method") or evidence.get("payment_method"),
                paid_at=evidence.get("paid_at"),
            )
            ledger_note = (
                "recorded"
                if "entry" in res and amount_bucket == "paid" and "error" not in res
                else ("recorded_unverified_amount" if "entry" in res else res.get("error"))
            )
        except Exception as exc:
            ledger_note = f"ledger_sync_failed: {exc}"

    # Economic events (V4 §6 / V5.2): PAYMENT_CONFIRMED is emitted ONLY on
    # transition INTO paid_verified — i.e. status "paid" with a VERIFIED
    # verdict. advertised/awarded/pending claims never emit. CAPITAL_AVAILABLE
    # is published only after the Revenue Ledger reconciled the paid bucket.
    # Both are deduped by idempotency key and never move money. Failures are
    # logged, never fatal to the recorded status.
    events_note = None
    if status == "paid":
        if not income_confirmed:
            events_note = "suppressed_unverified_amount" if verified else "suppressed_unverified_payment"
        else:
            try:
                from cores.economy import events as eco_events
                from cores.economy import orchestrator as eco_orchestrator

                eco_events.emit_payment_confirmed(
                    f"live:{opportunity_key}",
                    float(paid_amount or 0.0),
                    str(paid_currency or "USD"),
                    evidence={
                        **evidence,
                        "amount_source": amount_source,
                        "payment_state": opp.payment_state,
                        "verification": verification.to_dict() if verification else None,
                        "opportunity_key": opportunity_key,
                    },
                    idempotency_key=(
                        f"live_paid:{opportunity_key}:{paid_amount}:{paid_currency}:"
                        f"{evidence.get('tx') or evidence.get('receipt') or evidence.get('external_id') or ''}"
                    ),
                )
                if ledger_note == "recorded":
                    eco_orchestrator.publish_capital_event()
                    events_note = "emitted"
                else:
                    events_note = "payment_confirmed_only_ledger_unreconciled"
            except Exception as exc:
                events_note = f"events_failed: {exc}"
                logger.warning("economic event emission failed for %s: %s", opportunity_key, exc)
    elif status == "withdrawn":
        # WITHDRAWN_VERIFIED is treasury movement — income was already
        # recognized at PAID_VERIFIED. No second PAYMENT_CONFIRMED.
        events_note = "withdrawal_recorded_no_new_income"
    return {
        "key": opportunity_key,
        "status": status,
        "payment_state": opp.payment_state,
        "verified": verified if status in ("paid", "withdrawn") else None,
        "ledger": ledger_note,
        "amount_source": amount_source,
        "events": events_note,
        "note": "external status recorded with evidence",
    }


def draft_payment_inquiry(
    opportunity_key: str,
    store: LiveStore | None = None,
) -> dict[str, Any]:
    """Draft a private message asking the poster to confirm payment terms.

    Used when eligibility shows no verified Argentina payout path but a
    fallback (private_message/crypto/Payoneer) exists. The draft asks for
    amount, currency, fees, timing and method — per the rule: no paid
    work starts without written payment terms. Nothing is sent.
    """
    store = store or LiveStore()
    opp = store._items.get(opportunity_key)
    if opp is None:
        return {"error": f"unknown opportunity: {opportunity_key}"}
    elig = (opp.raw or {}).get("eligibility") or {}
    fallbacks_raw = elig.get("payment_fallbacks") or []
    fallbacks = [fallbacks_raw] if isinstance(fallbacks_raw, dict) else list(fallbacks_raw)
    advertised = opp.reward if isinstance(opp.reward, (int, float)) else "[CONFIRM]"
    currency = opp.currency or "[CONFIRM]"
    if fallbacks:
        fb0 = fallbacks[0] if isinstance(fallbacks[0], dict) else {}
        method = str(fb0.get("fallback") or fb0.get("notes") or fallbacks[0])
    else:
        method = "[CONFIRM — e.g. crypto/Payoneer/wire]"
    draft = f"""Hi — I'm interested in this opportunity ({opp.title}).

Before starting, could you confirm the payment terms in writing?

- Amount: {advertised} {currency} (advertised — please confirm final amount)
- Currency: {currency}
- Fees / who covers platform or transfer fees: [CONFIRM]
- Payment timing: [CONFIRM — e.g. on merge, Net-30, milestone]
- Payment method: {method}
- Any requirements on my side (invoice, ID, account type): [CONFIRM]

Thanks!
"""
    out: dict[str, Any] = {
        "key": opportunity_key,
        "platform": opp.platform,
        "advertised_reward": advertised,
        "currency": currency,
        "fallbacks": fallbacks,
        "draft": draft,
        "note": "draft only — nothing sent; send manually after human review",
    }
    ws = ((opp.raw or {}).get("execution") or {}).get("workspace")
    if ws and Path(ws).exists():
        (Path(ws) / "PAYMENT_INQUIRY.md").write_text(draft)
        out["saved_to"] = str(Path(ws) / "PAYMENT_INQUIRY.md")
    return out


def record_approval(
    opportunity_key: str,
    approved: bool,
    approved_by: str = "user",
    note: str = "",
    store: LiveStore | None = None,
) -> dict[str, Any]:
    """Record the human approval decision for a prepared opportunity.

    This is the ONLY gate before any future submission path. Approval is
    recorded with timestamp + actor; it does not submit anything itself.
    """
    store = store or LiveStore()
    opp = store._items.get(opportunity_key)
    if opp is None:
        return {"error": f"unknown opportunity: {opportunity_key}"}
    execution = opp.raw.get("execution") or {}
    if not execution.get("workspace"):
        return {"error": "opportunity not prepared", "key": opportunity_key}
    execution["approval"] = {
        "approved": bool(approved),
        "approved_by": approved_by,
        "note": note,
        "at": datetime.now(UTC).isoformat(),
    }
    opp.raw["execution"] = execution
    # Mirror approval into the workspace evidence pack.
    ws = Path(execution["workspace"])
    if ws.exists():
        (ws / "APPROVAL.json").write_text(__import__("json").dumps(execution["approval"], indent=2))
    store.save()
    return {
        "key": opportunity_key,
        "approved": bool(approved),
        "approved_by": approved_by,
        "note": "approval recorded; no submission performed",
    }


# ---------------------------------------------------------------------------
# Revenue-first prioritization (REVENUE_FIRST_ENGINEERING.md §3)
# ---------------------------------------------------------------------------

_TERMINAL_STATUSES = {"expired", "rejected", "paid", "withdrawn"}

# Blended AI execution cost estimate (USD per agent-hour). Covers local
# models (near-zero marginal) plus paid-model usage for planning/review.
# Configurable; the estimate is labeled as such — never treated as billed cost.
_AI_COST_PER_HOUR_USD = float(os.environ.get("OWNEX_AI_COST_PER_HOUR_USD", "1.5"))
# Hard cap on estimated AI spend per project (USD). Executions must stop
# when the estimate exceeds this or net reward goes non-positive.
_MAX_AI_COST_PER_PROJECT_USD = float(os.environ.get("OWNEX_MAX_AI_COST_PER_PROJECT_USD", "25.0"))

_BARRIER_PENALTIES = {
    "requires_interview": 6.0,
    "requires_experience": 8.0,
    "requires_portfolio": 5.0,
    "requires_assessment": 6.0,
    "requires_account": 2.0,
}


def _parse_ts(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


# Funding states — an open issue + bounty badge + active repo is NOT
# authorization to execute. Only the last state implies verified money.
FUNDING_BADGE_DETECTED = "FUNDING_BADGE_DETECTED"
FUNDING_ACTIVE_VERIFIED = "FUNDING_ACTIVE_VERIFIED"
PAYOUT_ROUTE_VERIFIED = "PAYOUT_ROUTE_VERIFIED"


def assess_funding_state(opp: LiveOpportunity) -> dict[str, Any]:
    """Classify funding evidence honestly.

    ``FUNDING_BADGE_DETECTED`` — a reward/badge signal exists (advertised
    amount, 'funded' label, bounty platform listing). This is the ceiling
    for anything OWNEX has not verified against the funding platform.
    ``FUNDING_ACTIVE_VERIFIED`` requires a platform-side check (e.g.
    IssueHunt deposit status, bounty API) — not yet implemented.
    ``PAYOUT_ROUTE_VERIFIED`` requires the owner's account + confirmed
    withdrawal method for their country — human-gated, never automatic.
    """
    reward = opp.reward if isinstance(opp.reward, (int, float)) else 0.0
    text = f"{opp.title} {opp.description}".lower()
    badge = reward > 0 or "funded" in text or "bounty" in text
    # Competition signals already present in raw payloads.
    subs = opp.raw.get("submission_count")
    comments = opp.raw.get("comment_count") or opp.raw.get("comments")
    competition = {
        "submission_count": subs if isinstance(subs, (int, float)) else None,
        "comment_count": comments if isinstance(comments, (int, float)) else None,
        "open_pr_check": "not_performed",  # requires GitHub API audit per candidate
    }
    state = FUNDING_BADGE_DETECTED if badge else "NO_FUNDING_SIGNAL"
    return {
        "funding_state": state,
        "badge_detected": bool(badge),
        "active_verified": state == FUNDING_ACTIVE_VERIFIED,
        "payout_route_verified": False,  # always human-gated until owner verifies
        "execution_authorized": False,  # badge alone never authorizes work
        "competition": competition,
        "note": "open issue + funded badge + active repo != executable opportunity",
    }


def platform_track_record(platform: str, ledger: Any | None = None) -> dict[str, Any]:
    """Measured per-platform outcome stats from the Revenue Ledger.

    ``reward_realization_rate`` = items with verified ``paid`` /
    items with ``advertised`` (0.0 when advertised exist but nothing
    was ever paid — that is a measured fact, not missing data).
    ``time_to_first_payout_days`` = first ``paid`` ``recorded_at`` minus
    first ``advertised`` ``recorded_at`` for the platform.

    ``data_status`` is ``"ok"`` once any item reached ``paid``;
    otherwise ``"no_payouts_yet"`` — callers must not treat absent
    payout history as bad history beyond the measured zero rate.
    """
    try:
        from cores.opportunity.revenue_ledger import RevenueLedger

        ledger = ledger or RevenueLedger()
    except Exception:
        return {"platform": platform, "data_status": "unavailable"}

    prefix = f"live:{platform}:"
    adv_times: list[datetime] = []
    paid_times: list[datetime] = []
    n_advertised = n_paid = 0
    for item_id, item in (ledger._store._items or {}).items():
        if not str(item_id).startswith(prefix):
            continue
        finance = ((item or {}).get("payload") or {}).get("finance") or {}
        latest = finance.get("latest") or {}
        adv = latest.get("advertised")
        paid = latest.get("paid")
        if adv:
            n_advertised += 1
            ts = _parse_ts(adv.get("recorded_at"))
            if ts:
                adv_times.append(ts)
        if paid:
            n_paid += 1
            ts = _parse_ts(paid.get("recorded_at"))
            if ts:
                paid_times.append(ts)

    ttfp_days: float | None = None
    if adv_times and paid_times:
        ttfp_days = round((min(paid_times) - min(adv_times)).total_seconds() / 86400.0, 2)

    return {
        "platform": platform,
        "advertised_items": n_advertised,
        "paid_items": n_paid,
        "reward_realization_rate": round(n_paid / n_advertised, 4) if n_advertised else None,
        "time_to_first_payout_days": ttfp_days,
        "data_status": "ok" if n_paid else "no_payouts_yet",
    }


def score_opportunity(
    opp: LiveOpportunity,
    eligibility: dict[str, Any] | None = None,
    estimate: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Revenue-first viability score (0-100) with confidence.

    Rewards advertised value, Argentina/payment compatibility, low
    barriers and reward-per-hour — never raw bounty size alone.
    ``confidence`` is the fraction of evaluated dimensions that are
    definitive (yes/no); ``unknown`` lowers confidence, not the score.
    """
    eligibility = eligibility if eligibility is not None else evaluate_eligibility(opp)
    estimate = estimate if estimate is not None else estimate_task(opp)

    from cores.opportunity.task_classifier import classify

    reward_classification = classify(opp)
    reward_basis = reward_classification.get("reward_basis", "unknown")
    advertised_currency = str(opp.currency or "USD").strip().upper()
    advertised_reward_amount = _positive_finite_amount(estimate.get("effective_reward_amount"))
    if advertised_reward_amount is None:
        # Backward-compatible custom estimates may expose only the USD field.
        # It is accepted only when the canonical opportunity currency is USD.
        legacy_estimate_amount = (
            estimate.get("effective_reward_usd")
            if advertised_currency == "USD"
            else opp.reward
        )
        advertised_reward_amount = _positive_finite_amount(legacy_estimate_amount)
    if advertised_reward_amount is None:
        advertised_reward_amount = _positive_finite_amount(opp.reward)

    advertised_reward_usd = _usd_native_amount(advertised_reward_amount, advertised_currency)
    if reward_basis == "fixed_reward_schedule":
        reward_usd = float(reward_classification["typical_reward_usd"])
    elif reward_basis == "task_amount":
        reward_usd = advertised_reward_usd or 0.0
    else:
        reward_usd = 0.0
    unconverted_task_amount = (
        reward_basis == "task_amount"
        and advertised_reward_amount is not None
        and advertised_reward_usd is None
    )
    reward_value_status = (
        "VERIFIED_FIXED_SCHEDULE_USD" if reward_basis == "fixed_reward_schedule"
        else "USD_NATIVE" if advertised_reward_usd is not None
        else "UNCONVERTED_CURRENCY" if unconverted_task_amount
        else "USD_TASK_REWARD_UNAVAILABLE"
    )
    effort = estimate.get("estimated_effort_hours") or opp.effort_hours or 4.0

    # Reward value: capped log-ish tiers — a $500 unknown-requirement task
    # must not outrank an accessible $40 one (§3).
    if reward_usd >= 200:
        reward_score = 25.0
    elif reward_usd >= 50:
        reward_score = 20.0
    elif reward_usd >= 20:
        reward_score = 15.0
    elif reward_usd > 0:
        reward_score = 10.0
    else:
        reward_score = 5.0

    ar = eligibility.get("argentina_compatible", "unknown")
    ar_score = {"yes": 20.0, "unknown": 8.0, "no": 0.0}[ar]

    pm = eligibility.get("payment_method", "unknown")
    pm_score = {
        "platform_supported": 15.0,
        "fallback_available": 12.0,
        "unknown": 6.0,
    }.get(pm, 0.0)

    barrier_score = 25.0
    for dim, penalty in _BARRIER_PENALTIES.items():
        state = eligibility.get(dim, "unknown")
        if state == "yes":
            barrier_score -= penalty
        elif state == "unknown":
            barrier_score -= 1.0
    barrier_score = max(0.0, barrier_score)

    # Competition saturation: winner-take-all pools with thousands of
    # entries have lower expected value than the advertised pot suggests.
    # Applies to competitions only; bounty/task platforms unaffected.
    saturation_factor = 1.0
    subs = opp.raw.get("submission_count")
    if isinstance(subs, (int, float)) and subs > 0:
        if subs >= 10000:
            saturation_factor = 0.5
        elif subs >= 2000:
            saturation_factor = 0.75
        elif subs >= 500:
            saturation_factor = 0.9
        reward_score = round(reward_score * saturation_factor, 1)

    # Freshness/competition: public bounty issues accumulate agent claims
    # over time (observed: /try spam, multiple PRs within days). Older
    # issues have lower win probability regardless of advertised reward.
    freshness_factor = 1.0
    age_days: float | None = None
    created_raw = estimate.get("created_at") if isinstance(estimate, dict) else None
    created_ts = _parse_ts(created_raw)
    if created_ts is not None:
        age_days = (datetime.now(UTC) - created_ts).total_seconds() / 86400.0
        if age_days <= 3:
            freshness_factor = 1.0
        elif age_days <= 14:
            freshness_factor = 0.9
        elif age_days <= 30:
            freshness_factor = 0.8
        elif age_days <= 90:
            freshness_factor = 0.65
        else:
            freshness_factor = 0.5
        reward_score = round(reward_score * freshness_factor, 1)

    # Do not manufacture a negative USD PnL for an amount whose currency
    # has not been converted. Keep USD cost visible, but leave USD net/hour
    # unknown until a supported conversion source exists.
    ai_cost_usd = round(effort * _AI_COST_PER_HOUR_USD, 2)
    if unconverted_task_amount:
        rph = None
        net_reward_usd = None
        rph_net = None
        effort_score = 3.0  # conservative ranking while reward value is incomparable
    else:
        rph = reward_usd / max(effort, 0.5)
        net_reward_usd = round(reward_usd - ai_cost_usd, 2)
        rph_net = net_reward_usd / max(effort, 0.5)
        if rph_net >= 50:
            effort_score = 15.0
        elif rph_net >= 20:
            effort_score = 12.0
        elif rph_net >= 10:
            effort_score = 9.0
        elif net_reward_usd > 0:
            effort_score = 6.0
        else:
            effort_score = 3.0

    # Confidence: eligibility report dimensions + payment + AR.
    barrier_states = [eligibility.get(d) for d in _BARRIER_PENALTIES]
    definitive = sum(1 for s in barrier_states if s in ("yes", "no"))
    definitive += int(eligibility.get("argentina_compatible") in ("yes", "no"))
    definitive += int(eligibility.get("payment_method") != "unknown")
    total_dims = len(_BARRIER_PENALTIES) + 2
    confidence = round(definitive / total_dims, 2)

    # Platform track record: measured REWARD_REALIZATION_RATE and
    # TIME_TO_FIRST_PAYOUT from the Revenue Ledger (EV model inputs).
    # Bounded ±4 adjustment; with no payout history anywhere the rate is
    # a measured 0 for every platform equally, so ranking is unchanged.
    tr = platform_track_record(opp.platform)
    history_adj = 0.0
    rate = tr.get("reward_realization_rate")
    if isinstance(rate, (int, float)):
        history_adj += (rate - 0.5) * 4.0  # rate 1.0 → +2, rate 0.0 → -2
    ttfp = tr.get("time_to_first_payout_days")
    if isinstance(ttfp, (int, float)):
        # Faster first payout → bonus; slower → penalty, capped ±2.
        history_adj += max(-2.0, min(2.0, (30.0 - ttfp) / 15.0))
    history_adj = round(max(-4.0, min(4.0, history_adj)), 2)

    total = round(
        min(100.0, max(0.0, reward_score + ar_score + pm_score + barrier_score + effort_score + history_adj)),
        1,
    )
    return {
        "opportunity_id": opp.dedup_key(),
        "platform": opp.platform,
        "status": opp.status,
        "score": total,
        "breakdown": {
            "reward": reward_score,
            "argentina_compatibility": ar_score,
            "payment_method": pm_score,
            "low_barriers": round(barrier_score, 1),
            "reward_per_hour_fit": effort_score,
            "competition_saturation": saturation_factor,
            "issue_freshness": freshness_factor,
            "issue_age_days": round(age_days, 1) if age_days is not None else None,
            "platform_history": history_adj,
        },
        "track_record": tr,
        "funding": assess_funding_state(opp),
        "reward_basis": reward_basis,
        "reward_basis_evidence_url": reward_classification.get("reward_terms_evidence_url"),
        "advertised_reward_amount": round(float(advertised_reward_amount), 2) if advertised_reward_amount is not None else None,
        "advertised_reward_currency": advertised_currency,
        "advertised_reward_usd": round(advertised_reward_usd, 2) if advertised_reward_usd is not None else None,
        "reward_value_status": reward_value_status,
        "estimated_reward_usd": round(float(reward_usd), 2),
        "estimated_effort_hours": effort,
        "estimated_ai_cost_usd": ai_cost_usd,
        "ai_budget_usd": _MAX_AI_COST_PER_PROJECT_USD,
        "within_ai_budget": None if unconverted_task_amount else ai_cost_usd <= _MAX_AI_COST_PER_PROJECT_USD and net_reward_usd > 0,
        "estimated_net_reward_usd": net_reward_usd,
        "estimated_net_per_hour_usd": round(rph_net, 2) if rph_net is not None else None,
        "estimated_gross_per_hour_usd": round(rph, 2) if rph is not None else None,
        "confidence": confidence,
        "blockers": list(eligibility.get("blockers") or []),
        "note": "score is a heuristic ranking aid — advertised reward is not confirmed income",
    }


def rank_opportunities(
    store: LiveStore | None = None,
    limit: int = 50,
    min_score: float = 0.0,
) -> dict[str, Any]:
    """Rank live opportunities by revenue-first viability.

    Terminal states (expired/rejected/paid/withdrawn) are excluded.
    Results are sorted by score desc; ties broken by confidence then
    advertised reward. ``min_score`` filters low-viability items.
    """
    store = store or LiveStore()
    ranked = []
    for opp in store._items.values():
        if opp.status in _TERMINAL_STATUSES:
            continue
        s = score_opportunity(opp)
        if s["score"] >= min_score:
            ranked.append(s)
    ranked.sort(
        key=lambda s: (s["score"], s["confidence"], s["estimated_reward_usd"]),
        reverse=True,
    )
    return {
        "ranked": ranked[:limit],
        "total_evaluated": len(ranked),
        "note": "heuristic ranking — verify eligibility and payment terms before executing",
    }
