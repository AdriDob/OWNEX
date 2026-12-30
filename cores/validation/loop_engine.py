import logging
from datetime import UTC, datetime
from typing import Any

from cores.validation.challenger import HypothesisChallenger
from cores.validation.confidence import ConfidenceScorer
from cores.validation.contradiction_runner import (
    INFO_GAIN_ORDER,
    MIN_INFO_GAIN,
    ContradictionResult,
    ContradictionTestRunner,
)
from cores.validation.gate import ReportGate, Verdict
from cores.validation.llm_analyzer import LLMResponseAnalyzer
from cores.validation.replayer import AuthContext, RequestReplayer, RequestSpec
from cores.validation.rules import ValidationRuleSet

logger = logging.getLogger("ownex.validation.loop")

DEFAULT_CONCURRENCY = 5


class ValidationLoopEngine:
    def __init__(
        self,
        replayer: RequestReplayer | None = None,
        rules: ValidationRuleSet | None = None,
        scorer: ConfidenceScorer | None = None,
        gate: ReportGate | None = None,
        llm_analyzer: LLMResponseAnalyzer | None = None,
        challenger: HypothesisChallenger | None = None,
        contradiction_runner: ContradictionTestRunner | None = None,
    ):
        self._replayer = replayer or RequestReplayer()
        self._rules = rules or ValidationRuleSet()
        # Use shared singleton by default so FeedbackTuner weight adjustments propagate
        from cores.validation.confidence import get_confidence_scorer

        self._scorer = scorer or get_confidence_scorer()
        self._gate = gate or ReportGate()
        self._llm = llm_analyzer or LLMResponseAnalyzer()
        self._challenger = challenger or HypothesisChallenger()
        self._contradiction_runner = contradiction_runner or ContradictionTestRunner(self._replayer)

    def evaluate(
        self,
        hot_path_id: str,
        endpoint_details: dict[str, Any],
        endpoint_signals: dict[str, Any],
        auth_baseline: AuthContext,
        auth_probe: AuthContext,
        mutations: dict[str, str] | None = None,
        min_attempts: int = 3,
        vulnerability_type: str = "unknown",
        vulnerability_vector: str = "",
    ) -> Verdict:
        """Fail closed until a verified program-scope attestation is supplied.

        The current public contract accepts an arbitrary URL but has no
        authoritative program policy or request-bound authorization proof.
        Do not call RequestReplayer, Challenger, LLM or contradiction tests.
        Preserve an inconclusive Verdict for downstream audit visibility.
        """
        validation_report = self._rules.evaluate([])
        confidence = self._scorer.calculate(
            results=[],
            validation=validation_report,
            endpoint_signals={},
            llm_boost=0.0,
            uncertainty_penalty=0.0,
        )
        reason = (
            "Live validation blocked: verified program scope and "
            "experimental evidence provenance are not available."
        )
        logger.warning(
            "ValidationLoopEngine blocked %s before replay: verified program scope unavailable",
            hot_path_id,
        )
        return Verdict(
            hot_path_id=hot_path_id,
            status="inconclusive",
            confidence=0.0,
            reproducibility_score=0.0,
            validation=validation_report,
            confidence_details=confidence,
            evidence_links=[],
            reason=reason,
            retry_count=0,
            timestamp=datetime.now(UTC).isoformat(),
            vulnerability_type=vulnerability_type,
            uncertainty_level="unknown",
            missing_verifications=["verified_program_scope", "experimental_evidence_provenance"],
        )

    def _run_contradiction_tests(
        self,
        vulnerability_type: str,
        request_spec: RequestSpec,
        auth_probe: AuthContext,
        next_best_test: Any,
    ) -> list[dict[str, Any]]:
        """Do not execute secondary active probes without verified scope."""
        logger.warning(
            "Contradiction testing blocked for %s: verified program scope is unavailable",
            request_spec.url,
        )
        return []

    def _record_contradiction(
        vulnerability_type: str,
        endpoint_url: str,
        result: ContradictionResult,
    ) -> None:
        try:
            from core.validation.learning import record_contradiction_outcome

            record_contradiction_outcome(
                vulnerability_type=vulnerability_type,
                test_type=result.test_type,
                info_gain=result.info_gain,
                supports_vulnerability=result.supports_vulnerability,
                endpoint_path=endpoint_url,
            )
        except Exception as exc:
            logger.warning("Contradiction learning record failed: %s", exc)

    def evaluate_all(
        self,
        hot_paths: list[dict[str, Any]],
        endpoint_details_map: dict[str, dict[str, Any]],
        endpoint_signals_map: dict[str, dict[str, Any]],
        auth_baseline: AuthContext,
        auth_probe: AuthContext,
        mutations_map: dict[str, dict[str, str]] | None = None,
        min_attempts: int = 3,
    ) -> dict[str, Verdict]:
        verdicts: dict[str, Verdict] = {}
        for hp in hot_paths:
            hp_id = hp.get("id") or hp.get("hot_path_id") or str(id(hp))
            for node_id in hp.get("nodes", []):
                details = endpoint_details_map.get(node_id, {})
                signals = endpoint_signals_map.get(node_id, {})
                mutations = (mutations_map or {}).get(node_id, {})
                verdict = self.evaluate(
                    hot_path_id=f"{hp_id}:{node_id}",
                    endpoint_details=details,
                    endpoint_signals=signals,
                    auth_baseline=auth_baseline,
                    auth_probe=auth_probe,
                    mutations=mutations,
                    min_attempts=min_attempts,
                )
                verdicts[verdict.hot_path_id] = verdict
        return verdicts
