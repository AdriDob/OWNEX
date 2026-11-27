"""Single Source of Truth for work-category taxonomies across engines.

The system has several local ``OpportunityCategory`` enums, one per engine
layer. Each layer legitimately models its own granularity, but they must map
onto ONE product taxonomy: ``cores.direct_work_engine.models.OpportunityCategory``
(the 38-category canonical set used by scoring, career planning and reporting).

This module declares the explicit, exhaustive mappings between every engine
taxonomy and the canonical one. Tests enforce exhaustiveness: adding a member
to a local enum without registering its canonical equivalent fails CI.

Mapping policy: exact matches map directly; approximate matches map to the
closest canonical family with the rationale documented inline. Mappings are
total but NOT injective (two local categories may share a canonical target).
"""

from __future__ import annotations

from core.opportunity.mercenary_filter import OpportunityCategory as MercenaryCategory
from cores.direct_work_engine.models import OpportunityCategory
from cores.opensource.categories import OpenSourceCategory
from cores.opportunity.engine import OpportunityCategory as EngineOpportunityCategory
from cores.opportunity.global_sources import OpportunityCategory as GlobalSourceCategory

__all__ = [
    "OpportunityCategory",
    "EngineOpportunityCategory",
    "GlobalSourceCategory",
    "MercenaryCategory",
    "OpenSourceCategory",
    "ENGINE_TO_CANONICAL",
    "GLOBAL_SOURCE_TO_CANONICAL",
    "MERCENARY_TO_CANONICAL",
    "OPEN_SOURCE_TO_CANONICAL",
    "to_canonical",
]

# cores.opportunity.engine (12 categories) -> canonical
ENGINE_TO_CANONICAL: dict[EngineOpportunityCategory, OpportunityCategory] = {
    EngineOpportunityCategory.BUG_BOUNTY: OpportunityCategory.BUG_BOUNTY,
    EngineOpportunityCategory.DEV_BOUNTY: OpportunityCategory.DEV_BOUNTY,
    # Desarrollo de software con recompensas financiadas (bounties, paid issues, PRs).
    # Separado de security bug bounty por tipo de tarea.
    EngineOpportunityCategory.AGENT_MARKET: OpportunityCategory.COMPETITIONS,
    # Freelance technical work without a hiring process ≈ general engineering.
    EngineOpportunityCategory.FREELANCE_TECH: OpportunityCategory.SOFTWARE_ENGINEERING,
    EngineOpportunityCategory.DATA_ANNOTATION: OpportunityCategory.DATA_ANNOTATION,
    # HIT-style microtasks: the dominant microtask supply OWNEX sources is
    # AI-training annotation work (Outlier/Mercor/Mindrift family).
    EngineOpportunityCategory.MICROTASKS: OpportunityCategory.DATA_ANNOTATION,
    EngineOpportunityCategory.TESTING_QA: OpportunityCategory.QA_AUTOMATION,
    EngineOpportunityCategory.OPEN_SOURCE: OpportunityCategory.OPEN_SOURCE,
    EngineOpportunityCategory.AI_EVALUATION: OpportunityCategory.AI_EVALUATION,
    # Building/selling APIs ≈ the API development family.
    EngineOpportunityCategory.API_MARKETPLACE: OpportunityCategory.API_DEVELOPMENT,
    # No dedicated products category canonically; engineering output is the
    # closest family (templates, tools, digital assets built as software).
    EngineOpportunityCategory.DIGITAL_PRODUCTS: OpportunityCategory.SOFTWARE_ENGINEERING,
    EngineOpportunityCategory.TECH_CHALLENGES: OpportunityCategory.COMPETITIONS,
    # 2026-11-10 engine categories added by catalog expansion — same
    # precedents as their siblings above.
    EngineOpportunityCategory.QA_TESTING: OpportunityCategory.QA_AUTOMATION,
    EngineOpportunityCategory.CYBERSECURITY: OpportunityCategory.SECURITY_RESEARCH,
    EngineOpportunityCategory.WEB3_AUDITS: OpportunityCategory.SMART_CONTRACTS,
    EngineOpportunityCategory.JUNIOR_JOBS: OpportunityCategory.SOFTWARE_ENGINEERING,
}

# cores.opportunity.global_sources (5 curated source families) -> canonical
GLOBAL_SOURCE_TO_CANONICAL: dict[GlobalSourceCategory, OpportunityCategory] = {
    GlobalSourceCategory.bug_bounty: OpportunityCategory.BUG_BOUNTY,
    GlobalSourceCategory.dev_bounty: OpportunityCategory.DEV_BOUNTY,
    GlobalSourceCategory.agent_markets: OpportunityCategory.COMPETITIONS,
    # Entry-level data work ≈ annotation family.
    GlobalSourceCategory.data_entry: OpportunityCategory.DATA_ANNOTATION,
    # AI-training platforms (Outlier/Mercor/Alignerr/Mindrift family,
    # curated 2026-08-25): hourly evaluation streams ≈ ai_evaluation.
    GlobalSourceCategory.ai_evaluation: OpportunityCategory.AI_EVALUATION,
    # 2026-11-10 source-catalog expansion families (junior_jobs + niche
    # categories). Mapped defensively so the module imports even while
    # parallel agents extend/revert the enum mid-edit.
    **{
        member: canonical
        for name, canonical in {
            # Entry-level/junior job boards: employment-family ≈ software
            # engineering (same precedent as FREELANCE_TECH/DIGITAL_PRODUCTS).
            "junior_jobs": OpportunityCategory.SOFTWARE_ENGINEERING,
            "cybersecurity": OpportunityCategory.SECURITY_RESEARCH,
            "data_science": OpportunityCategory.DATA_ENGINEERING,
            "remote_work": OpportunityCategory.SOFTWARE_ENGINEERING,
            "bounties": OpportunityCategory.OSS_BOUNTIES,
            "web3_audits": OpportunityCategory.SMART_CONTRACTS,
            "marketplaces": OpportunityCategory.SOFTWARE_ENGINEERING,
            "qa_testing": OpportunityCategory.QA_AUTOMATION,
            # Freelance task boards are employment-family work.
            "freelance_tasks": OpportunityCategory.SOFTWARE_ENGINEERING,
            # Consulting/design/support are work types, not IT domains:
            # they land on the employment-family catch-all and on
            # FRONTEND for creative work, same precedent as
            # FREELANCE_TECH / DIGITAL_PRODUCTS below.
            "consulting": OpportunityCategory.SOFTWARE_ENGINEERING,
            "tech_support": OpportunityCategory.SOFTWARE_ENGINEERING,
            "design": OpportunityCategory.FRONTEND,
        }.items()
        if (member := getattr(GlobalSourceCategory, name, None)) is not None
    },
}

# core.opportunity.mercenary_filter (11 prioritized categories) -> canonical
MERCENARY_TO_CANONICAL: dict[MercenaryCategory, OpportunityCategory] = {
    MercenaryCategory.BUG_BOUNTY: OpportunityCategory.BUG_BOUNTY,
    MercenaryCategory.DEVELOPMENT_TASKS: OpportunityCategory.SOFTWARE_ENGINEERING,
    MercenaryCategory.TESTING_QA: OpportunityCategory.QA_AUTOMATION,
    MercenaryCategory.AI_EVALUATION: OpportunityCategory.AI_EVALUATION,
    MercenaryCategory.GAME_PROGRAMMING: OpportunityCategory.GAME_DEVELOPMENT,
    # Enterprise automation work lives in the browser-automation family.
    MercenaryCategory.ENTERPRISE_AUTOMATION: OpportunityCategory.BROWSER_AUTOMATION,
    MercenaryCategory.DATA_ENGINEERING: OpportunityCategory.DATA_ENGINEERING,
    # devops_cloud spans both canonical families; DevOps is the primary.
    MercenaryCategory.DEVOPS_CLOUD: OpportunityCategory.DEVOPS,
    MercenaryCategory.TECHNICAL_DOCUMENTATION: OpportunityCategory.TECHNICAL_WRITING,
    MercenaryCategory.HACKATHONS: OpportunityCategory.COMPETITIONS,
    # Funded open-source work ≈ bounties paid on OSS repositories.
    MercenaryCategory.FUNDED_OPEN_SOURCE: OpportunityCategory.OSS_BOUNTIES,
}


# cores.opensource.categories (10 contribution types) -> canonical
OPEN_SOURCE_TO_CANONICAL: dict[OpenSourceCategory, OpportunityCategory] = {
    OpenSourceCategory.BUG_BOUNTY: OpportunityCategory.BUG_BOUNTY,
    # Security audit work ≈ the security-research family.
    OpenSourceCategory.SECURITY_AUDIT: OpportunityCategory.SECURITY_RESEARCH,
    OpenSourceCategory.CODE_REVIEW: OpportunityCategory.CODE_REVIEW,
    # OSS testing contributions ≈ the QA family (same precedent as TESTING_QA).
    OpenSourceCategory.TESTING: OpportunityCategory.QA_AUTOMATION,
    OpenSourceCategory.DOCUMENTATION: OpportunityCategory.DOCUMENTATION,
    OpenSourceCategory.INFRASTRUCTURE: OpportunityCategory.INFRASTRUCTURE,
    # Performance work is engineering output on a codebase.
    OpenSourceCategory.PERFORMANCE: OpportunityCategory.SOFTWARE_ENGINEERING,
    # Accessibility is predominantly frontend engineering.
    OpenSourceCategory.ACCESSIBILITY: OpportunityCategory.FRONTEND,
    # Translation/localization of docs and UI strings ≈ writing family.
    OpenSourceCategory.LOCALIZATION: OpportunityCategory.TECHNICAL_WRITING,
    # Tool building ≈ general engineering output.
    OpenSourceCategory.TOOLING: OpportunityCategory.SOFTWARE_ENGINEERING,
}


def to_canonical(
    category: (EngineOpportunityCategory | GlobalSourceCategory | MercenaryCategory | OpenSourceCategory | OpportunityCategory),
) -> OpportunityCategory:
    """Convert any engine-layer category to its canonical equivalent."""
    if isinstance(category, OpportunityCategory):
        return category
    if isinstance(category, EngineOpportunityCategory):
        return ENGINE_TO_CANONICAL[category]
    if isinstance(category, GlobalSourceCategory):
        return GLOBAL_SOURCE_TO_CANONICAL[category]
    if isinstance(category, MercenaryCategory):
        return MERCENARY_TO_CANONICAL[category]
    if isinstance(category, OpenSourceCategory):
        return OPEN_SOURCE_TO_CANONICAL[category]
    raise ValueError(f"Unknown opportunity category type: {type(category).__name__}")
