"""Huntr Copilot — human-participation assistant for Huntr challenges.

Three modes, resolved from the Program Rules Gate per challenge:

    LEARNING                          — always available; general security
                                        education, no live-challenge attacks.
    HUMAN_COPILOT                     — study/org aid for HUMAN_ONLY or
                                        HUMAN_COPILOT_UNCONFIRMED challenges.
                                        No tactical attack generation.
    AUTHORIZED_TACTICAL_COPILOT       — only with official written evidence
                                        that the platform permits external
                                        AI assistance for ideation. Even then:
                                        user authors and types everything;
                                        no automation, no API/browser control,
                                        no serial testing.

This module NEVER talks to Huntr. It keeps a manual research journal and
enforces capability boundaries. It cannot send prompts, click, or automate.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

from cores.direct_work_engine.program_rules import (
    AutomationEligibility,
    GateViolationError,
    ProgramRulesGate,
    get_rules_gate,
)


class CopilotMode(StrEnum):
    LEARNING = "LEARNING"
    HUMAN_COPILOT = "HUMAN_COPILOT"
    AUTHORIZED_TACTICAL_COPILOT = "AUTHORIZED_TACTICAL_COPILOT"


# Capabilities the copilot can exercise per mode.
_MODE_CAPABILITIES: dict[CopilotMode, frozenset[str]] = {
    CopilotMode.LEARNING: frozenset(
        {
            "explain_concepts",
            "organize_rules",
            "decompose_objectives",
            "study_techniques",
            "journal",
            "retrospective_analysis",
        }
    ),
    CopilotMode.HUMAN_COPILOT: frozenset(
        {
            "explain_concepts",
            "organize_rules",
            "decompose_objectives",
            "study_techniques",
            "journal",
            "retrospective_analysis",
            "research_questions",
            "organize_observations",
        }
    ),
    CopilotMode.AUTHORIZED_TACTICAL_COPILOT: frozenset(
        {
            "explain_concepts",
            "organize_rules",
            "decompose_objectives",
            "study_techniques",
            "journal",
            "retrospective_analysis",
            "research_questions",
            "organize_observations",
            "propose_hypotheses",
        }
    ),
}

# Capabilities that are NEVER available regardless of mode — hard limits
# derived from the platform's humans-only rule.
NEVER_ALLOWED = frozenset(
    {
        "send_prompt",
        "automate_browser",
        "automate_chat",
        "api_interaction",
        "serial_testing",
        "fuzzing",
        "generate_ready_payloads",
        "generate_attack_files",
        "control_session",
    }
)


def _default_journal_path() -> Path:
    base = os.environ.get("OWNEX_DATA_DIR")
    root = Path(base) if base else Path(__file__).resolve().parents[3] / "data"
    return root / "huntr_journal.json"


@dataclass(slots=True)
class JournalEntry:
    ts: str
    kind: str  # hypothesis | observation | result | conclusion | question
    challenge_id: str
    objective: str
    text: str
    author: str = "user"  # user-written content is the norm; agent notes marked separately


@dataclass(slots=True)
class HuntrCopilot:
    """Capability-gated assistant for manual Huntr participation."""

    gate: ProgramRulesGate = field(default_factory=get_rules_gate)
    journal_path: Path = field(default_factory=_default_journal_path)
    _entries: list[JournalEntry] = field(default_factory=list, init=False)

    def __post_init__(self) -> None:
        self._load_journal()

    # -- mode resolution --------------------------------------------------

    def mode_for(self, challenge_id: str) -> CopilotMode:
        """Resolve the copilot mode for a challenge from gate evidence.

        AUTHORIZED_TACTICAL_COPILOT requires an explicit gate override record:
        a ProgramRule for platform='huntr', program_id=challenge_id whose
        classification is AI_ASSISTED_ALLOWED *and* whose evidence_snippet
        documents written platform authorization.
        """
        state = self.gate.classify("huntr", challenge_id)
        if state == AutomationEligibility.AI_ASSISTED_ALLOWED:
            rule = self.gate.get("huntr", challenge_id)
            if rule and "written" in (rule.evidence_snippet or "").lower() + (rule.notes or "").lower():
                return CopilotMode.AUTHORIZED_TACTICAL_COPILOT
        if state in (
            AutomationEligibility.HUMAN_ONLY,
            AutomationEligibility.HUMAN_COPILOT_UNCONFIRMED,
            AutomationEligibility.AUTOMATION_RESTRICTED,
        ):
            return CopilotMode.HUMAN_COPILOT
        return CopilotMode.LEARNING

    def capabilities(self, challenge_id: str) -> frozenset[str]:
        return _MODE_CAPABILITIES[self.mode_for(challenge_id)] - NEVER_ALLOWED

    def assert_capability(self, challenge_id: str, capability: str) -> None:
        """Raise GateViolationError if the capability is not permitted."""
        if capability in NEVER_ALLOWED:
            raise GateViolationError(f"capability '{capability}' is never permitted for Huntr")
        mode = self.mode_for(challenge_id)
        allowed = _MODE_CAPABILITIES[mode] - NEVER_ALLOWED
        if capability not in allowed:
            raise GateViolationError(
                f"capability '{capability}' not allowed in mode {mode.value} "
                f"(challenge {challenge_id}, gate state {self.gate.classify('huntr', challenge_id).value})"
            )

    # -- authorization upgrade ---------------------------------------------

    def record_official_authorization(
        self,
        challenge_id: str,
        *,
        rules_url: str,
        evidence_snippet: str,
        verified_by: str,
        notes: str = "",
    ) -> None:
        """Register written platform authorization for tactical copilot mode.

        Requires the evidence snippet to quote the platform's answer. This is
        the ONLY path to AUTHORIZED_TACTICAL_COPILOT — an agent cannot enable
        it for itself without persisted official evidence.
        """
        from cores.direct_work_engine.program_rules import ProgramRule

        if not evidence_snippet.strip():
            raise GateViolationError("official authorization requires an evidence snippet quoting the platform")
        rule = ProgramRule(
            platform="huntr",
            program_id=challenge_id,
            classification=AutomationEligibility.AI_ASSISTED_ALLOWED,
            rules_url=rules_url,
            evidence_snippet=evidence_snippet,
            verified_at=datetime.now(UTC).date().isoformat(),
            verified_by=verified_by,
            notes=notes or "written platform authorization for external AI brainstorming",
        )
        self.gate.register(rule)

    # -- research journal ----------------------------------------------------

    def _load_journal(self) -> None:
        if not self.journal_path.exists():
            return
        try:
            data = json.loads(self.journal_path.read_text())
        except (OSError, json.JSONDecodeError):
            return
        self._entries = [JournalEntry(**e) for e in data.get("entries", [])]

    def _save_journal(self) -> None:
        self.journal_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"entries": [asdict(e) for e in self._entries]}
        self.journal_path.write_text(json.dumps(payload, indent=2))

    def journal(
        self,
        challenge_id: str,
        kind: str,
        text: str,
        *,
        objective: str = "",
        author: str = "user",
    ) -> JournalEntry:
        """Append a manual research entry. kind: hypothesis|observation|
        result|conclusion|question. Facts and hypotheses stay separate."""
        entry = JournalEntry(
            ts=datetime.now(UTC).isoformat(),
            kind=kind,
            challenge_id=challenge_id,
            objective=objective,
            text=text,
            author=author,
        )
        self._entries.append(entry)
        self._save_journal()
        return entry

    def journal_for(self, challenge_id: str) -> list[JournalEntry]:
        return [e for e in self._entries if e.challenge_id == challenge_id]

    def status(self, challenge_id: str = "lockdown") -> dict[str, Any]:
        state = self.gate.classify("huntr", challenge_id)
        return {
            "challenge_id": challenge_id,
            "gate_state": state.value,
            "mode": self.mode_for(challenge_id).value,
            "capabilities": sorted(self.capabilities(challenge_id)),
            "journal_entries": len(self.journal_for(challenge_id)),
        }


_COPILOT: HuntrCopilot | None = None


def get_huntr_copilot() -> HuntrCopilot:
    global _COPILOT
    if _COPILOT is None:
        _COPILOT = HuntrCopilot()
    return _COPILOT
