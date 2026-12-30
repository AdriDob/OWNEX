"""Task classifier + autonomy planner for live opportunities.

Semi-automatic cycle contract: OWNEX selects opportunities that can be
executed end-to-end with internal verification (clone repo, run tests,
static analysis), generates a detailed execution plan, and the human only
validates the deliverable and submits it on the platform.

Honesty rules:
- ``reward_basis`` distinguishes a concrete per-task amount from a
  program-level maximum payout. A $10k program max is NOT a $10k task.
- ``autonomy_score`` never assumes account creation, KYC, or live-target
  testing the user must perform; those become explicit human touchpoints.
- ``out_of_scope`` kinds (sponsorships, freelance contracts, employment)
  are excluded from the autonomous queue per the Income Engine rule:
  registration platforms + rewarded programming/security tasks only.
"""

from __future__ import annotations

import re
from typing import Any

# Platforms whose fetchers emit per-task rewards (issue/PR/contest bounty).
_TASK_REWARD_PLATFORMS = {
    "algora",
    "opire",
    "issuehunt",
    "github_bounties",
    "github",
    "onlydust",
    "superteam",
    "ethglobal",
    "codeforai",
    "makefun",
    "taskmarket",
    "agent_hansa",
    "agentics",
    "polar",
}

# Bug bounty / VDP platforms: fetchers emit PROGRAM listings whose reward
# is the program's maximum payout, not a concrete task amount.
_PROGRAM_LISTING_PLATFORMS = {
    "hackerone",
    "bugcrowd",
    "intigriti",
    "yeswehack",
    "immunefi",
    "synack",
}

# Audit/contest platforms: a concrete contest with downloadable scope and
# prize pool — executable via static analysis, submission needs an account.
_CONTEST_PLATFORMS = {
    "cantina",
    "sherlock",
    "code4rena",
    "codehawks",
}

# Paid AI-evaluation tasks are supported by the income engine, but still
# require a human platform account and any platform assessments.
_AI_EVALUATION_PLATFORMS = {"outlier", "mindrift", "remotasks"}

# Out of scope per Income Engine rule: sponsorships, freelance contracts,
# employment — not task-reward platforms.
_OUT_OF_SCOPE_PLATFORMS = {
    "github_sponsors",
    "opencollective",
    "opencollective_projects",
    "freelancer",
    "upwork",
    "other",
}

_GITHUB_URL_RE = re.compile(r"github\.com/[^/]+/[^/]+/(issues|pull)/\d+", re.I)
_GITHUB_REPO_RE = re.compile(r"github\.com/([^/]+/[^/#?]+)", re.I)

_AUTONOMOUS_MIN_SCORE = 0.45


def classify(opp: Any) -> dict[str, Any]:
    """Classify a LiveOpportunity (or dict) into kind + autonomy metadata.

    Returns a dict with ``kind``, ``reward_basis``, ``autonomy_score``,
    ``autonomy_blockers`` and ``executable_locally``. Never mutates ``opp``.
    """
    get = opp.get if isinstance(opp, dict) else lambda k, d=None: getattr(opp, k, d)
    platform = str(get("platform") or "").lower()
    adapter = str(get("adapter") or "").lower()
    category = str(get("category") or "").lower()
    url = str(get("url") or "")
    reward = get("reward") or 0.0

    github_task = bool(_GITHUB_URL_RE.search(url))
    github_repo = bool(_GITHUB_REPO_RE.search(url))

    if platform in _OUT_OF_SCOPE_PLATFORMS or adapter in _OUT_OF_SCOPE_PLATFORMS:
        kind = "out_of_scope"
    elif platform in _CONTEST_PLATFORMS or category in ("challenge", "web3") and platform in _CONTEST_PLATFORMS:
        kind = "audit_contest"
    elif platform in _PROGRAM_LISTING_PLATFORMS or category in ("bug_bounty", "security_research"):
        kind = "security_program"
    elif platform in _AI_EVALUATION_PLATFORMS or category == "ai_evaluation":
        kind = "ai_evaluation_task"
    elif platform in _TASK_REWARD_PLATFORMS or github_task:
        kind = "oss_issue_bounty"
    else:
        kind = "unknown"

    if kind == "out_of_scope":
        reward_basis = "not_task_reward"
    elif kind == "security_program":
        reward_basis = "program_max_payout"
    elif kind == "audit_contest" and (reward or 0) > 0:
        reward_basis = "contest_prize_pool"
    elif kind in ("oss_issue_bounty", "ai_evaluation_task") and (reward or 0) > 0:
        reward_basis = "task_amount"
    else:
        reward_basis = "unknown"

    score, blockers = _autonomy_score(kind, platform, adapter, github_task, github_repo, url)
    queue_category = _queue_category(kind, platform, adapter, score, blockers)
    return {
        "kind": kind,
        # V3 vocabulary: a program listing is never a concrete reward task.
        "reward_class": {
            "oss_issue_bounty": "SPECIFIC_REWARD_TASK",
            "audit_contest": "CONTEST",
            "ai_evaluation_task": "SPECIFIC_REWARD_TASK",
            "security_program": "PROGRAM_LISTING",
            "out_of_scope": "NOT_A_REWARD",
        }.get(kind, "UNKNOWN"),
        "reward_basis": reward_basis,
        "autonomy_score": score,
        "autonomy_blockers": blockers,
        "queue_category": queue_category,
        "onboarding_required": queue_category == "HUMAN_ONBOARDING_REQUIRED",
        "executable_locally": kind in ("oss_issue_bounty", "audit_contest") and (github_repo or kind == "audit_contest"),
        "in_scope": kind != "out_of_scope",
    }


# Platforms whose submission flow needs a NEW account/registration the
# system cannot create (V3 §0.3/§3.3): excluded from the autonomous queue.
_ONBOARDING_GATED = {"taskmarket", "agent_hansa", "agentics", "synack"}


def _queue_category(
    kind: str,
    platform: str,
    adapter: str,
    score: float,
    blockers: list[str],
) -> str:
    """Map classification onto the V3 queue categories (§3.3)."""
    if kind == "out_of_scope":
        return "INELIGIBLE"
    if kind == "ai_evaluation_task" or platform in _AI_EVALUATION_PLATFORMS or adapter in _AI_EVALUATION_PLATFORMS:
        return "HUMAN_ONBOARDING_REQUIRED"
    if platform in _ONBOARDING_GATED or adapter in _ONBOARDING_GATED or "invite_only" in blockers:
        return "HUMAN_ONBOARDING_REQUIRED"
    if kind == "security_program":
        return "NEEDS_EXTERNAL_ACCESS"  # live-target testing + researcher account
    if kind == "unknown":
        return "UNKNOWN"
    if score >= _AUTONOMOUS_MIN_SCORE:
        return "AUTONOMOUS_READY"
    if score >= 0.25:
        return "READY_FOR_AGENT"
    return "LOW_HUMAN_INTERVENTION" if score > 0 else "BLOCKED"


def _autonomy_score(
    kind: str,
    platform: str,
    adapter: str,
    github_task: bool,
    github_repo: bool,
    url: str,
) -> tuple[float, list[str]]:
    """Score 0..1: can OWNEX execute this end-to-end with internal tests?

    High score = cloneable repo or contest scope + runnable verification.
    Live-target security testing and credential-gated platforms score low:
    they need accounts/credentials the user must supply.
    """
    if kind == "out_of_scope":
        return 0.0, ["out_of_scope_category"]

    score = 0.0
    blockers: list[str] = []

    if kind == "oss_issue_bounty":
        score += 0.45 if github_task else 0.30
        if github_repo:
            score += 0.15
        else:
            blockers.append("no_repo_url")
        score += 0.10  # task-level reward, per-issue scope
    elif kind == "audit_contest":
        score += 0.35  # downloadable contest repo + static analysis
        score += 0.10
        blockers.append("requires_security_expertise")
    elif kind == "security_program":
        score += 0.10  # recon possible, but needs live-target testing + account
        blockers.extend(["live_target_testing", "platform_account_required"])
    elif kind == "ai_evaluation_task":
        score += 0.10  # platform assessment/account work remains human-owned
        blockers.extend(["platform_account_required", "task_assessment_required"])
    elif kind == "unknown":
        score += 0.05
        blockers.append("unclassified_source")

    if platform in ("taskmarket", "agent_hansa", "agentics") or adapter in (
        "taskmarket",
        "agent_hansa",
        "agentics",
    ):
        score -= 0.15
        blockers.append("platform_registration_required")

    # Credential-gated fetchers mean account-level data we don't have.
    if platform == "synack":
        score = 0.0
        blockers.append("invite_only")

    return round(max(0.0, min(1.0, score)), 3), blockers


def is_autonomous(meta: dict[str, Any]) -> bool:
    """True only for AUTONOMOUS_READY items (V3 §3.3).

    HUMAN_ONBOARDING_REQUIRED, NEEDS_EXTERNAL_ACCESS and INELIGIBLE items
    never enter the autonomous queue.
    """
    return meta.get("queue_category") == "AUTONOMOUS_READY"


def build_plan(opp: Any, meta: dict[str, Any] | None = None) -> dict[str, Any]:
    """Detailed execution plan for one opportunity.

    OWNEX executes every step up to ``human_validation``; the human only
    reviews the deliverable and submits it on the platform.
    """
    meta = meta or classify(opp)
    get = opp.get if isinstance(opp, dict) else lambda k, d=None: getattr(opp, k, d)
    kind = meta["kind"]
    url = str(get("url") or "")
    title = str(get("title") or get("name") or "")

    steps: list[dict[str, Any]] = []
    if kind == "oss_issue_bounty":
        steps = [
            {"step": "fetch_issue", "owner": "ownex", "detail": "GET GitHub issue/PR via API; extract requirements, labels, bounty hint"},
            {"step": "clone_repo", "owner": "ownex", "detail": "Shallow clone into isolated workspace"},
            {"step": "analyze_repo", "owner": "ownex", "detail": "RepoAnalyzer: language, package manager, test/build commands, frameworks"},
            {"step": "implement", "owner": "ownex", "detail": "Minimal fix/feature per issue spec; AI-assisted coding allowed by platform rules"},
            {"step": "verify", "owner": "ownex", "detail": "Run repo test suite + lint; capture TEST_RESULTS.md evidence"},
            {"step": "draft_delivery", "owner": "ownex", "detail": "PR with conventional commits + ISSUE.md evidence pack"},
            {"step": "human_validation", "owner": "human", "detail": "Review diff + test evidence; approve or request changes"},
            {"step": "submit", "owner": "human", "detail": "Open PR / comment on issue via user's GitHub account"},
            {"step": "track", "owner": "ownex", "detail": "Watch for acceptance; PaymentTrail PENDING→…→PAID_VERIFIED on payout evidence"},
        ]
    elif kind == "audit_contest":
        steps = [
            {"step": "fetch_scope", "owner": "ownex", "detail": "Download contest repo + rules; extract in-scope contracts and prize pool"},
            {"step": "static_analysis", "owner": "ownex", "detail": "Slither/mythril-style review + manual invariant analysis of in-scope code"},
            {"step": "draft_findings", "owner": "ownex", "detail": "Structured findings report: severity, PoC, impact, recommendation"},
            {"step": "human_validation", "owner": "human", "detail": "Review findings for duplicates/quality before submission"},
            {"step": "submit", "owner": "human", "detail": "Submit on contest platform via user's account"},
            {"step": "track", "owner": "ownex", "detail": "Contest judging → payout; PaymentTrail to PAID_VERIFIED"},
        ]
    elif kind == "ai_evaluation_task":
        steps = [
            {"step": "verify_task_terms", "owner": "ownex", "detail": "Check task reward, eligibility, assessment requirements and payout terms"},
            {"step": "prepare_task_context", "owner": "ownex", "detail": "Prepare reference material and a quality checklist within the platform rules"},
            {"step": "human_platform_assessment", "owner": "human", "detail": "Complete any required platform assessment and task actions using the user's own account"},
            {"step": "human_submit", "owner": "human", "detail": "Submit completed work through the user's authorized platform session"},
            {"step": "track_payout", "owner": "ownex", "detail": "Record acceptance separately from payment and require external payout evidence"},
        ]
    elif kind == "security_program":
        steps = [
            {"step": "scope_review", "owner": "ownex", "detail": "Extract in-scope domains/assets and program rules"},
            {"step": "recon", "owner": "ownex", "detail": "Passive recon within authorized scope only"},
            {"step": "hypothesis", "owner": "ownex", "detail": "Rank testable hypotheses by payout likelihood"},
            {"step": "human_validation", "owner": "human", "detail": "Approve testing plan + confirm scope authorization"},
            {"step": "test_and_report", "owner": "human", "detail": "Active testing requires user's platform account + judgment"},
            {"step": "track", "owner": "ownex", "detail": "Triage → bounty → PaymentTrail"},
        ]
    else:
        steps = [
            {"step": "human_review", "owner": "human", "detail": "Unclassified source — manual assessment required"},
        ]

    return {
        "opportunity": title,
        "url": url,
        "kind": kind,
        "reward_basis": meta["reward_basis"],
        "autonomy_score": meta["autonomy_score"],
        "autonomy_blockers": meta["autonomy_blockers"],
        "steps": steps,
        "human_touchpoints": [s["step"] for s in steps if s["owner"] == "human"],
        "ownex_steps": [s["step"] for s in steps if s["owner"] == "ownex"],
    }


def classify_all(opps: list[Any]) -> list[dict[str, Any]]:
    """Classify a batch; returns records with ``meta`` + ``plan``."""
    out = []
    for opp in opps:
        meta = classify(opp)
        out.append({"opportunity": opp, "meta": meta, "plan": build_plan(opp, meta)})
    return out
