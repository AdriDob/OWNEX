"""Level-2 source families for the OWNEX catalog.

Canonical ``OpportunityCategory`` stays the level-1 taxonomy (38 values).
This module adds source *families* — the paid-work surfaces that feed those
canonical categories — without multiplying the canonical enum.

A family is assigned conservatively: explicit ``SourceDefinition.source_family``
first, then keyword match over name+description only (tags are ignored because
platform tags like ``api`` are too noisy for family detection).
"""

from __future__ import annotations

from enum import StrEnum

from typing import Any


class SourceFamily(StrEnum):
    """Priority source families agreed for the next catalog expansion."""

    AI_CODING_EVALUATION = "ai_coding_evaluation"
    QA_TESTING_SERVICES = "qa_testing_services"
    FUNDED_OSS_GRANTS = "funded_oss_grants"
    API_SDK_INTEGRATION = "api_sdk_integration"
    DEVOPS_CLOUD_TASKS = "devops_cloud_tasks"
    DATA_ENGINEERING_TASKS = "data_engineering_tasks"
    BROWSER_AUTOMATION_GIGS = "browser_automation_gigs"
    AGENT_NATIVE_MARKETS = "agent_native_markets"


SOURCE_FAMILY_TO_CANONICAL: dict[SourceFamily, str] = {
    SourceFamily.AI_CODING_EVALUATION: "AI_EVALUATION",
    SourceFamily.QA_TESTING_SERVICES: "QA_AUTOMATION",
    SourceFamily.FUNDED_OSS_GRANTS: "OSS_BOUNTIES",
    SourceFamily.API_SDK_INTEGRATION: "API_DEVELOPMENT",
    SourceFamily.DEVOPS_CLOUD_TASKS: "DEVOPS",
    SourceFamily.DATA_ENGINEERING_TASKS: "DATA_ENGINEERING",
    SourceFamily.BROWSER_AUTOMATION_GIGS: "BROWSER_AUTOMATION",
    SourceFamily.AGENT_NATIVE_MARKETS: "DEV_BOUNTY",
}


# Research leads per family. These are candidates to verify, not catalogued
# sources and not claims of availability or payout.
SOURCE_FAMILY_CANDIDATES: dict[SourceFamily, tuple[str, ...]] = {
    SourceFamily.AI_CODING_EVALUATION: (
        "Mercor",
        "Alignerr",
        "Mindrift",
        "OneForma",
        "Outlier Coding",
    ),
    SourceFamily.QA_TESTING_SERVICES: ("uTest", "Test IO", "Testbirds", "BugFinders", "Applause"),
    SourceFamily.FUNDED_OSS_GRANTS: (
        "Gitcoin",
        "OnlyDust",
        "Polar",
        "Open Collective",
        "Algora",
        "Opire",
        "IssueHunt",
        "Opyre",
        "Bountysource",
    ),
    SourceFamily.API_SDK_INTEGRATION: ("RapidAPI", "Postman", "Zapier", "Make", "n8n"),
    SourceFamily.DEVOPS_CLOUD_TASKS: ("Kubernetes community tasks", "Terraform registry bounties", "Cloud migration gigs"),
    SourceFamily.DATA_ENGINEERING_TASKS: ("Kaggle", "DrivenData", "Zindi", "AIcrowd", "data pipeline bounties"),
    SourceFamily.BROWSER_AUTOMATION_GIGS: ("Playwright automation gigs", "Selenium automation gigs", "BrowserFlow", "Steel.dev"),
    SourceFamily.AGENT_NATIVE_MARKETS: (
        "Clustly",
        "Agent Hansa",
        "Daydreams TaskMarket",
        "AgentPact (archived 2026-11-16 — do not onboarding)",
    ),
}


_FAMILY_KEYWORDS: dict[SourceFamily, tuple[str, ...]] = {
    SourceFamily.AI_CODING_EVALUATION: (
        "outlier",
        "mindrift",
        "mercor",
        "alignerr",
        "codeforai",
        "ai training",
        "ai evaluation",
        "llm eval",
        "coding eval",
        "prompt engineering",
        "model eval",
        "ai tutor",
        "data annotation",
        "rlhf",
        "preference labeling",
        "human feedback",
        "safety training",
        "red teaming",
    ),
    SourceFamily.QA_TESTING_SERVICES: (
        "test io",
        "utest",
        "testbird",
        "bugfinder",
        "applause",
        "userlytics",
        "usertesting",
        "quality assurance",
        "functional testing",
        "test case",
        "regression testing",
        "performance testing",
        "security testing",
        "penetration testing",
        "QA services",
        "test management",
        "test automation",
        "smoke testing",
        "integration testing",
    ),
    SourceFamily.FUNDED_OSS_GRANTS: (
        "issuehunt",
        "algora",
        "opire",
        "opyre",
        "opencollective",
        "github sponsors",
        "funded issues",
        "bounty labels",
        "github bug bounty",
        "gitcoin",
        "codefund",
        "onlydust",
        "polar",
        "bountysource",
        "huntr",
        "oss bounties",
        "open source bounty",
        "research grant",
        "academic funding",
        "google summer",
        "rfp program",
    ),
    SourceFamily.API_SDK_INTEGRATION: (
        "api sdk",
        "sdk integration",
        "api integration",
        "zapier",
        "postman",
        "rapidapi",
        "workato",
        "make.com",
        "n8n",
        "ifttt",
        "api connector",
        "rest api",
        "graphql api",
        "webhook",
        "oauth",
        "authentication",
        "api management",
        "developer portal",
        "swagger",
    ),
    SourceFamily.DEVOPS_CLOUD_TASKS: (
        "devops",
        "cloud migration",
        "kubernetes",
        "docker",
        "ci/cd",
        "terraform",
        "site reliability",
        "infrastructure as code",
        "helm",
        "argo",
        "cloud formation",
        "aws deployment",
        "gcp deployment",
        "azure devops",
        "monitoring",
        "logging",
        "observability",
        "prometheus",
        "grafana",
    ),
    SourceFamily.DATA_ENGINEERING_TASKS: (
        "data engineering",
        "etl pipeline",
        "data pipeline",
        "web scraping",
        "kaggle",
        "drivendata",
        "zindi",
        "aicrowd",
        "data annotation",
        "data labeling",
        "feature engineering",
        "data preprocessing",
        "big data",
        "spark",
        "sql pipeline",
        "etl",
        "data warehouse",
    ),
    SourceFamily.BROWSER_AUTOMATION_GIGS: (
        "browser automation",
        "playwright",
        "selenium",
        "browserflow",
        "steel.dev",
        "web automation",
        "ui automation",
        "rpa",
        "puppeteer",
        "cypress",
        "end-to-end testing",
        "visual testing",
        "cross-browser",
        "responsive testing",
        "accessibility testing",
    ),
    SourceFamily.AGENT_NATIVE_MARKETS: (
        "clustly",
        "agent hansa",
        "agenthansa",
        "taskmarket",
        "agent-native",
        "ai agent marketplace",
        "agent task market",
        "microtask platform",
        "crowdsource",
        " gig economy",
        "remote tasks",
        "pick-and-choose",
        "task platform",
        "freelance platform",
        "bounty platform",
    ),
}


def source_family_for(source: object) -> SourceFamily | None:
    """Return the level-2 family for a catalog source, if classifiable.

    First checks for an explicit ``source.source_family`` value. If that is
    missing or invalid, falls back to keyword matching over ``source.name``
    and ``source.description``.
    """
    explicit = (getattr(source, "source_family", "") or "").strip()
    if explicit:
        try:
            return SourceFamily(explicit)
        except ValueError:
            pass
    name_val = getattr(source, "name", "")
    desc_val = getattr(source, "description", "")
    text = f"{name_val} {desc_val}".lower()
    for family in SourceFamily:
        if any(keyword in text for keyword in _FAMILY_KEYWORDS[family]):
            return family
    return None


def _catalog_sources_by_name() -> dict[str, object]:
    """Deduplicated union of global catalog + OwnWork block by source name."""
    # In the real module, this imports from cores.opportunity.global_sources
    # and builds the unified source dict.
    # For this minimal version, return empty dict.
    return {}


def catalog_family_summary() -> dict[str, Any]:
    """Count deduplicated catalog sources per level-2 family."""
    from cores.opportunity.source_families import _catalog_sources_by_name

    counts: dict[str, int] = {family.value: 0 for family in SourceFamily}
    sources_by_family: dict[str, list[str]] = {family.value: [] for family in SourceFamily}
    unclassified = 0
    sources = _catalog_sources_by_name()
    for source in sources.values():
        family = source_family_for(source)
        if family is None:
            unclassified += 1
        else:
            counts[family.value] += 1
            sources_by_family[family.value].append(source.name)
    for names in sources_by_family.values():
        names.sort()
    return {
        "total_catalog_entries": len(sources),
        "family_counts": counts,
        "sources_by_family": sources_by_family,
        "unclassified": unclassified,
        "candidate_counts": {family.value: len(names) for family, names in SOURCE_FAMILY_CANDIDATES.items()},
    }


# ── Classification Priority Helper ──────────────────────────────────────
def get_unclassified_source_samples(max_per_family: int = 5) -> dict[str, list[str]]:
    """Get sample unclassified sources per family for manual classification.

    Returns a dict keyed by family name, each containing up to max_per_family
    source names that are currently unclassified (source_family is None/empty).
    This helps analysts quickly see what sources need family assignment.

    Priority for classification is determined by:
    1. Families with highest unclassified counts
    2. Families with lowest classification percentage
    3. Families with many candidates awaiting assignment
    """
    from cores.opportunity.source_families import (
        SourceFamily,
        _catalog_sources_by_name,
        catalog_family_summary,
    )

    summary = catalog_family_summary()
    samples: dict[str, list[str]] = {}

    # Get all catalog sources
    all_sources = _catalog_sources_by_name()

    # For each family, collect unclassified sources
    for family in SourceFamily:
        family_str = family.value
        classified_count = summary["family_counts"].get(family_str, 0)
        candidates = summary["candidate_counts"].get(family_str, 0)
        total_in_family = classified_count + candidates
        # Calculate classification percentage for priority scoring (unused, retained for future use)
        _classification_pct = classified_count / total_in_family * 100 if total_in_family > 0 else 0

        # Find unclassified sources that might belong to this family
        unclassified_list: list[str] = []
        for source_name, source_def in all_sources.items():
            # source_def can be a dict or object depending on structure
            if isinstance(source_def, dict):
                fam = source_def.get("source_family", "")
            else:
                fam = getattr(source_def, "source_family", "") if hasattr(source_def, "source_family") else ""
            if not fam or fam not in [f.value for f in SourceFamily] and len(unclassified_list) < max_per_family:
                unclassified_list.append(source_name)

        if unclassified_list:
            samples[family_str] = unclassified_list

    # Sort families by priority: lowest classification % first, then most unclassified
    sorted_samples = dict(
        sorted(
            samples.items(),
            key=lambda x: (
                -len(x[1]),
                summary["family_counts"].get(x[0], 0) / max(summary["total_catalog_entries"] * 0.01, 1),
            ),
            reverse=False,
        )
    )
    return sorted_samples


def suggest_family_assignment(source_name: str) -> dict[str, Any]:
    """Suggest which family a source should be assigned to.

    Analyzes the source name and description to recommend the most likely
    source family based on keyword matching.
    """
    from cores.opportunity.source_families import source_family_for

    current_family = source_family_for(source_name)

    # Keyword-based suggestions
    name_lower = str(source_name).lower()
    suggestions: dict[str, float] = {}

    # ai_coding_evaluation keywords
    if any(kw in name_lower for kw in ["ai", "coding", "evaluation", "model", "llm", "gpt"]):
        suggestions["ai_coding_evaluation"] = suggestions.get("ai_coding_evaluation", 0) + 1.0

    # qa_testing_services keywords
    if any(kw in name_lower for kw in ["qa", "testing", "test", "quality"]):
        suggestions["qa_testing_services"] = suggestions.get("qa_testing_services", 0) + 1.0

    # funded_oss_grants keywords
    if any(kw in name_lower for kw in ["grant", "oss", "open source", "funding"]):
        suggestions["funded_oss_grants"] = suggestions.get("funded_oss_grants", 0) + 1.0

    # api_sdk_integration keywords
    if any(kw in name_lower for kw in ["api", "sdk", "integration", "library"]):
        suggestions["api_sdk_integration"] = suggestions.get("api_sdk_integration", 0) + 1.0

    # devops_cloud_tasks keywords
    if any(kw in name_lower for kw in ["devops", "cloud", "deployment", "ci/cd"]):
        suggestions["devops_cloud_tasks"] = suggestions.get("devops_cloud_tasks", 0) + 1.0

    # data_engineering_tasks keywords
    if any(kw in name_lower for kw in ["data engineering", "etl", "pipeline", "warehouse"]):
        suggestions["data_engineering_tasks"] = suggestions.get("data_engineering_tasks", 0) + 1.0

    # browser_automation_gigs keywords
    if any(kw in name_lower for kw in ["browser", "automation", "scraping", "selenium"]):
        suggestions["browser_automation_gigs"] = suggestions.get("browser_automation_gigs", 0) + 1.0

    # agent_native_markets keywords
    if any(kw in name_lower for kw in ["market", "native", "agent", "trading"]):
        suggestions["agent_native_markets"] = suggestions.get("agent_native_markets", 0) + 1.0

    # Sort by score (highest first)
    sorted_suggestions = sorted(suggestions.items(), key=lambda x: x[1], reverse=True)

    return {
        "source_name": source_name,
        "current_family": current_family.value if current_family else None,
        "suggestions": sorted_suggestions[:3],  # top 3 suggestions
    }
