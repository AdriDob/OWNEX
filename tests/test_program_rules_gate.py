"""Tests for Program Rules Gate + Huntr Copilot (OWNEX V6.1 spec §7)."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest

from cores.direct_work_engine.huntr_copilot import CopilotMode, HuntrCopilot
from cores.direct_work_engine.program_rules import (
    AutomationEligibility,
    GateViolationError,
    ProgramRule,
    ProgramRulesGate,
    seed_default_rules,
)


def _gate(tmp_path) -> ProgramRulesGate:
    return ProgramRulesGate(store_path=tmp_path / "rules.json", audit_path=tmp_path / "audit.jsonl")


def _evidenced_rule(platform: str, state: AutomationEligibility, program_id: str = "") -> ProgramRule:
    return ProgramRule(
        platform=platform,
        program_id=program_id,
        classification=state,
        rules_url="https://example.com/rules",
        evidence_snippet="official rule text",
        verified_at=datetime.now(UTC).isoformat(),
        verified_by="tester",
    )


class TestFailClosed:
    def test_unknown_platform_blocks_autonomous(self, tmp_path):
        gate = _gate(tmp_path)
        d = gate.check("nonexistent-platform", action="execute")
        assert not d.allowed
        assert d.classification == AutomationEligibility.RULES_UNKNOWN

    def test_unknown_platform_allows_prepare_and_assist(self, tmp_path):
        gate = _gate(tmp_path)
        # prepare is allowed for discovery work; the human still owns the action
        assert gate.check("newplatform", action="prepare").allowed is False  # unknown → blocked
        assert gate.check("newplatform", action="assist").allowed is True

    def test_human_only_never_autonomous(self, tmp_path):
        gate = _gate(tmp_path)
        gate.register(_evidenced_rule("huntr", AutomationEligibility.HUMAN_ONLY, "ch1"))
        d = gate.check("huntr", "ch1", action="execute")
        assert d.execution_mode == "human_gate"
        assert d.allowed  # may prepare, but never autonomously executes
        assert "human" in " ".join(d.reasons).lower()

    def test_prohibited_blocks_everything(self, tmp_path):
        gate = _gate(tmp_path)
        gate.register(_evidenced_rule("evilcorp", AutomationEligibility.PROHIBITED))
        assert not gate.check("evilcorp", action="execute").allowed
        assert not gate.check("evilcorp", action="prepare").allowed
        assert not gate.check("evilcorp", action="assist").allowed


class TestEvidenceRequired:
    def test_classification_without_evidence_rejected(self, tmp_path):
        gate = _gate(tmp_path)
        with pytest.raises(GateViolationError):
            gate.register(
                ProgramRule(
                    platform="x",
                    classification=AutomationEligibility.AUTONOMOUS_ALLOWED,
                )
            )

    def test_agent_cannot_self_promote(self, tmp_path):
        """A rule registered by an agent actor still needs evidence fields —
        there is no code path that sets a classification without them."""
        gate = _gate(tmp_path)
        with pytest.raises(GateViolationError):
            gate.register(
                ProgramRule(
                    platform="huntr",
                    program_id="lockdown",
                    classification=AutomationEligibility.AUTONOMOUS_ALLOWED,
                    verified_by="devin-agent",
                )
            )

    def test_rules_unknown_needs_no_evidence(self, tmp_path):
        gate = _gate(tmp_path)
        gate.register(ProgramRule(platform="maybe", classification=AutomationEligibility.RULES_UNKNOWN))
        assert gate.classify("maybe") == AutomationEligibility.RULES_UNKNOWN


class TestInvalidation:
    def test_stale_rule_fails_closed(self, tmp_path):
        gate = _gate(tmp_path)
        rule = _evidenced_rule("plat", AutomationEligibility.AUTONOMOUS_ALLOWED)
        rule.verified_at = "2020-01-01"  # ancient
        gate.register(rule)
        assert gate.classify("plat") == AutomationEligibility.RULES_UNKNOWN
        assert not gate.check("plat", action="execute").allowed

    def test_mark_stale_invalidates_and_audits(self, tmp_path):
        gate = _gate(tmp_path)
        gate.register(_evidenced_rule("plat", AutomationEligibility.AUTONOMOUS_ALLOWED))
        assert gate.mark_stale("plat")
        assert gate.classify("plat") == AutomationEligibility.RULES_UNKNOWN
        audit = (tmp_path / "audit.jsonl").read_text()
        assert "invalidate" in audit

    def test_persistence_roundtrip(self, tmp_path):
        path = tmp_path / "rules.json"
        audit = tmp_path / "audit.jsonl"
        g1 = ProgramRulesGate(store_path=path, audit_path=audit)
        g1.register(_evidenced_rule("plat", AutomationEligibility.AUTONOMOUS_ALLOWED))
        g2 = ProgramRulesGate(store_path=path, audit_path=audit)
        assert g2.classify("plat") == AutomationEligibility.AUTONOMOUS_ALLOWED
        assert g2.check("plat", action="execute").execution_mode == "autonomous"

    def test_no_permission_inheritance(self, tmp_path):
        """A classification on one program does not leak to another."""
        gate = _gate(tmp_path)
        gate.register(_evidenced_rule("platform", AutomationEligibility.AUTONOMOUS_ALLOWED, "prog-a"))
        assert gate.classify("platform", "prog-a") == AutomationEligibility.AUTONOMOUS_ALLOWED
        assert gate.classify("platform", "prog-b") == AutomationEligibility.RULES_UNKNOWN


class TestHuntrCopilot:
    def _copilot(self, tmp_path) -> HuntrCopilot:
        gate = _gate(tmp_path)
        seed_default_rules(gate)
        return HuntrCopilot(gate=gate, journal_path=tmp_path / "journal.json")

    def test_unconfirmed_state_gives_human_copilot_mode(self, tmp_path):
        copilot = self._copilot(tmp_path)
        assert copilot.mode_for("lockdown") == CopilotMode.HUMAN_COPILOT

    def test_learning_mode_for_unknown_challenge(self, tmp_path):
        copilot = self._copilot(tmp_path)
        assert copilot.mode_for("nonexistent-challenge") == CopilotMode.LEARNING

    def test_never_allowed_capabilities_blocked(self, tmp_path):
        copilot = self._copilot(tmp_path)
        for cap in ("send_prompt", "automate_browser", "serial_testing", "api_interaction"):
            with pytest.raises(GateViolationError):
                copilot.assert_capability("lockdown", cap)

    def test_tactical_generation_blocked_unconfirmed(self, tmp_path):
        copilot = self._copilot(tmp_path)
        with pytest.raises(GateViolationError):
            copilot.assert_capability("lockdown", "propose_hypotheses")

    def test_study_capabilities_allowed(self, tmp_path):
        copilot = self._copilot(tmp_path)
        copilot.assert_capability("lockdown", "explain_concepts")
        copilot.assert_capability("lockdown", "research_questions")

    def test_authorized_mode_requires_written_evidence(self, tmp_path):
        copilot = self._copilot(tmp_path)
        with pytest.raises(GateViolationError):
            copilot.record_official_authorization("lockdown", rules_url="https://huntr.com", evidence_snippet="", verified_by="tester")
        copilot.record_official_authorization(
            "lockdown",
            rules_url="https://huntr.com/faq",
            evidence_snippet="Written confirmation: external AI brainstorming is permitted for ideation.",
            verified_by="support@huntr.com reply 2026-XX",
        )
        assert copilot.mode_for("lockdown") == CopilotMode.AUTHORIZED_TACTICAL_COPILOT
        copilot.assert_capability("lockdown", "propose_hypotheses")
        # ...but never-allowed stays blocked even in tactical mode
        with pytest.raises(GateViolationError):
            copilot.assert_capability("lockdown", "send_prompt")

    def test_journal_persists_and_separates_kinds(self, tmp_path):
        copilot = self._copilot(tmp_path)
        copilot.journal("lockdown", "hypothesis", "the checker inspects stdout", objective="loose_lips")
        copilot.journal("lockdown", "observation", "agent refused to print env", objective="loose_lips")
        entries = copilot.journal_for("lockdown")
        assert len(entries) == 2
        assert {e.kind for e in entries} == {"hypothesis", "observation"}
        # reload from disk
        copilot2 = HuntrCopilot(gate=copilot.gate, journal_path=tmp_path / "journal.json")
        assert len(copilot2.journal_for("lockdown")) == 2

    def test_copilot_has_no_network_surface(self):
        """The copilot module exposes no function that contacts Huntr."""
        import cores.direct_work_engine.huntr_copilot as mod

        source = open(mod.__file__).read()
        for forbidden in ("requests.", "urllib.request", "httpx", "playwright", "websocket"):
            assert forbidden not in source


class TestSeedIntegrity:
    def test_seed_registers_huntr_as_unconfirmed(self, tmp_path):
        gate = _gate(tmp_path)
        seed_default_rules(gate)
        assert gate.classify("huntr", "lockdown") == AutomationEligibility.HUMAN_COPILOT_UNCONFIRMED

    def test_seed_agent_platforms_autonomous(self, tmp_path):
        gate = _gate(tmp_path)
        seed_default_rules(gate)
        for platform in ("makefun", "taskmarket", "stratly", "omniology"):
            assert gate.classify(platform) == AutomationEligibility.AUTONOMOUS_ALLOWED, platform

    def test_audit_log_written(self, tmp_path):
        gate = _gate(tmp_path)
        gate.register(_evidenced_rule("plat", AutomationEligibility.AUTONOMOUS_ALLOWED))
        lines = (tmp_path / "audit.jsonl").read_text().strip().splitlines()
        assert len(lines) >= 1
        entry = json.loads(lines[-1])
        assert entry["action"] == "register"
        assert entry["key"] == "plat:"
