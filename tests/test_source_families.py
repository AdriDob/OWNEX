"""Level-2 source family contract.

Families expand the catalog without adding canonical OpportunityCategory
values: canonical stays the 38-value level-1 taxonomy.
"""

from __future__ import annotations

from cores.direct_work_engine.models import OpportunityCategory
from cores.opportunity.global_sources import OpportunityCategory as CatalogCategory
from cores.opportunity.global_sources import SourceDefinition, get_sources
from cores.opportunity.source_families import (
    SOURCE_FAMILY_TO_CANONICAL,
    SourceFamily,
    canonical_for_family,
    catalog_family_summary,
    source_family_for,
)


def _source(name: str, description: str = "", **kwargs: object) -> SourceDefinition:
    defaults: dict[str, object] = {
        "name": name,
        "url": "https://example.com",
        "category": CatalogCategory.dev_bounty,
        "description": description,
        "type": "platform",
        "apply_method": "profile_only",
    }
    defaults.update(kwargs)
    return SourceDefinition(**defaults)  # type: ignore[arg-type]


class TestSourceFamilies:
    def test_priority_families_exist(self) -> None:
        # 2026-11-20: agent_native_markets added (Clustly/AgentHansa/TaskMarket).
        assert len(SourceFamily) == 8

    def test_family_targets_are_canonical_categories(self) -> None:
        for family, target in SOURCE_FAMILY_TO_CANONICAL.items():
            assert target in set(OpportunityCategory)
            assert canonical_for_family(family) is target

    def test_keyword_classification_examples(self) -> None:
        by_name = {source.name: source for source in get_sources()}
        assert source_family_for(by_name["Outlier"]) is SourceFamily.AI_CODING_EVALUATION
        assert source_family_for(by_name["Test IO"]) is SourceFamily.QA_TESTING_SERVICES
        assert source_family_for(by_name["Algora"]) is SourceFamily.FUNDED_OSS_GRANTS
        assert source_family_for(by_name["Immunefi"]) is None

    def test_explicit_source_family_wins(self) -> None:
        source = _source("Custom", source_family=SourceFamily.QA_TESTING_SERVICES.value)
        assert source_family_for(source) is SourceFamily.QA_TESTING_SERVICES

    def test_summary_counts_match_current_catalog(self) -> None:
        summary = catalog_family_summary()
        # 2026-11-10: catalog expanded past the 1000-source cap; the summary
        # unions the capped catalog with own_work_sources extensions, so
        # totals track the live catalog — assert consistency, not literals.
        classified = sum(summary["family_counts"].values())
        assert summary["unclassified"] == summary["total_catalog_entries"] - classified
        assert summary["total_catalog_entries"] >= 1000
        # 2026-08-04: base catalog +40 sources; Defined.ai and Shaip
        # land in ai_coding_evaluation (12 -> 14).
        # 2026-11-20: twin-tree consolidation + Open Source Income expansion
        # grew every family (qa 6->8, grants 17->30, api 0->5, devops 0->7,
        # data 1->6, browser 0->6); +Drips in funded_oss_grants (30->31).
        # 2026-11-20 round-2 expansion: +8 ai_coding_evaluation (micro1,
        # AfterQuery, RemoExperts, SME Careers, Corridoor + 3 aggregators),
        # +5 funded_oss_grants, +3 agent_native_markets (BasedAgents,
        # ClawHunt, Agentics). Cap reshuffle: api_sdk_integration 5→4,
        # browser_automation_gigs 6→4. Base-catalog-only (outside cap):
        # Clawlancer, AgentBounties, Jobbi, Challenge.gov, ZeroDay.Cloud,
        # Open Source Collective, Stacker News.
        # 2026-11-23: parallel catalog WIP shifted counts — grants 36→39,
        # devops 7→6 (net catalog 1025). Literals re-pinned to live catalog;
        # consistency asserts above remain the real guard.
        assert summary["family_counts"]["ai_coding_evaluation"] == 27
        assert summary["family_counts"]["qa_testing_services"] == 8
        assert summary["family_counts"]["funded_oss_grants"] == 39
        assert summary["family_counts"]["api_sdk_integration"] == 4
        assert summary["family_counts"]["devops_cloud_tasks"] == 6
        assert summary["family_counts"]["data_engineering_tasks"] == 6
        assert summary["family_counts"]["browser_automation_gigs"] == 4
        # 2026-11-27: +Taskmarket (sources_expansion/agent_markets_extra —
        # adapter-backed listing of taskmarket.dev, kept alongside the base
        # catalog's "Daydreams TaskMarket" entry).
        assert summary["family_counts"]["agent_native_markets"] == 7
        by_family = summary["sources_by_family"]
        assert "Algora" in by_family["funded_oss_grants"]
        assert "Test IO" in by_family["qa_testing_services"]
        assert "uTest" in by_family["qa_testing_services"]
        assert "Outlier" in by_family["ai_coding_evaluation"]
