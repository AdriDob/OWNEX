from __future__ import annotations

import json
import logging
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from cores.execution.request_mutator import RequestMutator

logger = logging.getLogger("ownex.api.validation")

router = APIRouter(prefix="/api/validation", tags=["validation"])


class AuthContextModel(BaseModel):
    token: str | None = None
    label: str = "baseline"


class ValidateHotPathRequest(BaseModel):
    hot_path_id: str
    endpoint_id: int
    target_id: int
    url: str
    method: str = "GET"
    headers: dict[str, str] | None = None
    params: dict[str, Any] | None = None
    body: str | None = None
    # Legacy: raw token strings
    auth_baseline_token: str | None = None
    auth_baseline_label: str = "baseline"
    auth_probe_token: str | None = None
    auth_probe_label: str = "probe"
    # Phase 2: identity-based auth (preferred)
    identity_baseline_id: int | None = None
    identity_probe_id: int | None = None
    mutations: dict[str, Any] | None = None
    min_attempts: int = 3


def _resolve_auth(
    identity_id: int | None,
    raw_token: str | None,
    fallback_label: str,
) -> dict | None:
    """Resolve auth context from identity_id or raw token.

    Returns AuthContext-compatible dict or None.
    """
    if identity_id is not None:
        from cores.target_auth.session_resolver import get_session_resolver

        ctx = get_session_resolver().resolve(identity_id)
        if ctx:
            ctx["label"] = fallback_label
            return ctx
    if raw_token:
        return {"token": raw_token, "cookies": {}, "headers": {}, "label": fallback_label}
    return None


@router.post("/validate")
def validate_and_report(request: ValidateHotPathRequest):
    """Temporarily disable live validation until fail-closed scope checks exist."""
    raise HTTPException(
        status_code=503,
        detail="Live validation is disabled until verified program scope and evidence provenance are enforced.",
    )


class BatchValidateRequest(BaseModel):
    target_id: int
    identity_baseline_id: int
    identity_probe_id: int | None = None
    limit: int = 10
    min_risk_score: float = 25.0


@router.post("/batch")
def batch_validate(request: BatchValidateRequest):
    """Temporarily disable batch probes until fail-closed scope checks exist."""
    raise HTTPException(
        status_code=503,
        detail="Batch validation is disabled until verified program scope and evidence provenance are enforced.",
    )


class RecordVerificationRequest(BaseModel):
    hypothesis_id: str
    result: str  # confirmed | rejected | inconclusive
    notes: str = ""
    step_statuses: dict[str, str] = {}


@router.post("/record")
def record_verification(request: RecordVerificationRequest):
    """Record the result of a manual verification session.

    Stores the outcome so the learning loop can improve future
    hypothesis scoring based on what was confirmed/rejected.
    """
    import logging

    from cores.intelligence.learning_loop import FeedbackEvent, get_learning_loop
    from cores.validation.llm_analyzer import FeedbackLearner

    logger = logging.getLogger("ownex.api.validation.record")

    valid_results = {"confirmed", "rejected", "inconclusive"}
    if request.result not in valid_results:
        raise HTTPException(status_code=400, detail=f"Invalid result: {request.result}. Must be one of {valid_results}")

    try:
        loop = get_learning_loop()
        event = FeedbackEvent(
            action_id=request.hypothesis_id,
            action_type=f"verification_{request.result}",
            outcome=request.result,
            metadata={
                "hypothesis_id": request.hypothesis_id,
                "notes": request.notes,
                "step_statuses": request.step_statuses,
            },
        )
        loop.record_feedback(event)

        # Run LLM feedback analysis periodically (every 10 events)
        total_events = len(loop._feedback_history)
        if total_events > 0 and total_events % 10 == 0:
            try:
                learner = FeedbackLearner()
                recent = [
                    {
                        "hypothesis_id": e.action_id,
                        "pipeline_verdict": e.action_type.replace("verification_", ""),
                        "human_verdict": e.outcome,
                        "notes": e.metadata.get("notes", ""),
                    }
                    for e in loop._feedback_history[-20:]
                ]
                insights = learner.analyze_verdict_patterns(recent)
                if insights:
                    for ins in insights:
                        logger.info(
                            "Feedback insight: %s (conf_adj=%.2f, sources=%d)",
                            ins.pattern[:80],
                            ins.confidence_adjustment,
                            ins.source_count,
                        )
            except Exception as e:
                logger.warning("Feedback analysis failed: %s", e)

        logger.info("Verification recorded: hypothesis=%s result=%s", request.hypothesis_id, request.result)

        return {
            "success": True,
            "message": f"Verificación registrada como '{request.result}'. El sistema usará este resultado para mejorar futuras hipótesis.",
        }
    except Exception as e:
        logger.error(f"Failed to record verification: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to record verification: {str(e)}") from e
