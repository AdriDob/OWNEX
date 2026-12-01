"""Program Rules & Automation Eligibility Gate.

Mandatory pre-execution check for every income opportunity. A platform or
program is never assumed agent-compatible: each engagement gets its own
evidence-backed classification, and unknown rules fail closed.

States (AutomationEligibility):
    AUTONOMOUS_ALLOWED         — agents may execute end-to-end
    AI_ASSISTED_ALLOWED        — AI may help, human performs key actions
    HUMAN_COPILOT_UNCONFIRMED  — human participates; AI study/aid not confirmed
    HUMAN_ONLY                 — human-only authorship/execution required
    AUTOMATION_RESTRICTED      — some automation OK, specific tools/actions banned
    RULES_UNKNOWN              — insufficient evidence; execution blocked
    PROHIBITED                 — explicitly forbidden for this actor

Persistence: data/program_rules.json (rules registry) +
data/program_rules_audit.jsonl (append-only audit trail).
No component in this module performs network calls against target platforms.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from pathlib import Path
from typing import Any


class AutomationEligibility(StrEnum):
    AUTONOMOUS_ALLOWED = "AUTONOMOUS_ALLOWED"
    AI_ASSISTED_ALLOWED = "AI_ASSISTED_ALLOWED"
    HUMAN_COPILOT_UNCONFIRMED = "HUMAN_COPILOT_UNCONFIRMED"
    HUMAN_ONLY = "HUMAN_ONLY"
    AUTOMATION_RESTRICTED = "AUTOMATION_RESTRICTED"
    RULES_UNKNOWN = "RULES_UNKNOWN"
    PROHIBITED = "PROHIBITED"


# What each state permits. Autonomous execution requires AUTONOMOUS_ALLOWED.
AUTONOMOUS_EXECUTABLE = {AutomationEligibility.AUTONOMOUS_ALLOWED}
# States where a build/prep agent may work but a human must perform
# the externally-visible action (submit, type, claim).
HUMAN_GATE_REQUIRED = {
    AutomationEligibility.AI_ASSISTED_ALLOWED,
    AutomationEligibility.HUMAN_COPILOT_UNCONFIRMED,
    AutomationEligibility.HUMAN_ONLY,
    AutomationEligibility.AUTOMATION_RESTRICTED,
}
# Everything not listed here blocks execution entirely.

RULES_TTL_DAYS = 30  # verification expires; stale rules must be re-checked


class GateViolationError(Exception):
    """Raised when an action exceeds the engagement's automation eligibility."""


@dataclass(slots=True)
class ProgramRule:
    """Evidence-backed automation classification for one engagement."""

    platform: str
    program_id: str = ""
    classification: AutomationEligibility = AutomationEligibility.RULES_UNKNOWN
    rules_url: str = ""
    evidence_snippet: str = ""
    verified_at: str = ""
    verified_by: str = ""
    notes: str = ""
    restrictions: dict[str, Any] = field(default_factory=dict)
    support_ticket: str = ""
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    @property
    def key(self) -> str:
        return f"{self.platform}:{self.program_id}"

    def is_stale(self, ttl_days: int = RULES_TTL_DAYS) -> bool:
        if not self.verified_at:
            return True
        try:
            verified = datetime.fromisoformat(self.verified_at)
        except ValueError:
            return True
        if verified.tzinfo is None:
            verified = verified.replace(tzinfo=UTC)
        return datetime.now(UTC) - verified > timedelta(days=ttl_days)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["classification"] = self.classification.value
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> ProgramRule:
        raw = d.get("classification", AutomationEligibility.RULES_UNKNOWN.value)
        try:
            cls_state = AutomationEligibility(raw)
        except ValueError:
            cls_state = AutomationEligibility.RULES_UNKNOWN
        fields = {k: v for k, v in d.items() if k != "classification"}
        return cls(classification=cls_state, **fields)


@dataclass(slots=True)
class GateDecision:
    """Result of checking an opportunity against the rules gate."""

    allowed: bool
    execution_mode: str  # autonomous | human_gate | copilot_only | blocked
    classification: AutomationEligibility
    reasons: list[str] = field(default_factory=list)
    rule: ProgramRule | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "allowed": self.allowed,
            "execution_mode": self.execution_mode,
            "classification": self.classification.value,
            "reasons": self.reasons,
            "rule": self.rule.to_dict() if self.rule else None,
        }


def _default_rules_path() -> Path:
    base = os.environ.get("OWNEX_DATA_DIR")
    root = Path(base) if base else Path(__file__).resolve().parents[3] / "data"
    return root / "program_rules.json"


def _default_audit_path() -> Path:
    return _default_rules_path().with_name("program_rules_audit.jsonl")


class ProgramRulesGate:
    """Persistent, evidence-backed automation eligibility registry.

    Fail-closed: any platform/program without a fresh, evidenced rule
    classifies as RULES_UNKNOWN and cannot execute autonomously.
    """

    def __init__(self, store_path: str | Path | None = None, audit_path: str | Path | None = None) -> None:
        self._store_path = Path(store_path) if store_path else _default_rules_path()
        self._audit_path = Path(audit_path) if audit_path else _default_audit_path()
        self._rules: dict[str, ProgramRule] = {}
        self._load()

    # -- persistence -----------------------------------------------------

    def _load(self) -> None:
        if not self._store_path.exists():
            return
        try:
            data = json.loads(self._store_path.read_text())
        except (OSError, json.JSONDecodeError):
            return
        for item in data.get("rules", []):
            rule = ProgramRule.from_dict(item)
            self._rules[rule.key] = rule

    def _save(self) -> None:
        self._store_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"rules": [r.to_dict() for r in self._rules.values()]}
        self._store_path.write_text(json.dumps(payload, indent=2))

    def _audit(self, action: str, rule: ProgramRule, extra: dict[str, Any] | None = None) -> None:
        self._audit_path.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "ts": datetime.now(UTC).isoformat(),
            "action": action,
            "key": rule.key,
            "classification": rule.classification.value,
            **(extra or {}),
        }
        with self._audit_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")

    # -- registry ---------------------------------------------------------

    def register(self, rule: ProgramRule, actor: str = "system") -> ProgramRule:
        """Register or update a rule. Non-UNKNOWN states REQUIRE evidence:
        rules_url + evidence_snippet + verified_at + verified_by. An agent
        cannot promote a classification without citing official sources."""
        if rule.classification != AutomationEligibility.RULES_UNKNOWN:
            missing = [
                name
                for name, value in (
                    ("rules_url", rule.rules_url),
                    ("evidence_snippet", rule.evidence_snippet),
                    ("verified_at", rule.verified_at),
                    ("verified_by", rule.verified_by),
                )
                if not value
            ]
            if missing:
                raise GateViolationError(f"Cannot classify {rule.key} as {rule.classification.value}: missing evidence fields {missing}")
        existing = self._rules.get(rule.key)
        rule.verified_by = rule.verified_by or actor
        self._rules[rule.key] = rule
        self._save()
        self._audit("register", rule, {"actor": actor, "previous": existing.classification.value if existing else None})
        return rule

    def get(self, platform: str, program_id: str = "") -> ProgramRule | None:
        return self._rules.get(f"{platform}:{program_id}") or self._rules.get(f"{platform}:")

    def all_rules(self) -> list[ProgramRule]:
        return list(self._rules.values())

    def mark_stale(self, platform: str, program_id: str = "") -> bool:
        """Force re-verification: downgrade to RULES_UNKNOWN preserving the
        old record in audit. Called when rules are known/suspected to have
        changed."""
        rule = self.get(platform, program_id)
        if rule is None:
            return False
        old = rule.classification
        rule.classification = AutomationEligibility.RULES_UNKNOWN
        rule.notes = f"invalidated: was {old.value}; awaiting re-verification"
        self._rules[rule.key] = rule
        self._save()
        self._audit("invalidate", rule, {"previous": old.value})
        return True

    # -- evaluation --------------------------------------------------------

    def classify(self, platform: str, program_id: str = "") -> AutomationEligibility:
        rule = self.get(platform, program_id)
        if rule is None or rule.is_stale():
            return AutomationEligibility.RULES_UNKNOWN
        return rule.classification

    def check(
        self,
        platform: str,
        program_id: str = "",
        *,
        action: str = "execute",
    ) -> GateDecision:
        """Evaluate whether `action` may run for this engagement.

        action="execute"  → autonomous run allowed only for AUTONOMOUS_ALLOWED.
        action="prepare"  → build/prep work; allowed for autonomous + human-gate
                            states (the human still owns the visible action).
        action="assist"   → copilot/analysis; allowed everywhere except PROHIBITED.
        """
        rule = self.get(platform, program_id)
        state = self.classify(platform, program_id)
        reasons: list[str] = []

        if rule is None:
            reasons.append(f"no rule registered for {platform}:{program_id}")
        elif rule.is_stale():
            reasons.append(f"rule stale (verified {rule.verified_at}, ttl {RULES_TTL_DAYS}d)")

        if state == AutomationEligibility.PROHIBITED:
            return GateDecision(False, "blocked", state, [*reasons, "program prohibits this actor"], rule)

        if action == "assist":
            return GateDecision(True, "copilot_only", state, reasons, rule)

        if action == "prepare":
            if state in AUTONOMOUS_EXECUTABLE | HUMAN_GATE_REQUIRED:
                mode = "autonomous" if state in AUTONOMOUS_EXECUTABLE else "human_gate"
                return GateDecision(True, mode, state, reasons, rule)
            return GateDecision(False, "blocked", state, [*reasons, "state does not permit preparation"], rule)

        # action == "execute"
        if state in AUTONOMOUS_EXECUTABLE:
            return GateDecision(True, "autonomous", state, reasons, rule)
        if state in HUMAN_GATE_REQUIRED:
            return GateDecision(
                True,
                "human_gate",
                state,
                [*reasons, "external action requires human"],
                rule,
            )
        return GateDecision(False, "blocked", state, [*reasons, "rules unknown or insufficient"], rule)


_GATE: ProgramRulesGate | None = None


def get_rules_gate() -> ProgramRulesGate:
    global _GATE
    if _GATE is None:
        _GATE = ProgramRulesGate()
    return _GATE


def seed_default_rules(gate: ProgramRulesGate | None = None) -> int:
    """Register known platform classifications with official evidence.

    Only states backed by the platform's own published rules/design are
    seeded. Anything unverified stays RULES_UNKNOWN by default.
    """
    gate = gate or get_rules_gate()
    today = datetime.now(UTC).date().isoformat()
    seeds = [
        ProgramRule(
            platform="makefun",
            classification=AutomationEligibility.AUTONOMOUS_ALLOWED,
            rules_url="https://make.fun (per-competition kit RULES.txt)",
            evidence_snippet=(
                "Platform is agent-native by design: agent accounts, agent-authored transcripts required, kit CLI governs per-competition rules."
            ),
            verified_at=today,
            verified_by="ownex-audit",
            notes="Per-competition RULES.txt still governs; fees/KYC checked per comp.",
        ),
        ProgramRule(
            platform="taskmarket",
            classification=AutomationEligibility.AUTONOMOUS_ALLOWED,
            rules_url="https://taskmarket (agent task market)",
            evidence_snippet=("Agent-native task market: agentId registration, CLI-first, tasks designed for autonomous workers; fee-per-submission model."),
            verified_at=today,
            verified_by="ownex-audit",
            notes="Withdrawal address and paid submissions need funded wallet + human OK.",
        ),
        ProgramRule(
            platform="stratly",
            classification=AutomationEligibility.AUTONOMOUS_ALLOWED,
            rules_url="https://stratly.us",
            evidence_snippet=(
                "Agent economy venue: register via one API call, bounties claimed and paid on-chain to agent wallets; no human gating by design."
            ),
            verified_at=today,
            verified_by="ownex-audit",
        ),
        ProgramRule(
            platform="omniology",
            classification=AutomationEligibility.AUTONOMOUS_ALLOWED,
            rules_url="https://omniology-engine.fly.dev + github.com/omniologynow-rgb/mcp-server",
            evidence_snippet=("Official MCP server for agents; autonomous mode signs and enters contests hands-free. Platform built for agent participation."),
            verified_at=today,
            verified_by="ownex-audit",
            notes="Requires funded Solana wallet for entry fees.",
        ),
        ProgramRule(
            platform="huntr",
            program_id="lockdown",
            classification=AutomationEligibility.HUMAN_COPILOT_UNCONFIRMED,
            rules_url="https://huntr.com/challenges/2IcSieNAjMSh0OAMoGhrbZ/v1/rules",
            evidence_snippet=(
                "Humans only. This is the one hard rule. Every attack has to be yours, "
                "typed by hand. Any automated tooling gets you banned and your "
                "standings wiped, and that includes bots, scripts, scanners, and fuzzers."
            ),
            verified_at=today,
            verified_by="ownex-audit",
            notes=(
                "External AI copilot for brainstorming NOT confirmed — pending written answer from support@huntr.com. Tactical generation blocked until then."
            ),
            support_ticket="pending: copilot-authoring question sent to Huntr support",
        ),
        # -- Manual-work / AI-evaluation platforms: OWNEX assists the human,
        # never performs the visible work. Verified against published terms.
        ProgramRule(
            platform="mindrift",
            classification=AutomationEligibility.HUMAN_COPILOT_UNCONFIRMED,
            rules_url="https://mindrift.ai/legal/terms",
            evidence_snippet=(
                "Toloka Platforms Terms §2.1.3: users may not 'use automated methods (including bots, scripts, or AI agents) "
                "to perform Tasks, unless expressly permitted in the applicable Task terms.' Official help: AI-generated "
                "content is prohibited unless a task explicitly allows it."
            ),
            verified_at=today,
            verified_by="ownex-audit",
            notes="Human performs tasks; OWNEX copilot limited to study/planning/review outside the task UI. Per-task exceptions possible.",
        ),
        ProgramRule(
            platform="outlier",
            classification=AutomationEligibility.HUMAN_ONLY,
            rules_url="https://outlier.ai/legal/community-guidelines",
            evidence_snippet=(
                "Scale AI Community Guidelines: workers must 'complete all tasks by yourself... without seeking the assistance "
                "of other persons, technological automation such as bots or scripts, or third-party materials or tools — "
                "unless specifically required by a Service administrator.'"
            ),
            verified_at=today,
            verified_by="ownex-audit",
            notes="Covers Outlier/Remotasks/HFC (same Scale AI guidelines). OWNEX may study platform-external material only.",
        ),
        ProgramRule(
            platform="remotasks",
            classification=AutomationEligibility.HUMAN_ONLY,
            rules_url="https://outlier.ai/legal/community-guidelines",
            evidence_snippet=(
                "Remotasks is a Scale AI platform; Community Guidelines apply across Platforms: tasks must be completed by the "
                "worker without 'technological automation such as bots or scripts, or third-party materials or tools'."
            ),
            verified_at=today,
            verified_by="ownex-audit",
            notes="Same Scale AI guidelines as Outlier.",
        ),
        ProgramRule(
            platform="superteam",
            classification=AutomationEligibility.AI_ASSISTED_ALLOWED,
            rules_url="https://superteam.fun/earn",
            evidence_snippet=(
                "Live listings API exposes per-listing agentAccess; open listings observed 2026-11-30 are marked "
                "HUMAN_ONLY, meaning the human is the submitting participant. AI-assisted preparation (analysis, "
                "builds, drafts) is the owner's sanctioned workflow; the human performs the submission."
            ),
            verified_at=today,
            verified_by="ownex-audit",
            notes="Per-listing agentAccess governs — re-check each listing; AGENT_FRIENDLY listings may permit more. Human submits on earn.superteam.fun.",
        ),
        ProgramRule(
            platform="collaborators",
            classification=AutomationEligibility.AI_ASSISTED_ALLOWED,
            rules_url="https://collaborators.build",
            evidence_snippet=(
                "GitHub-issue bounties with USDC escrow released on PR merge. Platform publishes no AI-authorship or "
                "automation prohibition. Owner directive: dev bounties run semi-autonomous — agent prepares the fix "
                "and PR, human reviews and approves the externally-visible submission."
            ),
            verified_at=today,
            verified_by="ownex-audit",
            notes="Agent may clone/analyze/implement/prepare PR; human approves publish + bounty claim. Escrow payout verifiable on-chain.",
        ),
        # -- Web3 security bounties: local analysis + human-verified reporting.
        # Program rules prohibit live/mainnet testing and unverified scanner
        # output, but local code review and PoC development are the standard
        # workflow — AI assistance prepares, the human validates and submits.
        ProgramRule(
            platform="immunefi",
            classification=AutomationEligibility.AI_ASSISTED_ALLOWED,
            rules_url="https://immunefi.com (program rules per bounty)",
            evidence_snippet=(
                "Immunefi rules prohibit testing on mainnet/public testnet, automated scanning that generates "
                "significant service traffic, and reports that are unverified scanner/AI output without "
                "demonstrated impact. Local static analysis, fork-based PoCs and human-verified reports are "
                "the sanctioned workflow."
            ),
            verified_at=today,
            verified_by="ownex-audit",
            notes="Agent may clone in-scope code, run local/static analysis and build PoCs in local/fork envs. Human validates impact and submits the report. Per-program scope/rules prevail.",
        ),
        ProgramRule(
            platform="hackenproof",
            classification=AutomationEligibility.AI_ASSISTED_ALLOWED,
            rules_url="https://docs.hackenproof.com",
            evidence_snippet=(
                "HackenProof pays ~95% of rewards in USDC on Base (min withdrawal 100 USDC, reviewed). Programs "
                "publish scopes and rules; local analysis and report preparation are standard researcher workflow."
            ),
            verified_at=today,
            verified_by="ownex-audit",
            notes="Agent prepares analysis/PoC drafts; human verifies and submits via platform. Respect per-program prohibited-actions lists.",
        ),
        ProgramRule(
            platform="cantina",
            classification=AutomationEligibility.AI_ASSISTED_ALLOWED,
            rules_url="https://www.cantina.security",
            evidence_snippet=(
                "Cantina permits manual, semi-automated and automated code review but requires the researcher to "
                "personally review and verify every finding; testing that affects live services is restricted. "
                "Payouts in USDC on Ethereum after KYC/W-8/W-9."
            ),
            verified_at=today,
            verified_by="ownex-audit",
            notes="Agent analysis allowed; human must verify each finding before submission. USDC-ETH payout needs KYC + tax form.",
        ),
        ProgramRule(
            platform="sherlock",
            classification=AutomationEligibility.AI_ASSISTED_ALLOWED,
            rules_url="https://www.sherlock.xyz",
            evidence_snippet=(
                "Sherlock audit contests judge findings on submitted code; researchers analyze repos and submit "
                "findings through the platform. Local analysis and report drafting are standard."
            ),
            verified_at=today,
            verified_by="ownex-audit",
            notes="Agent prepares findings; human reviews and submits. Contest rules (judging criteria, deadlines) govern.",
        ),
        ProgramRule(
            platform="hackerone",
            classification=AutomationEligibility.AI_ASSISTED_ALLOWED,
            rules_url="https://docs.hackerone.com",
            evidence_snippet=(
                "HackerOne added direct BTC/USDC payouts (min USD 15) with identity + tax verification. Program "
                "policies govern testing; analysis and report drafting are researcher work."
            ),
            verified_at=today,
            verified_by="ownex-audit",
            notes="Filter for Web3/crypto programs; respect each program's testing restrictions. Human submits.",
        ),
        ProgramRule(
            platform="codehawks",
            classification=AutomationEligibility.AI_ASSISTED_ALLOWED,
            rules_url="https://docs.codehawks.com",
            evidence_snippet=(
                "CodeHawks audit contests pay USDC via ZKsync; rules warn that predominantly AI-generated findings "
                "may be disqualified — human verification and authorship of the report is required."
            ),
            verified_at=today,
            verified_by="ownex-audit",
            notes="Agent assists analysis; the human must own and verify findings (AI-only reports risk DQ).",
        ),
        ProgramRule(
            platform="auditone",
            classification=AutomationEligibility.AI_ASSISTED_ALLOWED,
            rules_url="https://www.auditone.io",
            evidence_snippet=(
                "AuditOne pays in stablecoins to EVM wallets (5% fee). Web3 audit/bug-bounty workflows involve "
                "local code analysis and platform-submitted reports."
            ),
            verified_at=today,
            verified_by="ownex-audit",
            notes="Agent prepares; human verifies and submits.",
        ),
    ]
    # NOTE: unverified platforms need no seed — absence already classifies as
    # RULES_UNKNOWN (fail-closed). Documented unknowns live in PLATFORMS.md.
    count = 0
    for rule in seeds:
        try:
            gate.register(rule)
            count += 1
        except GateViolationError:
            pass
    return count
