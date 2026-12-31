"""Strict Filtering — hard rejection gate for the Opportunity Intelligence Engine.

Complementary to the continuous Zero Barrier spectrum. Where the scorer measures
*how low* the entry barrier is, the StrictFilter decides *whether to even look*:
it hard-rejects opportunities that carry red flags (unclear payment, fake
rewards, unpaid mandatory work, non-remote restrictions, excessive hiring
process). The spec rule applies here — 10 excellent opportunities beat 1000
useless ones.
"""

from __future__ import annotations

from cores.direct_work_engine.models import Opportunity, OpportunityKind, PaymentMethod

# A "reward" below this amount is not real money (vanity / fake bounty).
_MIN_CREDIBLE_REWARD_USD: float = 2.0

# A remote opportunity that is not remote is a category-killer (location-bound).
# Long payout windows and gift-card-only payouts are the classic scam vectors.


class StrictFilter:
    """Deterministic hard-reject rules. Returns empty reasons = opportunity passes."""

    def reject(self, opp: Opportunity) -> list[str]:
        """Return the list of rejection reasons for an opportunity (empty = approved)."""
        reasons: list[str] = []

        # JOB-kind opportunities are paid via salary/hourly — `payment` is
        # legitimately 0 (the amount lives in metadata/hourly_rate_usd), so
        # reward-shaped checks below do not apply to them. But a JOB without
        # ANY compensation evidence is still unclear_payment.
        is_job = False
        derive = getattr(opp, "derive_kind", None)
        if derive is not None:
            try:
                is_job = derive() == OpportunityKind.JOB
            except Exception:
                is_job = False

        job_has_pay_evidence = False
        if is_job:
            md = getattr(opp, "metadata", None) or {}
            job_has_pay_evidence = opp.payment > 0 or bool(md.get("salary_min") or md.get("salary_max")) or bool(getattr(opp, "hourly_rate_usd", None))

        metadata = getattr(opp, "metadata", None) or {}
        is_program_catalog = metadata.get("source_kind") == "bounty_program"

        # Unclear / fake payment.
        # A program-catalog row is discovery metadata, not a task being offered
        # for delivery. It may be stored for review with no per-finding floor,
        # but must never be mistaken for a paid deliverable by WorkBank.
        if is_job and not job_has_pay_evidence:
            reasons.append("unclear_payment: job without salary/hourly evidence")
        elif not is_job and not is_program_catalog:
            if opp.payment < 0:
                reasons.append("unclear_payment: reward value is negative")
            elif opp.payment == 0:
                reasons.append("unclear_payment: no reward published")
            elif opp.payment < _MIN_CREDIBLE_REWARD_USD:
                reasons.append(f"unclear_payment: reward below credible minimum (${_MIN_CREDIBLE_REWARD_USD:.0f})")

        # Unpaid mandatory work: significant effort with no compensation.
        # A program catalog is retained for review, not executed as unpaid work.
        if not is_job and not is_program_catalog and opp.payment <= 0 and opp.estimated_time_hours >= 4:
            reasons.append("unpaid_mandatory_work: 4+h expected with no reward")

        # Impossible country restrictions: OWNEX targets remote, open-world work.
        # remote=None (fuente no informó) no es un hard-reject: es missing info,
        # capturada por eligibility_status — no un hecho verificado.
        if opp.remote is False:
            reasons.append("not_remote: country/location restriction blocks delivery")

        # Suspicious payout channels: gift cards only is a scam/abuse signal.
        if opp.payment_method == PaymentMethod.GIFT_CARD and opp.payment > 0:
            reasons.append("suspicious_platform: only gift-card payout for a cash task")

        # Excessive application process: portfolio + interview + registration is a
        # hiring funnel, not a zero-barrier opportunity.
        if opp.interview_required and opp.portfolio_required and opp.registration_required:
            reasons.append("excessive_application_process: interview + portfolio + registration required")

        return reasons

    def is_rejected(self, opp: Opportunity) -> bool:
        """True when the opportunity must be hard-rejected."""
        return bool(self.reject(opp))

    def validate(self, opportunities: list[Opportunity]) -> dict[str, list[str]]:
        """Classify a batch: returns a mapping of opportunity id -> rejection reasons.

        Opportunities absent from the mapping passed the strict gate.
        """
        return {opp.id: self.reject(opp) for opp in opportunities if self.reject(opp)}
