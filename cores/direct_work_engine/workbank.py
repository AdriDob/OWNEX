"""Work Bank — autonomous production of zero-barrier jobs ready to deliver.

OWNEX works like a fleet of companies at once: it discovers public paid tasks,
prepares each one until it is 100% delivery-ready, and stores them so the user
accumulates many deliverable jobs per day and the best ones per month. It only
waits for the user on critical actions (actual submission); preparation and
storage are autonomous. Access is always honest: a platform that needs an API
key or a manual step is flagged with the exact requirement, never silently
skipped.
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from cores.agents.bus import get_agent_bus
from cores.agents.types import AgentEvent, EventType
from cores.direct_work_engine.filters import StrictFilter
from cores.direct_work_engine.models import (
    EmploymentType,
    ExperienceLevel,
    Opportunity,
    OpportunityCategory,
    OpportunityKind,
    UserProfile,
)
from cores.direct_work_engine.recommendation import (
    MAX_SUCCESS_RECOMMENDER_CONFIG,
    IntelligentRecommender,
)
from cores.direct_work_engine.scoring import ZeroBarrierScorer

logger = logging.getLogger("ownex.direct_work_engine.workbank")


def _build_learned_profile(profile: UserProfile) -> UserProfile:
    """Augment the base profile with verified outcomes from RevenueTracker.

    Only folds terminal outcomes (accepted/paid or failed/cancelled);
    pending/reviewing records are never counted. If the tracker is not
    available or has no history, the profile is returned unchanged so the
    engine never invents acceptance rates.
    """
    try:
        from cores.revenue_tracker.revenue_tracker import get_revenue_tracker

        tracker = get_revenue_tracker()
        if tracker is None:
            return profile
        # Build learning records only from verified outcomes (non-pending)
        from cores.direct_work_engine.feedback import apply_learning, build_history_from_revenue_tracker

        records = build_history_from_revenue_tracker(tracker)
        if records:
            profile = apply_learning(profile, records)
            logger.info("Learned from %d verified outcomes", len(records))
    except Exception as exc:  # pragma: no cover
        logger.warning("Could not build learned profile from RevenueTracker: %s", exc)
    return profile


# Minimum Zero Barrier score to enter the bank (zero/low barrier only).
_MIN_BARRIER_SCORE: float = 60.0

# How each known platform can be accessed today.
# public             → autonomous delivery possible via public API
# needs_api_key      → delivery requires a key the user must configure
# needs_manual_setup → delivery requires a manual profile/submission step
PLATFORM_ACCESS: dict[str, tuple[str, str]] = {
    "opire": ("public", ""),
    "issuehunt": ("public", ""),
    "algora": ("public", ""),
    "hackerone": ("needs_api_key", "Configurar HACKERONE_API_KEY en opportunity.env para envío y sync de earnings."),
    "bugcrowd": ("needs_api_key", "Configurar BUGGROWD_API_KEY en opportunity.env para envío y sync de earnings."),
    "intigriti": ("needs_api_key", "Configurar INTIGRITI_API_KEY en opportunity.env para envío y sync de earnings."),
    "yeswehack": ("needs_api_key", "Configurar YESWEHACK_API_KEY en opportunity.env para envío y sync de earnings."),
    "imunefi": ("needs_api_key", "Configurar IMMUNEFI_API_KEY en opportunity.env para envío y sync de earnings."),
    "opencollective": ("needs_manual_setup", "Presentar una propuesta de financiamiento en cada colectivo."),
    "freelancer": ("needs_manual_setup", "Completar el perfil y verificar el método de pago en Freelancer."),
    "outlier": ("needs_manual_setup", "Crear cuenta y completar la prueba inicial en Outlier."),
    "mindrift": ("needs_manual_setup", "Crear cuenta y completar el onboarding de Mindrift."),
    "upwork": ("needs_manual_setup", "Crear perfil y conectar método de pago en Upwork."),
}

# Bug bounty platforms require only free registration (open programs). The
# platform handles program discovery and submission publicly. These are
# considered "public" access in the work bank.
# (overrides for platforms whose access_status differs from PLATFORM_ACCESS above)
_BUG_BOUNTY_PLATFORMS = {"hackerone", "bugcrowd", "intigriti", "yeswehack"}
_PLATFORM_ACCESS_OVERRIDE: dict[str, tuple[str, str]] = {p: ("public", "") for p in _BUG_BOUNTY_PLATFORMS}

# Single source of truth for discovery tiering: how autonomous a source is.
# tier 1 = public, fully autonomous   → scan several times a day
# tier 2 = needs an API key configured → scan daily
# tier 3 = manual setup / long-cycle   → scan rarely, alert the user instead
PLATFORM_TIER: dict[str, int] = {
    "public": 1,
    "needs_api_key": 2,
    "needs_manual_setup": 3,
}

TIER_CADENCE_HOURS: dict[int, int] = {1: 6, 2: 24, 3: 72}


def platform_tier(access_status: str) -> int:
    """Map a PLATFORM_ACCESS status to its discovery tier."""
    return PLATFORM_TIER.get(access_status, 3)


def tier_cadence_hours(tier: int) -> int:
    """How often OWNEX should re-analyze a source of a given tier."""
    return TIER_CADENCE_HOURS.get(tier, 24)


# Production targets: how many delivery-ready jobs to accumulate.
# These are floors, not caps — the bank keeps as many as it can produce.
TARGETS: dict[str, int] = {"daily": 10, "weekly": 100, "monthly": 1000}


@dataclass(slots=True)
class WorkItem:
    """One zero-barrier job prepared until delivery-ready."""

    id: str
    title: str
    platform: str
    category: str
    reward: float
    barrier_score: float
    employment_type: str
    kind: str = "other"  # job | task | bounty | competition | other (canonical)
    # Compensation & eligibility semantics preserved from Opportunity so a
    # persisted job keeps its salary range and evidence state (not just reward).
    compensation_type: str = "UNKNOWN"
    eligibility_status: str = "UNKNOWN"
    salary_min: float | None = None
    salary_max: float | None = None
    currency: str = "USD"
    source: str = ""
    # Geography & provenance tri-state — None = la fuente no informó.
    # Nunca inferir: un país/remote/origen desconocido queda desconocido.
    country: str | None = None
    remote: bool | None = None
    source_ref: str | None = None
    status: str = "preparing"  # preparing | ready_to_apply | ready_to_deliver | needs_access | research_required | delivered
    access_status: str = "public"
    access_requirement: str = ""
    deliverables: list[str] = field(default_factory=list)
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    ready_to_deliver: bool = False
    description: str = ""
    url: str = ""
    payout_method: str = ""
    payout_method_rationale: str = ""
    # Evidence and classifier output used by the first-payout selector.
    # Advertised program ceilings and shared contest pools are never treated
    # as per-task rewards.
    reward_basis: str = "unknown"  # task_amount | program_max_payout | contest_prize_pool | not_task_reward | unknown
    reward_class: str = "UNKNOWN"
    autonomy_score: float | None = None
    autonomy_blockers: list[str] = field(default_factory=list)
    queue_category: str = "UNKNOWN"
    eligibility_reasons: list[str] = field(default_factory=list)
    estimated_time_hours: float | None = None
    payment_proven: bool = False

    def to_dict(self) -> dict:
        data = asdict(self)
        basis = _work_item_reward_basis(self)
        data["reward_basis"] = basis
        personal_assistance = _is_personal_assistance_item(self)
        selectable = (
            basis == "task_amount"
            and self.status == "ready_to_deliver"
            and self.ready_to_deliver
            and self.eligibility_status == "FULLY_ELIGIBLE"
            and not personal_assistance
        )
        data["selectable_for_delivery"] = selectable
        data["selection_status"] = self.status
        data["ownex_income_eligible"] = not personal_assistance
        data["income_lane"] = "personal_assistance" if personal_assistance else "ownex_revenue"
        data["personal_task_reward"] = self.reward if personal_assistance else None
        if personal_assistance and self.status not in {"delivered", "expired", "blocked"}:
            data["status"] = "personal_assistance"
            data["selection_status"] = "personal_assistance"
            data["ready_to_deliver"] = False
        if basis in {"program_max_payout", "contest_prize_pool"} and self.status not in {"delivered", "expired", "blocked"}:
            data["status"] = "research_required"
            data["selection_status"] = "research_required"
            data["ready_to_deliver"] = False
        elif basis == "task_amount" and self.eligibility_status == "INELIGIBLE" and self.status not in {"delivered", "expired", "blocked"}:
            data["status"] = "blocked"
            data["selection_status"] = "blocked"
            data["ready_to_deliver"] = False
        elif basis == "task_amount" and self.eligibility_status != "FULLY_ELIGIBLE" and self.status == "ready_to_deliver":
            data["status"] = "needs_access"
            data["selection_status"] = "needs_access"
            data["ready_to_deliver"] = False
        return data



_SECURITY_PROGRAM_PLATFORMS = frozenset({
    "hackerone", "bugcrowd", "intigriti", "yeswehack", "synack",
    "immunefi", "hackenproof",
})
_SECURITY_PROGRAM_CATEGORIES = frozenset({"bug_bounty", "security_research"})
_CONTEST_PLATFORMS = frozenset({"cantina", "sherlock", "code4rena", "codehawks"})
_CONTEST_CATEGORIES = frozenset({"competitions", "challenge"})


def _infer_reward_basis(
    *,
    platform: str,
    category: str,
    kind: str,
    compensation_type: str,
    explicit: str | None = None,
) -> str:
    """Conservative reward shape inference for legacy WorkBank records."""
    allowed = {"task_amount", "program_max_payout", "contest_prize_pool", "not_task_reward", "unknown"}
    if explicit in allowed and explicit != "unknown":
        return explicit
    platform_key = str(platform or "").lower()
    category_key = str(category or "").lower()
    kind_key = str(kind or "").lower()
    comp_key = str(compensation_type or "UNKNOWN").upper()
    # Contest semantics win over a generic bug_bounty category on contest platforms.
    if platform_key in _CONTEST_PLATFORMS or category_key in _CONTEST_CATEGORIES or kind_key == "competition":
        return "contest_prize_pool"
    if platform_key in _SECURITY_PROGRAM_PLATFORMS or category_key in _SECURITY_PROGRAM_CATEGORIES:
        return "program_max_payout"
    if kind_key in {"bounty", "task"} and comp_key in {"BOUNTY_REWARD", "TASK_REWARD"}:
        return "task_amount"
    # Older WorkBank items may have an explicit bounty kind but UNKNOWN
    # compensation. Preserve task semantics only outside program/contest lanes.
    if kind_key in {"bounty", "task"}:
        return "task_amount"
    return "unknown"


def _work_item_reward_basis(item: WorkItem) -> str:
    return _infer_reward_basis(
        platform=item.platform,
        category=item.category,
        kind=item.kind,
        compensation_type=item.compensation_type,
        explicit=item.reward_basis,
    )


_PERSONAL_ASSISTANCE_PLATFORMS = frozenset({"mindrift", "outlier", "alignerr", "remotasks"})


def _is_personal_assistance_item(item) -> bool:
    category = getattr(item, "category", "")
    category = getattr(category, "value", category)
    platform = getattr(item, "platform", "")
    platform = getattr(platform, "value", platform)
    return (
        str(category or "").strip().lower() == "ai_evaluation"
        or str(platform or "").strip().lower() in _PERSONAL_ASSISTANCE_PLATFORMS
    )


def _opportunity_selection_key(opp: Opportunity) -> tuple:
    """Sort candidates by a concrete, reachable task reward before headline maxima."""
    metadata = getattr(opp, "metadata", None) or {}
    task_meta = metadata.get("task_classification", {}) if isinstance(metadata, dict) else {}
    task_meta = task_meta if isinstance(task_meta, dict) else {}
    platform = str(getattr(getattr(opp, "platform", ""), "value", getattr(opp, "platform", "")))
    category = str(getattr(getattr(opp, "category", ""), "value", getattr(opp, "category", "")))
    kind = str(getattr(getattr(opp, "kind", ""), "value", getattr(opp, "kind", "")))
    compensation = str(getattr(getattr(opp, "compensation_type", ""), "value", getattr(opp, "compensation_type", "UNKNOWN")))
    basis = _infer_reward_basis(
        platform=platform,
        category=category,
        kind=kind,
        compensation_type=compensation,
        explicit=task_meta.get("reward_basis"),
    )
    basis_priority = {
        "task_amount": 0,
        "unknown": 1,
        "program_max_payout": 2,
        "contest_prize_pool": 3,
        "not_task_reward": 4,
    }.get(basis, 1)
    effort = float(getattr(opp, "estimated_time_hours", 0) or 0)
    payment = float(getattr(opp, "payment", 0) or 0)
    reward_per_hour = payment / effort if effort > 0 and basis == "task_amount" else -1.0
    eligibility = str(getattr(getattr(opp, "eligibility_status", ""), "value", getattr(opp, "eligibility_status", "")))
    eligibility_priority = {
        "FULLY_ELIGIBLE": 0,
        "CONDITIONAL": 1,
        "UNKNOWN": 2,
        "INELIGIBLE": 3,
    }.get(eligibility, 2)
    proven = bool(getattr(opp, "payment_proven", False))
    has_direct_source = bool(getattr(opp, "url", "") and getattr(opp, "source_ref", ""))
    return (basis_priority, eligibility_priority, not proven, not has_direct_source, -reward_per_hour, -payment)


def _selection_sort_key(item: WorkItem) -> tuple:
    """Factual tie-breaks for task-level items; never rank a program ceiling."""
    effort = item.estimated_time_hours if item.estimated_time_hours and item.estimated_time_hours > 0 else None
    reward_per_hour = (item.reward / effort) if effort else -1.0
    has_source = bool(item.url and item.source_ref)
    return (
        bool(item.ready_to_deliver),
        item.eligibility_status == "FULLY_ELIGIBLE",
        bool(item.payment_proven),
        has_source,
        bool(item.payout_method),
        item.barrier_score,
        reward_per_hour,
        item.reward,
    )


def _overview_sort_key(item: WorkItem) -> tuple:
    """Safe all-items overview: task-level work first, not advertised ceilings."""
    basis_order = {
        "task_amount": 0,
        "unknown": 1,
        "program_max_payout": 2,
        "contest_prize_pool": 3,
        "not_task_reward": 4,
        "personal_assistance": 5,
    }
    status_order = {
        "ready_to_deliver": 0,
        "needs_access": 1,
        "research_required": 2,
        "ready_to_apply": 3,
    }
    return (
        basis_order.get(
            "personal_assistance" if _is_personal_assistance_item(item) else _work_item_reward_basis(item),
            1,
        ),
        status_order.get(item.status, 4),
        not item.payment_proven,
        -item.barrier_score,
        -item.reward,
    )


def _selection_entry(item: WorkItem) -> dict:
    basis = _work_item_reward_basis(item)
    is_task_amount = basis == "task_amount"
    personal_assistance = _is_personal_assistance_item(item)
    verified_marker = item.payment_proven or any(
        entry.startswith("reward_verified:") for entry in item.deliverables
    )
    reasons: list[str] = []
    if personal_assistance:
        reasons.append("Personal AI-evaluation task: OWNEX may assist the user, but this is not OWNEX revenue work")
    elif item.ready_to_deliver and item.status == "ready_to_deliver" and is_task_amount and item.eligibility_status == "FULLY_ELIGIBLE":
        reasons.append("WorkBank status is ready_to_deliver and Argentina eligibility/payout evidence is resolved")
    elif is_task_amount and item.eligibility_status != "FULLY_ELIGIBLE":
        reasons.append(item.access_requirement or "Argentina eligibility and payout route need human verification")
    elif item.status == "needs_access" and is_task_amount:
        reasons.append(item.access_requirement or "platform access needs a human step")
    if is_task_amount and not personal_assistance:
        reasons.append("reward is classified as a per-task amount, not a program ceiling")
    elif personal_assistance:
        pass
    elif basis == "program_max_payout":
        reasons.append("published amount is a program maximum; it is not an individual task reward")
    elif basis == "contest_prize_pool":
        reasons.append("published amount is a shared contest prize pool; individual payout is unknown")
    else:
        reasons.append("reward basis is unknown and needs manual verification")
    if verified_marker:
        reasons.append("reward amount is source-verified; this is not evidence of funds received")
    elif item.reward > 0 and is_task_amount and not personal_assistance:
        reasons.append("advertised task reward is not a collected payment")
    if item.eligibility_status != "FULLY_ELIGIBLE":
        reasons.append("Argentina eligibility and the payout route still require confirmation")
    if not item.estimated_time_hours:
        reasons.append("effort estimate is missing")
    return {
        **item.to_dict(),
        "reward_basis": basis,
        "individual_task_reward": item.reward if is_task_amount and not personal_assistance else None,
        "personal_task_reward": item.reward if personal_assistance and is_task_amount else None,
        "ownex_income_eligible": not personal_assistance,
        "income_lane": "personal_assistance" if personal_assistance else "ownex_revenue",
        "reward_terms_status": "source_verified" if verified_marker else ("advertised" if item.reward > 0 else "unknown"),
        "reward_per_hour": round(item.reward / item.estimated_time_hours, 2)
        if is_task_amount and not personal_assistance and item.estimated_time_hours and item.estimated_time_hours > 0
        else None,
        "selection_reasons": reasons,
    }


def _default_store_path() -> Path:
    """Data-dir aware default: frozen bundles get OWNEX_DATA_DIR
    from start_backend.py (%LOCALAPPDATA%/OWNEX); dev keeps repo ./data."""
    base = os.environ.get("OWNEX_DATA_DIR")
    root = Path(base) if base else Path(__file__).resolve().parents[3] / "data"
    return root / "workbank.json"


class WorkBank:
    """Persistent accumulator of prepared, delivery-ready jobs."""

    def __init__(self, store_path: str | Path | None = None) -> None:
        self._store_path = Path(store_path) if store_path else _default_store_path()
        self._items: dict[str, WorkItem] = {}
        self._published_pipeline_ids: set[str] = set()
        self.last_error: str | None = None
        self._load()

    # ── Cycle: discover → filter zero-barrier → prepare → store ──
    def daily_cycle(
        self,
        opportunities: list[Opportunity],
        target: int | None = None,
        profile: UserProfile | None = None,
        success_floor: float = 0.4,
    ) -> dict:
        """Prepare up to ``target`` zero-barrier jobs (default: the daily goal, 10).

        Strict filter runs first: opportunities with red flags (unclear payment,
        non-remote, gift-card-only payout, hiring funnel) are hard-rejected and
        reported — never prepared. When a ``profile`` is provided, the same
        preference filters as the recommender apply (excluded categories, work
        kinds/employment types and the minimum reward floor). Explicit BOUNTY,
        TASK and COMPETITION kinds take precedence over stale legacy employment
        labels. Quality over quantity.

        ``success_floor`` (Success Maximizer): when a profile is provided, jobs
        whose real acceptance probability (derived from the profile's outcome
        history, never invented) falls below the floor are rejected and reported
        as ``success_floor_rejected`` — OWNEX only accumulates work it is likely
        to win. Without a profile the floor is a no-op.
        """
        scorer = ZeroBarrierScorer()
        strict_filter = StrictFilter()
        if target is None:
            target = TARGETS["daily"]

        excluded_categories = (
            {
                c.value if hasattr(c, "value") else str(c)
                for c in profile.excluded_categories
            }
            if profile is not None
            else set()
        )
        excluded_employment_types = (
            {
                item.value if hasattr(item, "value") else str(item)
                for item in profile.excluded_employment_types
            }
            if profile is not None
            else set()
        )
        excluded_kinds = (
            {
                item.value if hasattr(item, "value") else str(item)
                for item in profile.excluded_kinds
            }
            if profile is not None
            else set()
        )

        eligible: list[tuple[Opportunity, float]] = []
        rejected: dict[str, list[str]] = {}
        floor_rejected: dict[str, list[str]] = {}
        scanned_total = len(opportunities)
        if profile is not None and success_floor > 0.0:
            success_filter = IntelligentRecommender(config=MAX_SUCCESS_RECOMMENDER_CONFIG)
            kept = success_filter.filter_by_success_floor(opportunities, profile)
            passed_ids = {o.id for o in kept}
            floor_rejected = {opp.id: [f"below_success_floor_{int(success_floor * 100)}%"] for opp in opportunities if opp.id not in passed_ids}
            opportunities = kept
        for opp in opportunities:
            eligibility_status = str(
                getattr(getattr(opp, "eligibility_status", ""), "value", getattr(opp, "eligibility_status", ""))
                or "UNKNOWN"
            )
            if eligibility_status == "INELIGIBLE":
                rejected[opp.id] = ["ineligible_for_argentina_or_payout"]
                continue
            # El modelo tolera category como string (router serializa enums);
            # normalizar antes de comparar (fix contrato roto, E2E 2026-08-25).
            opp_category = getattr(opp.category, "value", opp.category)
            employment_type = getattr(opp.employment_type, "value", opp.employment_type)
            derived_kind = opp.derive_kind() if hasattr(opp, "derive_kind") else OpportunityKind.OTHER
            kind_value = getattr(derived_kind, "value", derived_kind)
            metadata = getattr(opp, "metadata", None) or {}
            task_meta = metadata.get("task_classification", {}) if isinstance(metadata, dict) else {}
            task_meta = task_meta if isinstance(task_meta, dict) else {}
            if task_meta.get("kind") == "out_of_scope" or task_meta.get("reward_basis") == "not_task_reward" or task_meta.get("queue_category") == "INELIGIBLE":
                rejected[opp.id] = ["out_of_scope_reward_shape"]
                continue
            if str(opp_category) in excluded_categories:
                rejected[opp.id] = ["excluded_category"]
                continue
            if str(kind_value) in excluded_kinds:
                rejected[opp.id] = ["excluded_kind"]
                continue
            # Explicit outcome-based tasks remain eligible even when a legacy
            # adapter leaves a contract/freelance employment label on the item.
            is_outcome_based = str(kind_value) in {"bounty", "task", "competition"}
            if str(employment_type) in excluded_employment_types and not is_outcome_based:
                rejected[opp.id] = ["excluded_employment_type"]
                continue
            if profile is not None and profile.min_payment > 0.0 and opp.payment < profile.min_payment and opp.category != OpportunityCategory.BUG_BOUNTY:
                # Bug bounty programs with *unknown* payout (payment == 0) are still
                # real, open, public programs. Keep them if the zero-barrier score is
                # high enough — the payout is "to be determined" by the discovery,
                # not zero.
                rejected[opp.id] = ["below_min_payment"]
                continue
            reasons = strict_filter.reject(opp)
            if reasons:
                rejected[opp.id] = reasons
                continue
            score = scorer.score(opp)
            if score.total >= _MIN_BARRIER_SCORE:
                eligible.append((opp, score.total))

        # Choose concrete per-task rewards before program ceilings and shared
        # contest pools. The latter stay in the bank as research leads but must
        # never consume the first-payout delivery slots by headline amount.
        eligible.sort(key=lambda pair: _opportunity_selection_key(pair[0]))
        selected = eligible[:target]

        new_count = 0
        for opp, barrier in selected:
            platform_key = opp.platform.value if hasattr(opp.platform, "value") else str(opp.platform)
            access_status, requirement = _PLATFORM_ACCESS_OVERRIDE.get(
                platform_key,
                PLATFORM_ACCESS.get(platform_key, ("needs_manual_setup", "Configurar el acceso a la plataforma.")),
            )

            # Recommend payout method for this platform
            payout_method = ""
            payout_method_rationale = ""
            try:
                from core.payout_net import get_payout_net

                payout_net = get_payout_net()
                rec = payout_net.recommend_for(platform_key)
                if rec.get("success") and rec.get("recommended"):
                    top_method = rec["recommended"][0]
                    payout_method = top_method.get("name", "")
                    payout_method_rationale = f"Método óptimo para {platform_key}: {top_method.get('costo', '')} costo, {top_method.get('dias', '')} días"
            except Exception as exc:
                logger.debug("Could not recommend payout method for %s: %s", platform_key, exc)

            # Canonical kind: jobs route to READY_TO_APPLY, never to bounty
            # delivery flows. derive_kind() keeps OTHER when unclassified.
            kind = "other"
            if hasattr(opp, "derive_kind"):
                derived = opp.derive_kind()
                kind = derived.value if hasattr(derived, "value") else str(derived)

            # Preserve compensation/eligibility/provenance semantics through
            # persistence — a monthly salary must survive as salary, not reward.
            opp_meta = getattr(opp, "metadata", None) or {}
            comp_type = getattr(opp, "compensation_type", "UNKNOWN")
            elig = getattr(opp, "eligibility_status", "UNKNOWN")
            task_meta = opp_meta.get("task_classification") if isinstance(opp_meta, dict) else {}
            task_meta = task_meta if isinstance(task_meta, dict) else {}
            reward_basis = _infer_reward_basis(
                platform=platform_key,
                category=str(opp_category),
                kind=kind,
                compensation_type=str(getattr(comp_type, "value", comp_type)),
                explicit=task_meta.get("reward_basis"),
            )

            item = WorkItem(
                id=opp.id,
                title=opp.title,
                platform=platform_key,
                category=opp.category.value if hasattr(opp.category, "value") else str(opp.category),
                reward=opp.payment,
                barrier_score=round(barrier, 1),
                employment_type=opp.employment_type.value if hasattr(opp.employment_type, "value") else str(opp.employment_type),
                kind=kind,
                compensation_type=comp_type.value if hasattr(comp_type, "value") else str(comp_type),
                eligibility_status=elig.value if hasattr(elig, "value") else str(elig),
                salary_min=opp_meta.get("salary_min"),
                salary_max=opp_meta.get("salary_max"),
                currency=getattr(opp, "currency", "USD") or "USD",
                source=getattr(opp, "source", "") or "",
                country=getattr(opp, "country", None) or None,
                remote=getattr(opp, "remote", None),
                source_ref=getattr(opp, "source_ref", None) or None,
                access_status=access_status,
                access_requirement=requirement,
                deliverables=self._prepare_deliverables(opp),
                description=opp.description or "",
                url=opp.url or "",
                payout_method=payout_method,
                payout_method_rationale=payout_method_rationale,
                reward_basis=reward_basis,
                reward_class=str(task_meta.get("reward_class") or "UNKNOWN"),
                autonomy_score=(float(task_meta["autonomy_score"]) if task_meta.get("autonomy_score") is not None else None),
                autonomy_blockers=list(task_meta.get("autonomy_blockers") or []),
                queue_category=str(task_meta.get("queue_category") or "UNKNOWN"),
                eligibility_reasons=list(opp_meta.get("eligibility_reasons") or []),
                estimated_time_hours=(float(opp.estimated_time_hours) if getattr(opp, "estimated_time_hours", 0) > 0 else None),
                payment_proven=bool(getattr(opp, "payment_proven", False)),
            )

            if kind == "job":
                # Employment: application flow, NOT deliverable submission.
                # ready_to_deliver stays False — jobs never enter bounty delivery.
                item.status = "ready_to_apply"
            elif item.reward_basis in {"program_max_payout", "contest_prize_pool"}:
                # A program ceiling or shared contest pool is a research lead,
                # not an individual paid task. Never expose it as deliverable.
                item.status = "research_required"
                item.ready_to_deliver = False
                item.access_requirement = (
                    "El monto es el máximo publicado del programa; identificar un target in-scope y validar una vulnerabilidad concreta antes de preparar una entrega."
                    if item.reward_basis == "program_max_payout"
                    else "El monto es un pool compartido; validar reglas, elegibilidad y premio individual antes de dedicar esfuerzo."
                )
            elif item.reward_basis == "task_amount" and item.eligibility_status != "FULLY_ELIGIBLE":
                item.status = "needs_access"
                item.ready_to_deliver = False
                item.access_requirement = (
                    "Verificar elegibilidad para Argentina y una vía de payout compatible con evidencia de la plataforma antes de preparar una entrega. "
                    + ("; ".join(item.eligibility_reasons) if item.eligibility_reasons else "La fuente no confirmó elegibilidad y payout.")
                )
            elif access_status == "public" and item.deliverables and item.reward_basis == "task_amount":
                item.status = "ready_to_deliver"
                item.ready_to_deliver = True
            else:
                item.status = "needs_access"

            if item.id not in self._items:
                self._items[item.id] = item
                new_count += 1

        self._save()

        # Publish only canonical ready items; legacy flags are not evidence.
        bus = get_agent_bus()
        ready_items = self.best_ready(limit=len(self._items))
        for item in ready_items:
            if item.id not in self._published_pipeline_ids:
                self._published_pipeline_ids.add(item.id)
                event = AgentEvent(
                    event_type=EventType.PIPELINE_START,
                    correlation_id=f"wb-{item.id}",
                    source="workbank",
                    payload={
                        "target_name": item.title[:80],
                        "platform": str(item.platform),
                        "reward": item.reward,
                    },
                )
                bus.publish(event)

        # Espejo canónico al ExecutionQueue (Parte 2 FINAL RELEASE): ítems
        # ready_to_deliver nacen QUALIFIED→READY en la cola única. Best-effort:
        # un fallo del espejo jamás rompe el banco. (Re-aplicado tras fb30df08)
        try:
            from core.execution_queue.mirror import mirror_workbank_prepared

            for item in ready_items:
                mirror_workbank_prepared(
                    item.id,
                    {
                        "source": "workbank",
                        "platform": str(item.platform),
                        "reward": item.reward,
                        "title": item.title,
                    },
                )
        except Exception:  # pragma: no cover — espejo defensivo
            pass

        # Paquetes de ejecución (V6.1): solo los ítems de best_ready() obtienen
        # un ExecutionPackage persistido e idempotente. Best-effort: un fallo
        # del empaquetado jamás rompe el ciclo del banco.
        packages_summary: dict = {}
        try:
            from cores.direct_work_engine.execution_package import build_all_ready

            packages_summary = build_all_ready(bank=self)
        except Exception as exc:  # pragma: no cover
            logger.warning("daily_cycle: execution packages fallaron: %s", exc)
            packages_summary = {"error": str(exc)}

        summary = self._summary(
            new_items=new_count,
            scanned=scanned_total,
            eligible=len(eligible),
            rejected=rejected,
            success_floor_rejected=floor_rejected,
        )
        summary["execution_packages"] = packages_summary
        return summary

    # ── Queries ──
    def best_ready(self, limit: int = 1000) -> list[WorkItem]:
        """Best per-task rewards genuinely ready for assisted delivery."""
        return self._rank_ready(limit)

    def selection_report(self, limit: int = 10) -> dict:
        """Group WorkBank items by the next economically honest action.

        Task-level rewards can enter delivery/unblock queues. Security-program
        maxima and shared contest pools are exposed as research leads only; their
        headline amounts are never represented as individual task compensation.
        """
        limit = max(1, min(int(limit), 100))
        ready: list[WorkItem] = []
        unblock: list[WorkItem] = []
        personal_assistance: list[WorkItem] = []
        programs: list[WorkItem] = []
        contests: list[WorkItem] = []
        review: list[WorkItem] = []
        for item in self._items.values():
            if (
                item.kind == "job"
                or item.status in {"expired", "blocked", "delivered"}
                or item.eligibility_status == "INELIGIBLE"
            ):
                continue
            if _is_personal_assistance_item(item):
                personal_assistance.append(item)
                continue
            basis = _work_item_reward_basis(item)
            if basis == "not_task_reward":
                continue
            if basis == "program_max_payout":
                programs.append(item)
            elif basis == "contest_prize_pool":
                contests.append(item)
            elif basis == "task_amount":
                if item.ready_to_deliver and item.status == "ready_to_deliver" and item.eligibility_status == "FULLY_ELIGIBLE":
                    ready.append(item)
                elif item.status == "needs_access" or (item.status == "ready_to_deliver" and item.eligibility_status != "FULLY_ELIGIBLE"):
                    unblock.append(item)
                elif item.status not in {"expired", "blocked", "delivered"}:
                    review.append(item)
            elif item.status not in {"expired", "blocked", "delivered"}:
                review.append(item)

        ready.sort(key=_selection_sort_key, reverse=True)
        unblock.sort(key=_selection_sort_key, reverse=True)
        personal_assistance.sort(key=_selection_sort_key, reverse=True)
        programs.sort(key=lambda item: (item.barrier_score, bool(item.url), bool(item.source)), reverse=True)
        contests.sort(key=lambda item: (item.barrier_score, bool(item.url), bool(item.source)), reverse=True)
        review.sort(key=lambda item: (item.barrier_score, bool(item.url), bool(item.source)), reverse=True)

        next_action = (
            {"type": "prepare_delivery", "item_id": ready[0].id, "title": ready[0].title}
            if ready
            else (
                {"type": "resolve_access", "item_id": unblock[0].id, "title": unblock[0].title}
                if unblock
                else (
                    {"type": "research_program_target", "item_id": programs[0].id, "title": programs[0].title}
                    if programs
                    else (
                        {"type": "review_contest_rules", "item_id": contests[0].id, "title": contests[0].title}
                        if contests
                        else {"type": "review_reward_basis"}
                    )
                )
            )
        )
        return {
            "generated_at": datetime.now(UTC).isoformat(),
            "counts": {
                "ready_for_delivery": len(ready),
                "needs_access_task_reward": len(unblock),
                "personal_assistance_tasks": len(personal_assistance),
                "security_program_leads": len(programs),
                "contest_prize_pools": len(contests),
                "reward_basis_review": len(review),
            },
            "next_action": next_action,
            "ready_for_delivery": [_selection_entry(item) for item in ready[:limit]],
            "needs_access_task_reward": [_selection_entry(item) for item in unblock[:limit]],
            "personal_assistance_tasks": [_selection_entry(item) for item in personal_assistance[:limit]],
            "security_program_leads": [_selection_entry(item) for item in programs[:limit]],
            "contest_prize_pools": [_selection_entry(item) for item in contests[:limit]],
            "reward_basis_review": [_selection_entry(item) for item in review[:limit]],
            "policy_note": (
                "Prioridad basada en estado, evidencia y bloqueo. Solo task_amount fuera del carril personal puede "
                "ser recompensa individual de OWNEX; Mindrift/Outlier son asistencia personal. "
                "program_max_payout y contest_prize_pool no son ingreso esperado ni pago confirmado."
            ),
        }

    def best_weekly(self, limit: int | None = None) -> list[WorkItem]:
        """Best 100 delivery-ready jobs for the weekly submission."""
        return self._rank_ready(limit or TARGETS["weekly"])

    def best_monthly(self, limit: int | None = None) -> list[WorkItem]:
        """Best 1000 delivery-ready jobs for the monthly submission."""
        return self._rank_ready(limit or TARGETS["monthly"])

    def progress(self) -> dict[str, dict]:
        """How much of each target is achieved right now (floors, not caps)."""
        ready = len(self.best_ready(TARGETS["monthly"]))
        return {
            horizon: {
                "target": target,
                "achieved": min(ready, target),
                "ready_total": ready,
                "pct": round(min(1.0, ready / target) * 100, 1) if target else 0.0,
            }
            for horizon, target in TARGETS.items()
        }

    def needs_access(self) -> list[WorkItem]:
        return [i for i in self._items.values() if i.status == "needs_access"]

    def ready_to_apply(self) -> list[WorkItem]:
        """Employment-kind items awaiting application — never delivery flow."""
        return [i for i in self._items.values() if i.status == "ready_to_apply"]

    def mark_delivered(self, item_id: str) -> bool:
        item = self._items.get(item_id)
        if not item or self.delivery_block_reason(item_id):
            return False
        item.status = "delivered"
        item.ready_to_deliver = False
        self._save()
        return True

    def get_item(self, item_id: str) -> WorkItem | None:
        return self._items.get(item_id)

    def delivery_block_reason(self, item_id: str) -> str | None:
        """Explain why an item cannot enter a delivery/submit flow."""
        item = self.get_item(item_id)
        if item is None:
            return "Work-bank item not found"
        if _is_personal_assistance_item(item):
            return "Esta tarea pertenece al carril de asistencia personal; no es un ingreso de OWNEX ni se prepara como bounty."
        basis = _work_item_reward_basis(item)
        if basis == "program_max_payout":
            return "El importe es el máximo publicado de un programa, no una recompensa individual. Investigar un target y demostrar impacto antes de preparar una entrega."
        if basis == "contest_prize_pool":
            return "El importe es un pool compartido del concurso, no un pago individual. Revisar reglas y premio individual antes de preparar una entrega."
        if basis != "task_amount":
            return "El tipo de recompensa todavía no está verificado como pago por tarea individual."
        if item.eligibility_status == "INELIGIBLE":
            return "La evidencia de la plataforma marca esta oportunidad como INELIGIBLE para Argentina o su vía de payout."
        if item.eligibility_status != "FULLY_ELIGIBLE":
            return "La elegibilidad para Argentina y el payout compatible no están verificados por evidencia de la plataforma."
        if item.status != "ready_to_deliver" or not item.ready_to_deliver:
            return "La tarea todavía no pasó todos los controles de WorkBank para entrega."
        return None

    def _rank_ready(self, limit: int) -> list[WorkItem]:
        # Legacy records are classified on read, so old security-program
        # ceilings cannot outrank a concrete task-level reward.
        ready = [
            i for i in self._items.values()
            if i.ready_to_deliver
            and i.status == "ready_to_deliver"
            and i.eligibility_status == "FULLY_ELIGIBLE"
            and _work_item_reward_basis(i) == "task_amount"
            and not _is_personal_assistance_item(i)
        ]
        ready.sort(key=_selection_sort_key, reverse=True)
        return ready[:limit]

    # ── Internals ──
    @staticmethod
    def _prepare_deliverables(opp: Opportunity) -> list[str]:
        """Describe the preparation state without asserting unverified facts."""
        deliverables = [
            f"submission_draft: {opp.title[:80]}",
            "terms_check_pending: revisar términos actuales y elegibilidad antes de enviar",
            "profile_match_pending: confirmar requisitos de cuenta, experiencia y portfolio",
        ]
        if opp.payment > 0:
            label = "reward_verified" if opp.payment_proven else "reward_reported"
            deliverables.append(f"{label}: {opp.currency} {opp.payment:.2f}")
        return deliverables

    def _summary(
        self,
        new_items: int = 0,
        scanned: int = 0,
        eligible: int = 0,
        rejected: dict[str, list[str]] | None = None,
        success_floor_rejected: dict[str, list[str]] | None = None,
    ) -> dict:
        ready = [
            i for i in self._items.values()
            if i.ready_to_deliver
            and i.status == "ready_to_deliver"
            and i.eligibility_status == "FULLY_ELIGIBLE"
            and _work_item_reward_basis(i) == "task_amount"
            and not _is_personal_assistance_item(i)
        ]
        needs_access = [
            i for i in self._items.values()
            if i.status == "needs_access" and not _is_personal_assistance_item(i)
        ]
        research_required = [i for i in self._items.values() if i.status == "research_required"]
        delivered = [i for i in self._items.values() if i.status == "delivered"]
        rejected = rejected or {}
        success_floor_rejected = success_floor_rejected or {}
        return {
            "scanned": scanned,
            "eligible_zero_barrier": eligible,
            "strict_rejected": len(rejected),
            "success_floor_rejected": len(success_floor_rejected),
            "new_items_added": new_items,
            "total_in_bank": len(self._items),
            "ready_to_deliver": len(ready),
            "needs_access": len(needs_access),
            "research_required": len(research_required),
            "delivered": len(delivered),
            "rejected": rejected,
            "rejected_reasons": sorted(
                {reason for reasons in rejected.values() for reason in reasons} | {reason for reasons in success_floor_rejected.values() for reason in reasons}
            ),
            "targets": self.progress(),
            "weekly_best": [i.to_dict() for i in self.best_weekly()],
        }

    def to_dict(self) -> dict:
        return {
            "store_path": str(self._store_path),
            "persistence_error": self.last_error,
            **self._summary(),
            "items": [i.to_dict() for i in sorted(self._items.values(), key=_overview_sort_key)],
        }

    def _load(self) -> None:
        try:
            if self._store_path.exists():
                data = json.loads(self._store_path.read_text())
                valid_fields = {
                    "id",
                    "title",
                    "platform",
                    "category",
                    "reward",
                    "barrier_score",
                    "employment_type",
                    "kind",
                    "compensation_type",
                    "eligibility_status",
                    "salary_min",
                    "salary_max",
                    "currency",
                    "source",
                    "country",
                    "remote",
                    "source_ref",
                    "status",
                    "access_status",
                    "access_requirement",
                    "deliverables",
                    "created_at",
                    "ready_to_deliver",
                    "description",
                    "url",
                    "payout_method",
                    "payout_method_rationale",
                    "reward_basis",
                    "reward_class",
                    "autonomy_score",
                    "autonomy_blockers",
                    "queue_category",
                    "eligibility_reasons",
                    "estimated_time_hours",
                    "payment_proven",
                }
                for raw in data.get("items", []):
                    filtered = {k: v for k, v in raw.items() if k in valid_fields}
                    self._items[raw["id"]] = WorkItem(**filtered)
            self.last_error = None
        except Exception as exc:  # pragma: no cover
            self.last_error = f"load: {exc}"
            logger.warning("Could not load workbank store: %s", exc)

    def _save(self) -> None:
        try:
            self._store_path.parent.mkdir(parents=True, exist_ok=True)
            self._store_path.write_text(json.dumps({"items": [i.to_dict() for i in self._items.values()]}, indent=2))
            self.last_error = None
        except Exception as exc:  # pragma: no cover
            self.last_error = f"save: {exc}"
            logger.warning("Could not save workbank store: %s", exc)


_workbank: WorkBank | None = None


def get_workbank(store_path: str | Path | None = None) -> WorkBank:
    """Process-wide WorkBank singleton (or a fresh one for tests)."""
    global _workbank
    if _workbank is None:
        _workbank = WorkBank(store_path)
    return _workbank


def run_daily_cycle(target: int | None = None, opportunities: list[Opportunity] | None = None) -> dict:
    """Scheduler entry point: run the daily work-bank cycle autonomously.

    Runs in a dedicated thread so ``asyncio.run`` is always safe regardless of
    the scheduler's loop. Never raises: failures are returned in the summary.
    """
    import asyncio
    import threading

    def _work() -> dict:
        from cores.direct_work_engine.engine import DirectWorkEngine

        engine = DirectWorkEngine()
        try:
            from api.adapters.legacy import build_default_adapters

            for adapter in build_default_adapters():
                if adapter.source.platform not in engine.discovery.adapters:
                    engine.register_adapter(adapter)
        except Exception as exc:  # pragma: no cover
            logger.warning("run_daily_cycle: could not register adapters: %s", exc)

        found = opportunities
        if found is None:
            found = asyncio.run(engine.discovery.discover_all())
        found = found or []

        # 2. Register the bug bounty adapter so live program data is included.
        try:
            from api.adapters.direct_work_bugbounty import BugBountyDweAdapter

            if "bugbounty" not in {a.__class__.__name__ for a in engine.discovery.adapters.values()}:
                engine.register_adapter(BugBountyDweAdapter())
        except Exception as exc:  # pragma: no cover
            logger.warning("run_daily_cycle: could not register bugbounty adapter: %s", exc)

        # 3. Register newly discovered platforms from autonomous engine
        try:
            registered = asyncio.run(engine.register_discovered_platforms())
            if registered > 0:
                logger.info("Registered %d newly discovered platforms", registered)
        except Exception as exc:
            logger.warning("run_daily_cycle: could not register discovered platforms: %s", exc)

        profile = _build_learned_profile(
            UserProfile(
                name="Adriel",
                country="Argentina",
                languages={"es", "en"},
                skills={"python", "go", "unity", "typescript"},
                experience_level=ExperienceLevel.NONE,
                remote_only=True,
                accepts_ai_tools=True,
                has_portfolio=False,
                preferred_employment_types=[
                    EmploymentType.BOUNTY,
                    EmploymentType.OPEN_CALL,
                    EmploymentType.MICROTASK,
                    EmploymentType.CHALLENGE,
                    EmploymentType.PRIZE,
                ],
                preferred_categories=[
                    OpportunityCategory.BUG_BOUNTY,
                    OpportunityCategory.DEV_BOUNTY,
                    OpportunityCategory.SECURITY_RESEARCH,
                    OpportunityCategory.OSS_BOUNTIES,
                    OpportunityCategory.OPEN_SOURCE,
                    OpportunityCategory.AI_ENGINEERING,
                    OpportunityCategory.ML_ENGINEERING,
                    OpportunityCategory.LLM_ENGINEERING,
                    OpportunityCategory.PROMPT_ENGINEERING,
                    OpportunityCategory.AI_EVALUATION,
                    OpportunityCategory.BLOCKCHAIN_DEVELOPMENT,
                    OpportunityCategory.SMART_CONTRACTS,
                    OpportunityCategory.API_DEVELOPMENT,
                    OpportunityCategory.SDK_DEVELOPMENT,
                    OpportunityCategory.BACKEND,
                    OpportunityCategory.INFRASTRUCTURE,
                    OpportunityCategory.DEVOPS,
                    OpportunityCategory.CLOUD,
                    OpportunityCategory.QA_AUTOMATION,
                    OpportunityCategory.BROWSER_AUTOMATION,
                    OpportunityCategory.DATA_ENGINEERING,
                    OpportunityCategory.WEB_SCRAPING,
                    OpportunityCategory.CODE_REVIEW,
                    OpportunityCategory.REVERSE_ENGINEERING,
                    OpportunityCategory.EMBEDDED,
                    OpportunityCategory.IOT,
                    OpportunityCategory.TECHNICAL_WRITING,
                    OpportunityCategory.DOCUMENTATION,
                    OpportunityCategory.GAME_DEVELOPMENT,
                    OpportunityCategory.COMPETITIONS,
                ],
                excluded_categories=[
                    OpportunityCategory.DATA_ANNOTATION,
                    OpportunityCategory.SYNTHETIC_DATA,
                ],
                excluded_kinds=[OpportunityKind.JOB],
                excluded_employment_types=[
                    EmploymentType.FULL_TIME,
                    EmploymentType.PART_TIME,
                    EmploymentType.CONTRACT,
                    EmploymentType.FREELANCE,
                    EmploymentType.PROJECT,
                    EmploymentType.RETAINER,
                ],
                min_payment=10.0,
            )
        )
        return get_workbank().daily_cycle(found, target=target, profile=profile)

    result: dict = {}

    def _runner() -> None:
        try:
            result.update(_work())
        except Exception as exc:  # pragma: no cover
            logger.exception("run_daily_cycle failed: %s", exc)
            result["error"] = str(exc)

    thread = threading.Thread(target=_runner, daemon=True)
    thread.start()
    thread.join(timeout=180)
    return result or {"error": "work bank cycle timed out"}
