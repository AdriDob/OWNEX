from __future__ import annotations

from cores.opportunity.autonomous_bounty_policy import (
    EvidenceArtifact,
    assess_research_readiness,
    check_report_package,
    load_program_catalog,
    post_report_manual_checks,
    program_report_preflight_blockers,
    rank_programs,
)


def _catalog():
    return {program.program_id: program for program in load_program_catalog()}


def test_catalog_contains_only_public_security_program_candidates():
    programs = _catalog()

    assert {"flux-finance", "metric-omm", "sushiswap", "ichi"} <= set(programs)
    assert all(program.program_url.startswith("https://") for program in programs.values())
    assert all(program.scope_url.startswith("https://") for program in programs.values())


def test_flux_reward_schedule_preserves_fixed_high_and_medium_floors():
    flux = _catalog()["flux-finance"]

    high = flux.reward_band("high")
    medium = flux.reward_band("medium")
    assert high is not None
    assert medium is not None
    assert high.fixed is True
    assert high.minimum_usd == 25_000
    assert medium.fixed is True
    assert medium.minimum_usd == 10_000
    assert flux.payout_asset == "USDC"
    assert flux.stablecoin_payout is True
    assert flux.kyc_required_for_payout is False


def test_metric_reward_floor_is_not_misrepresented_as_a_fixed_reward():
    metric = _catalog()["metric-omm"]

    critical = metric.reward_band("critical")
    low = metric.reward_band("low")
    assert critical is not None
    assert low is not None
    assert critical.minimum_usd == 50_000
    assert critical.maximum_usd == 500_000
    assert critical.fixed is False
    assert low.fixed is True
    assert low.minimum_usd == 1_000


def test_private_metric_periphery_dependency_limits_full_coverage():
    metric = _catalog()["metric-omm"]
    readiness = assess_research_readiness(metric)

    assert readiness.status == "research_partial"
    assert readiness.can_start_autonomous_research is False
    assert readiness.can_start_component_limited_research is True
    assert "private_dependency_limits_complete_coverage" in readiness.limitations
    assert "credential_free_build_not_verified" in readiness.limitations


def test_unknown_source_access_is_blocked_instead_of_assumed_public():
    sushi = _catalog()["sushiswap"]
    readiness = assess_research_readiness(sushi)

    assert readiness.status == "blocked"
    assert "source_access_unknown" in readiness.blockers
    assert readiness.can_start_autonomous_research is False


def test_unknown_build_status_does_not_promote_flux_to_fully_ready():
    flux = _catalog()["flux-finance"]
    readiness = assess_research_readiness(flux)

    assert readiness.status == "research_partial"
    assert readiness.can_start_autonomous_research is False
    assert readiness.can_start_component_limited_research is True
    assert "credential_free_build_not_verified" in readiness.limitations


def test_ranking_prefers_autonomy_and_fixed_stablecoin_rewards_over_headline_maximum():
    ranked = rank_programs(list(_catalog().values()))

    assert [program.program_id for program in ranked[:2]] == ["flux-finance", "metric-omm"]


def test_program_report_preflight_blocks_unverified_source_deployment_mapping():
    flux = _catalog()["flux-finance"]
    blockers = program_report_preflight_blockers(flux)

    assert "research_readiness_research_partial" in blockers
    assert "source_to_deployment_identity_not_verified" in blockers


def test_report_package_requires_hash_addressed_artifacts_and_local_poc_run():
    flux = _catalog()["flux-finance"]
    kinds = (
        "scope_snapshot",
        "source_snapshot",
        "deployment_source_match",
        "local_poc_test",
        "impact_trace",
        "known_issues_review",
        "severity_analysis",
        "reproduction_bundle",
    )
    artifacts = [
        EvidenceArtifact(
            kind=kind,
            artifact_id=f"artifact-{kind}",
            sha256="a" * 64,
            origin=f"evidence/{kind}.json",
            captured_at="2026-12-31T12:00:00Z",
            run_id="foundry-run-001" if kind == "local_poc_test" else "",
            exit_code=0 if kind == "local_poc_test" else None,
        )
        for kind in kinds
    ]

    result = check_report_package(flux, artifacts)

    assert result.structurally_complete is True
    assert result.missing_artifacts == ()
    assert result.invalid_artifacts == ()


def test_report_package_rejects_poc_without_successful_run_provenance():
    flux = _catalog()["flux-finance"]
    result = check_report_package(
        flux,
        [
            EvidenceArtifact(
                kind="local_poc_test",
                artifact_id="poc-run",
                sha256="not-a-hash",
                origin="evidence/poc.log",
                captured_at="2026-12-31T12:00:00Z",
                run_id="",
                exit_code=1,
            )
        ],
    )

    assert result.structurally_complete is False
    assert "deployment_source_match" in result.missing_artifacts
    assert "poc-run" in result.invalid_artifacts



def test_argentina_payment_and_submission_checks_are_deferred_until_after_research():
    flux = _catalog()["flux-finance"]

    readiness = assess_research_readiness(flux)
    assert readiness.can_start_autonomous_research is False
    assert readiness.can_start_component_limited_research is True
    checks = post_report_manual_checks(flux)

    assert "verify_researcher_country_eligibility_for_argentina" in checks
    assert "verify_payout_route_usable_from_argentina" in checks
    assert "verify_submission_registration_requirement" in checks
    assert not any("kyc" in check for check in checks)
