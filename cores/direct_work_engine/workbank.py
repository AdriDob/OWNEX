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
    status: str = "preparing"  # preparing | ready_to_apply | ready_to_deliver | needs_access | delivered
    access_status: str = "public"
    access_requirement: str = ""
    deliverables: list[str] = field(default_factory=list)
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    ready_to_deliver: bool = False
    description: str = ""
    url: str = ""
    payout_method: str = ""
    payout_method_rationale: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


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
        preference filters as the recommender apply (excluded categories and the
        minimum reward floor). Quality over quantity.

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

        excluded = {c.value if hasattr(c, "value") else str(c) for c in profile.excluded_categories} if profile is not None else set()

        eligible: list[tuple[Opportunity, float]] = []
        rejected: dict[str, list[str]] = {}
        floor_rejected: dict[str, list[str]] = {}
        scanned_total = len(opportunities)
        if profile is not None and success_floor > 0.0:
            # Program catalogs are leads for manual review, not delivery tasks;
            # their zero/unknown per-finding amount must not be treated as a
            # zero acceptance rate by the delivery success filter.
            program_catalogs = [
                opp for opp in opportunities
                if (getattr(opp, "metadata", None) or {}).get("source_kind") == "bounty_program"
            ]
            delivery_candidates = [opp for opp in opportunities if opp not in program_catalogs]
            success_filter = IntelligentRecommender(config=MAX_SUCCESS_RECOMMENDER_CONFIG)
            kept = success_filter.filter_by_success_floor(delivery_candidates, profile)
            passed_ids = {o.id for o in kept}
            floor_rejected = {
                opp.id: [f"below_success_floor_{int(success_floor * 100)}%"]
                for opp in delivery_candidates
                if opp.id not in passed_ids
            }
            opportunities = [*kept, *program_catalogs]

        for opp in opportunities:
            opp_meta = getattr(opp, "metadata", None) or {}
            is_program_catalog = opp_meta.get("source_kind") == "bounty_program"
            if is_program_catalog:
                existing = self._items.get(opp.id)
                if existing is not None:
                    # New provider facts can invalidate an earlier promotion.
                    # Revoke stale delivery-ready state before scoring/selection.
                    existing.reward = 0.0
                    existing.status = "needs_access"
                    existing.ready_to_deliver = False
                    existing.access_status = "needs_manual_setup"
                    existing.access_requirement = (
                        "Programa descubierto, no una tarea lista para entregar: revisar scope vigente, "
                        "recompensas mínimas por severidad, KYC/elegibilidad desde Argentina y reglas "
                        "antes de seleccionar un activo o preparar un PoC."
                    )
                    existing.deliverables = self._prepare_deliverables(opp)
                    existing.description = opp.description or ""
                    existing.url = opp.url or ""
                    self._items[opp.id] = existing
            # El modelo tolera category como string (router serializa enums);
            # normalizar antes de comparar (fix contrato roto, E2E 2026-08-25).
            opp_category = getattr(opp.category, "value", opp.category)
            if str(opp_category) in excluded:
                rejected[opp.id] = ["excluded_category"]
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
            if score.total >= _MIN_BARRIER_SCORE or is_program_catalog:
                # Keep provider program listings as manual-review leads even
                # when their per-finding reward is unknown.
                eligible.append((opp, score.total))

        eligible.sort(key=lambda pair: pair[0].payment, reverse=True)
        selected = eligible[:target]

        new_count = 0
        for opp, barrier in selected:
            platform_key = opp.platform.value if hasattr(opp.platform, "value") else str(opp.platform)
            opp_meta = getattr(opp, "metadata", None) or {}
            is_program_catalog = opp_meta.get("source_kind") == "bounty_program"
            access_status, requirement = _PLATFORM_ACCESS_OVERRIDE.get(
                platform_key,
                PLATFORM_ACCESS.get(platform_key, ("needs_manual_setup", "Configurar el acceso a la plataforma.")),
            )
            if is_program_catalog:
                access_status = "needs_manual_setup"
                requirement = (
                    "Programa descubierto, no una tarea lista para entregar: revisar scope vigente, "
                    "recompensas mínimas por severidad, KYC/elegibilidad desde Argentina y reglas "
                    "antes de seleccionar un activo o preparar un PoC."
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
            comp_type = getattr(opp, "compensation_type", "UNKNOWN")
            elig = getattr(opp, "eligibility_status", "UNKNOWN")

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
            )

            if kind == "job":
                # Employment: application flow, NOT deliverable submission.
                # ready_to_deliver stays False — jobs never enter bounty delivery.
                item.status = "ready_to_apply"
            elif is_program_catalog:
                # Public program listings do not identify a specific issue,
                # authorized target, severity floor or user eligibility.
                # Keep the program in the bank, but never label it deliverable.
                item.status = "needs_access"
                item.ready_to_deliver = False
            elif access_status == "public" and item.deliverables:
                item.status = "ready_to_deliver"
                item.ready_to_deliver = True
            else:
                item.status = "needs_access"

            existing_item = self._items.get(item.id)
            if existing_item is None:
                self._items[item.id] = item
                new_count += 1
            elif is_program_catalog:
                # Reconcile stale program-catalog rows from older adapter versions.
                # Preserve the original creation timestamp but revoke any stale
                # delivery-ready state and replace the misleading ceiling amount.
                item.created_at = existing_item.created_at
                self._items[item.id] = item

        self._save()

        # Publicar evento de inicio de pipeline para nuevos items listos para entregar
        bus = get_agent_bus()
        for item in self._items.values():
            if item.ready_to_deliver and item.id not in self._published_pipeline_ids:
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

            for item in self._items.values():
                if item.ready_to_deliver:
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

        # Paquetes de ejecución (V6.1): todo ítem ready_to_deliver obtiene un
        # ExecutionPackage persistido e idempotente. Best-effort: un fallo del
        # empaquetado jamás rompe el ciclo del banco.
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
        """The best delivery-ready jobs by reward (default: monthly goal)."""
        return self._rank_ready(limit)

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
        if not item:
            return False
        item.status = "delivered"
        item.ready_to_deliver = False
        self._save()
        return True

    def get_item(self, item_id: str) -> WorkItem | None:
        return self._items.get(item_id)

    def _rank_ready(self, limit: int) -> list[WorkItem]:
        ready = [i for i in self._items.values() if i.ready_to_deliver]
        ready.sort(key=lambda i: i.reward, reverse=True)
        return ready[:limit]

    # ── Internals ──
    @staticmethod
    def _prepare_deliverables(opp: Opportunity) -> list[str]:
        """Describe the preparation state without asserting unverified facts."""
        metadata = getattr(opp, "metadata", None) or {}
        if metadata.get("source_kind") == "bounty_program":
            return [
                f"program_discovery: {opp.title[:80]} (not a specific bounty task)",
                "scope_review_pending: verify the current official scope and exclusions",
                "reward_review_pending: verify minimum reward for the relevant severity and asset type",
                "eligibility_review_pending: verify KYC, participant restrictions and Argentina eligibility",
                "target_selection_pending: select one exact authorized asset before technical work",
                "human_submission_required: prepare a truthful report only after reproducible evidence",
            ]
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
        ready = [i for i in self._items.values() if i.ready_to_deliver]
        needs_access = [i for i in self._items.values() if i.status == "needs_access"]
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
            "items": [i.to_dict() for i in sorted(self._items.values(), key=lambda i: i.reward, reverse=True)],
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
                    OpportunityCategory.AI_EVALUATION,
                    OpportunityCategory.DATA_ANNOTATION,
                    OpportunityCategory.SYNTHETIC_DATA,
                    OpportunityCategory.WEB_SCRAPING,
                ],
                excluded_categories=[
                    OpportunityCategory.FULL_STACK,
                    OpportunityCategory.FRONTEND,
                    OpportunityCategory.BACKEND,
                    OpportunityCategory.CLOUD,
                    OpportunityCategory.DEVOPS,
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
