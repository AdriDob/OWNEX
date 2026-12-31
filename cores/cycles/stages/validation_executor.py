"""ValidationExecutor — fail-closed security validation stage.

Until a live validation adapter, verified program-scope attestation, and
experimental evidence contract are wired into this stage, hypotheses are
inconclusive and are never promoted to persisted Findings.

Synthetic/mock responses must not be treated as security evidence.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from cores.cycles.stages import BaseStageExecutor


class ValidationExecutor(BaseStageExecutor):
    """Fail closed when no production-grade validation contract is available."""

    @property
    def name(self) -> str:
        return "validation"

    def execute(self, context: dict[str, Any]) -> dict[str, Any]:
        """Return inconclusive results without probing or persisting findings.

        The former implementation generated representative HTTP responses
        locally and converted them into confirmed verdicts. That behavior is
        intentionally removed. Scope strings or target names are not proof of
        authorization, and synthetic data is not experimental evidence.
        """
        hypotheses = context.get("hypotheses", []) or context.get("details", {}).get("hypotheses", [])
        target = str(context.get("target", "") or "")

        if not hypotheses:
            return self._wrap_result(
                "skipped",
                "No hypotheses to validate",
                details={
                    "reason": "empty_hypotheses",
                    "confirmed_count": 0,
                    "rejected_count": 0,
                    "inconclusive_count": 0,
                    "promotion_blocked": True,
                    "completed_at": datetime.now(UTC).isoformat(),
                },
            )

        validated = [
            self._validate_hypothesis(hypothesis, target, context.get("scope"))
            for hypothesis in hypotheses
        ]
        details: dict[str, Any] = {
            "validated": validated,
            "total_validated": len(validated),
            "confirmed_count": 0,
            "rejected_count": 0,
            "inconclusive_count": len(validated),
            "confirmed_hypotheses": [],
            "promotion_blocked": True,
            "promotion_blocked_reason": "live_validation_scope_and_evidence_contract_unavailable",
            "completed_at": datetime.now(UTC).isoformat(),
        }

        return self._wrap_result(
            "skipped",
            "Live validation is unavailable; all hypotheses remain inconclusive and no Findings were persisted.",
            details=details,
        )

    def _validate_hypothesis(
        self,
        hypothesis: dict[str, Any],
        target: str,
        scope: Any,
    ) -> dict[str, Any]:
        """Represent an unexecuted hypothesis without fabricating evidence."""
        vuln_type = hypothesis.get(
            "vulnerability_type",
            hypothesis.get("tags", ["generic"])[0] if hypothesis.get("tags") else "generic",
        )
        return {
            "hypothesis_id": hypothesis.get("id"),
            "vulnerability_type": vuln_type,
            "endpoint": hypothesis.get("endpoint"),
            "method": hypothesis.get("method", "GET"),
            "status": "inconclusive",
            "confidence": 0.0,
            "evidence_count": 0,
            "executed_steps": [],
            "test_plan_id": None,
            "steps_executed": 0,
            "validation_provenance": "not_executed",
            "promotion_blocked_reason": "live_validation_scope_and_evidence_contract_unavailable",
        }

    def _persist_findings(self, target: str, validated: list[dict[str, Any]]) -> bool:
        """Refuse persistence until verified scope and live evidence are enforced.

        This method deliberately performs no database access and never creates
        a fallback Target. A future implementation must consume a typed,
        provenance-bearing evidence bundle and an authoritative scope decision
        before it can be allowed to persist a Finding.
        """
        candidates = [item for item in validated if item.get("status") == "confirmed"]
        if candidates:
            self.logger.error(
                "Blocked persistence of %d claimed confirmed Finding(s) for %s: "
                "no verified scope/evidence contract is configured",
                len(candidates),
                target,
            )
        return False
