import json
import logging
from typing import Any

from sqlalchemy.orm import Session

from cores.validation.gate import Verdict
from database import models

LOG = logging.getLogger("ownex.validation.verdict_handler")


class VerdictHandler:
    def __init__(self, session: Session):
        self._session = session

    def process_verdict(
        self,
        verdict: Verdict,
        endpoint_id: int,
        target_id: int,
        evidence_records: list[dict[str, Any]],
        comparison_summary: dict[str, Any] | None = None,
    ) -> models.Finding | None:
        if verdict.status == "confirmed":
            LOG.warning(
                "Downgrading claimed confirmed verdict %s to inconclusive: "
                "verified scope and evidence provenance are not attached",
                verdict.hot_path_id,
            )
            verdict.status = "inconclusive"
            verdict.reason = (
                f"{verdict.reason} | Promotion blocked: verified scope and "
                "experimental evidence provenance are unavailable."
            )

        db_verdict = self._save_verdict(verdict, endpoint_id, comparison_summary)
        self._save_evidence(db_verdict.id, evidence_records)
        return None

    def _save_verdict(
        self,
        verdict: Verdict,
        endpoint_id: int,
        comparison_summary: dict[str, Any] | None = None,
    ) -> models.Verdict:
        db_verdict = models.Verdict(
            hot_path_id=verdict.hot_path_id,
            endpoint_id=endpoint_id,
            status=verdict.status,
            confidence=json.dumps({
                "score": verdict.confidence,
                "evidence_source": verdict.evidence_source,
                "empirical_evidence_count": verdict.empirical_evidence_count,
                "independent_reproduction_count": verdict.independent_reproduction_count,
                "scope_verified": verdict.scope_verified,
                "authorization_verified": verdict.authorization_verified,
            }),
            reproducibility_score=str(verdict.reproducibility_score),
            validation_report=json.dumps(
                {
                    "passed": verdict.validation.passed,
                    "passed_rules": verdict.validation.passed_rules,
                    "failed_rules": verdict.validation.failed_rules,
                    "comparison_summary": comparison_summary or {},
                }
            ),
            confidence_details=json.dumps(
                {
                    "score": verdict.confidence_details.score,
                    "breakdown": verdict.confidence_details.breakdown,
                    "level": verdict.confidence_details.level,
                }
            ),
            evidence_links=json.dumps(verdict.evidence_links),
            reason=verdict.reason,
            retry_count=verdict.retry_count,
            uncertainty_level=getattr(verdict, "uncertainty_level", "unknown"),
            missing_verifications=json.dumps(getattr(verdict, "missing_verifications", [])),
            alternative_explanations=json.dumps(getattr(verdict, "alternative_explanations", [])),
            next_best_test=json.dumps(getattr(verdict, "next_best_test", None)),
        )
        self._session.add(db_verdict)
        self._session.commit()
        self._session.refresh(db_verdict)
        return db_verdict

    def _save_evidence(self, verdict_id: int, evidence_records: list[dict[str, Any]]) -> None:
        for rec in evidence_records:
            db_ev = models.Evidence(
                verdict_id=verdict_id,
                endpoint_id=None,
                attempt_label=rec.get("attempt_label", "unknown"),
                request_url=rec.get("request_url", ""),
                request_method=rec.get("request_method", "GET"),
                request_headers=rec.get("request_headers"),
                request_params=rec.get("request_params"),
                request_body=rec.get("request_body"),
                auth_label=rec.get("auth_label", "unknown"),
                response_status=rec.get("response_status", 0),
                response_headers=rec.get("response_headers"),
                response_body=rec.get("response_body"),
                response_body_hash=rec.get("response_body_hash"),
                status_match=rec.get("status_match", "unknown"),
                body_diff_ratio=rec.get("body_diff_ratio", "0.0"),
                sensitive_fields=rec.get("sensitive_fields"),
                consistent=rec.get("consistent", "true"),
                curl_command=rec.get("curl_command"),
            )
            self._session.add(db_ev)

            db_vr = models.ValidationResult(
                verdict_id=verdict_id,
                attempt=int(rec.get("attempt_label", "attempt_1").split("_")[-1]),
                baseline_response=json.dumps({}),
                probe_response=json.dumps({}),
                comparison_summary=json.dumps(
                    {
                        "body_diff_ratio": rec.get("body_diff_ratio"),
                        "sensitive_fields": rec.get("sensitive_fields"),
                        "consistent": rec.get("consistent"),
                    }
                ),
                has_rate_limit="false",
                has_timeout="false",
                rule_results=json.dumps({}),
            )
            self._session.add(db_vr)

        self._session.commit()

    def _create_finding(self, verdict: Verdict, endpoint_id: int, target_id: int) -> None:
        """Fail closed: this handler has no verified scope/evidence attestation."""
        LOG.warning(
            "Direct Finding creation blocked for verdict %s; "
            "promotion requires verified scope and provenance-bearing evidence",
            verdict.hot_path_id,
        )
        return None
