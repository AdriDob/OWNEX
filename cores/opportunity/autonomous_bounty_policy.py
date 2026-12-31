"""Autonomous public bug-bounty intake policy.

This module ranks publicly researchable programs. It does not scan targets, access
accounts, submit reports, or claim that a reward is guaranteed.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_VALID_SOURCE_ACCESS = {"public", "partial", "private", "unknown"}
_VALID_SOURCE_IDENTITY = {"verified", "unverified", "partial", "unknown"}
_STABLECOINS = {"USDC", "USDT", "DAI", "USDS"}
_SHA256_RE = re.compile(r"^[a-fA-F0-9]{64}$")


@dataclass(frozen=True)
class RewardBand:
    """Published reward terms for one severity tier."""

    severity: str
    minimum_usd: int
    maximum_usd: int
    fixed: bool
    basis: str


@dataclass(frozen=True)
class SourceRepository:
    """Public source repository metadata, including known access limitations."""

    url: str
    public: bool | None
    last_observed_updated_at: str | None
    notes: str = ""


@dataclass(frozen=True)
class BountyProgramProfile:
    """Research and reward properties for one public bounty program."""

    program_id: str
    name: str
    platform: str
    program_url: str
    scope_url: str
    program_last_updated: str | None
    scope_public: bool | None
    source_access: str
    source_coverage: str
    source_repositories: tuple[SourceRepository, ...]
    private_dependency_detected: bool | None
    buildable_without_credentials: bool | None
    source_deployment_identity: str
    known_issues_registry_public: bool | None
    registration_required_before_research: bool | None
    credentials_required_before_research: bool | None
    local_fork_allowed: bool | None
    poc_required: bool | None
    kyc_required_for_payout: bool | None
    researcher_country_eligibility: str
    registration_required_for_submission: bool | None
    argentina_payout_route_verified: bool | None
    payout_asset: str
    payout_network: str
    stablecoin_payout_for_all_tiers: bool
    payout_notes: str
    reward_bands: tuple[RewardBand, ...]
    coverage_notes: tuple[str, ...]

    @property
    def best_fixed_reward_usd(self) -> int:
        """Highest published flat reward; variable reward floors do not count."""
        return max((band.minimum_usd for band in self.reward_bands if band.fixed), default=0)

    @property
    def highest_published_floor_usd(self) -> int:
        return max((band.minimum_usd for band in self.reward_bands), default=0)

    @property
    def stablecoin_payout(self) -> bool:
        return self.payout_asset.upper() in _STABLECOINS and self.stablecoin_payout_for_all_tiers

    def reward_band(self, severity: str) -> RewardBand | None:
        severity = severity.lower()
        return next((band for band in self.reward_bands if band.severity == severity), None)


@dataclass(frozen=True)
class ResearchReadiness:
    """Fail-closed result for research automation prerequisites."""

    program_id: str
    status: str
    blockers: tuple[str, ...]
    limitations: tuple[str, ...]

    @property
    def can_start_autonomous_research(self) -> bool:
        return self.status == "research_ready"

    @property
    def can_start_component_limited_research(self) -> bool:
        return self.status in {"research_ready", "research_partial"}


@dataclass(frozen=True)
class EvidenceArtifact:
    """Reference to a preserved research artifact.

    A valid SHA-256 and metadata establish structural integrity only. They do not
    prove that the artifact is truthful or that its claims are independently valid.
    """

    kind: str
    artifact_id: str
    sha256: str
    origin: str
    captured_at: str
    run_id: str = ""
    exit_code: int | None = None


_REQUIRED_REPORT_ARTIFACTS = {
    "scope_snapshot",
    "source_snapshot",
    "deployment_source_match",
    "local_poc_test",
    "impact_trace",
    "known_issues_review",
    "severity_analysis",
    "reproduction_bundle",
}


@dataclass(frozen=True)
class ReportPackageCheck:
    """Structural checklist for a package awaiting human review."""

    program_id: str
    missing_artifacts: tuple[str, ...]
    invalid_artifacts: tuple[str, ...]

    @property
    def structurally_complete(self) -> bool:
        return not self.missing_artifacts and not self.invalid_artifacts


def _parse_profile(raw: dict[str, Any]) -> BountyProgramProfile:
    source_repositories = tuple(
        SourceRepository(
            url=str(item.get("url", "")),
            public=item.get("public"),
            last_observed_updated_at=item.get("last_observed_updated_at"),
            notes=str(item.get("notes", "")),
        )
        for item in raw.get("source_repositories", [])
    )
    reward_bands = tuple(
        RewardBand(
            severity=str(severity).lower(),
            minimum_usd=int(values["minimum_usd"]),
            maximum_usd=int(values["maximum_usd"]),
            fixed=bool(values["fixed"]),
            basis=str(values.get("basis", "")),
        )
        for severity, values in raw.get("reward_bands", {}).items()
    )
    source_access = str(raw.get("source_access", "unknown")).lower()
    if source_access not in _VALID_SOURCE_ACCESS:
        raise ValueError(f"Invalid source_access for {raw.get('program_id')}: {source_access}")

    source_identity = str(raw.get("source_deployment_identity", "unknown")).lower()
    if source_identity not in _VALID_SOURCE_IDENTITY:
        raise ValueError(f"Invalid source_deployment_identity for {raw.get('program_id')}: {source_identity}")

    program = BountyProgramProfile(
        program_id=str(raw["program_id"]),
        name=str(raw["name"]),
        platform=str(raw["platform"]),
        program_url=str(raw["program_url"]),
        scope_url=str(raw["scope_url"]),
        program_last_updated=raw.get("program_last_updated"),
        scope_public=raw.get("scope_public"),
        source_access=source_access,
        source_coverage=str(raw.get("source_coverage", "unknown")),
        source_repositories=source_repositories,
        private_dependency_detected=raw.get("private_dependency_detected"),
        buildable_without_credentials=raw.get("buildable_without_credentials"),
        source_deployment_identity=source_identity,
        known_issues_registry_public=raw.get("known_issues_registry_public"),
        registration_required_before_research=raw.get("registration_required_before_research"),
        credentials_required_before_research=raw.get("credentials_required_before_research"),
        local_fork_allowed=raw.get("local_fork_allowed"),
        poc_required=raw.get("poc_required"),
        kyc_required_for_payout=raw.get("kyc_required_for_payout"),
        researcher_country_eligibility=str(raw.get("researcher_country_eligibility", "unknown")),
        registration_required_for_submission=raw.get("registration_required_for_submission"),
        argentina_payout_route_verified=raw.get("argentina_payout_route_verified"),
        payout_asset=str(raw.get("payout_asset", "UNKNOWN")),
        payout_network=str(raw.get("payout_network", "UNKNOWN")),
        stablecoin_payout_for_all_tiers=bool(raw.get("stablecoin_payout_for_all_tiers", False)),
        payout_notes=str(raw.get("payout_notes", "")),
        reward_bands=reward_bands,
        coverage_notes=tuple(str(note) for note in raw.get("coverage_notes", [])),
    )
    for band in program.reward_bands:
        if band.minimum_usd < 0 or band.maximum_usd < band.minimum_usd:
            raise ValueError(f"Invalid reward range for {program.program_id}/{band.severity}")
    return program


def load_program_catalog(path: Path | None = None) -> tuple[BountyProgramProfile, ...]:
    """Load the maintained candidate catalog without performing network requests."""
    catalog_path = path or (
        Path(__file__).resolve().parents[2] / "data" / "bounty_programs" / "autonomous_candidates.json"
    )
    payload = json.loads(catalog_path.read_text(encoding="utf-8"))
    if payload.get("schema_version") != 1:
        raise ValueError("Unsupported autonomous bounty catalog schema_version")
    programs = tuple(_parse_profile(item) for item in payload.get("programs", []))
    ids = [program.program_id for program in programs]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate program_id in autonomous bounty catalog")
    return programs


def assess_research_readiness(program: BountyProgramProfile) -> ResearchReadiness:
    """Determine whether OWNEX can begin research without user-side setup.

    Unknown prerequisites fail closed. Partial source coverage is allowed only as
    a clearly labelled component-limited research path, never as full coverage.
    """
    blockers: list[str] = []
    limitations: list[str] = []

    if program.scope_public is not True:
        blockers.append("public_scope_not_verified")

    if program.source_access in {"private", "unknown"}:
        blockers.append(f"source_access_{program.source_access}")
    elif program.source_access == "partial":
        limitations.append("source_access_partial")

    if program.registration_required_before_research is not False:
        blockers.append("registration_requirement_not_proven_absent")
    if program.credentials_required_before_research is not False:
        blockers.append("credentials_requirement_not_proven_absent")
    if program.local_fork_allowed is not True:
        blockers.append("local_fork_permission_not_verified")

    if program.private_dependency_detected is True:
        limitations.append("private_dependency_limits_complete_coverage")
    elif program.private_dependency_detected is None:
        limitations.append("private_dependency_status_unknown")

    if program.buildable_without_credentials is not True:
        limitations.append("credential_free_build_not_verified")

    if program.source_coverage not in {"public_repository", "complete"}:
        limitations.append("complete_source_coverage_not_verified")

    if blockers:
        status = "blocked"
    elif limitations:
        status = "research_partial"
    else:
        status = "research_ready"

    return ResearchReadiness(
        program_id=program.program_id,
        status=status,
        blockers=tuple(blockers),
        limitations=tuple(limitations),
    )


def rank_programs(programs: tuple[BountyProgramProfile, ...] | list[BountyProgramProfile]) -> list[BountyProgramProfile]:
    """Rank candidates by autonomy first, then payout reliability and fixed floors.

    A headline maximum is deliberately not used as the primary ranking signal.
    """
    readiness_order = {
        "research_ready": 0,
        "research_partial": 1,
        "blocked": 2,
    }

    def key(program: BountyProgramProfile) -> tuple[int, int, int, int, int]:
        readiness = assess_research_readiness(program)
        return (
            readiness_order[readiness.status],
            0 if program.source_access == "public" else 1,
            0 if program.stablecoin_payout else 1,
            0 if program.kyc_required_for_payout is False else 1,
            -program.best_fixed_reward_usd,
        )

    return sorted(programs, key=key)


def program_report_preflight_blockers(program: BountyProgramProfile) -> tuple[str, ...]:
    """Return program-level blockers; this is not a vulnerability report verdict."""
    blockers: list[str] = []
    readiness = assess_research_readiness(program)

    if readiness.status != "research_ready":
        blockers.append(f"research_readiness_{readiness.status}")
    if program.source_deployment_identity != "verified":
        blockers.append("source_to_deployment_identity_not_verified")
    if program.known_issues_registry_public is not True:
        blockers.append("known_issues_registry_not_public_or_verified")
    if program.poc_required is not True:
        blockers.append("runnable_poc_requirement_not_verified")
    return tuple(blockers)



def post_report_manual_checks(program: BountyProgramProfile) -> tuple[str, ...]:
    """Return only the human steps that may remain after autonomous research."""
    checks: list[str] = []

    if program.registration_required_for_submission is True:
        checks.append("create_submission_account")
    elif program.registration_required_for_submission is None:
        checks.append("verify_submission_registration_requirement")

    if program.researcher_country_eligibility != "eligible":
        checks.append("verify_researcher_country_eligibility_for_argentina")

    if program.argentina_payout_route_verified is not True:
        checks.append("verify_payout_route_usable_from_argentina")

    if program.kyc_required_for_payout is True:
        checks.append("complete_payout_kyc_after_report_review")
    elif program.kyc_required_for_payout is None:
        checks.append("verify_payout_kyc_requirement")

    return tuple(checks)


def check_report_package(
    program: BountyProgramProfile,
    artifacts: tuple[EvidenceArtifact, ...] | list[EvidenceArtifact],
) -> ReportPackageCheck:
    """Check that a draft package contains the required, hash-addressed artifacts.

    This is only a structural completeness check. A human or a trusted verifier
    must still inspect the evidence contents, provenance, scope, impact and claims.
    """
    valid_kinds: set[str] = set()
    invalid_artifacts: list[str] = []

    for artifact in artifacts:
        valid = (
            bool(artifact.artifact_id)
            and bool(artifact.origin)
            and bool(_SHA256_RE.fullmatch(artifact.sha256))
            and bool(artifact.captured_at)
        )
        if artifact.kind == "local_poc_test":
            valid = valid and bool(artifact.run_id) and artifact.exit_code == 0
        if valid:
            valid_kinds.add(artifact.kind)
        else:
            invalid_artifacts.append(artifact.artifact_id or artifact.kind or "unnamed_artifact")

    return ReportPackageCheck(
        program_id=program.program_id,
        missing_artifacts=tuple(sorted(_REQUIRED_REPORT_ARTIFACTS - valid_kinds)),
        invalid_artifacts=tuple(sorted(invalid_artifacts)),
    )
