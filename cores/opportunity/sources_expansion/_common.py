"""Shared factory for OWNEX source-catalog expansion entries.

Keeps the 500+ source catalog dense and consistent: every entry is a real,
publicly-known work platform. ``source_family`` carries the niche
sub-classification (level-2 taxonomy) so the canonical 5-category enum stays
stable while niches remain queryable.

Payment policy fields:
- ``argentina_ok``: source publicly accepts Argentina-based workers OR pays
  via methods reachable from Argentina (crypto/USDC, PayPal, Payoneer,
  Wise, crypto-stablecoins). ``False`` means restricted — pair with
  ``payment_fallback`` metadata in FALLBACK_CHAINS.
- Payment fallback (e.g. private-message negotiation) is tracked in
  ``PAYMENT_FALLBACKS`` (module-level dict) rather than per-entry columns,
  keeping SourceDefinition stable while the agent edits global_sources.
"""

from __future__ import annotations

from typing import Any


def _sd(**kw: Any):
    """Lazy SourceDefinition factory — resolves the dataclass at call time so
    this module imports cleanly even while global_sources is mid-edit."""
    from cores.opportunity.global_sources import SourceDefinition

    return SourceDefinition(**kw)


def src(
    name: str,
    url: str,
    category: Any,
    description: str,
    *,
    type: str = "platform",
    apply_method: str = "profile_only",
    quality: float = 0.6,
    portfolio: bool | None = None,
    interview: bool | None = None,
    experience: bool | None = None,
    assessment: bool | None = None,
    rate: float | None = None,
    first_work_h: float | None = None,
    payout_days: int | None = None,
    payout_range: str = "varies",
    language: str = "en",
    argentina_ok: bool | None = None,
    family: str = "",
    tags: list[str] | None = None,
    priority: int = 5,
    account: bool = True,
    verified: str = "2026-11-10",
    payment_methods: str = "",
    source_confidence: str = "",
    registration_eligible: bool | None = None,
    tasks_available: bool | None = None,
    payment_verified: bool | None = None,
    min_withdrawal_usd: float | None = None,
    task_frequency: str = "",
    country_restrictions: str = "",
    english_reading_level: str = "",
    english_writing_level: str = "",
    english_spoken_level: str = "",
    oral_interview_required: bool | None = None,
    english_phone_support_required: bool | None = None,
):
    """Compact SourceDefinition constructor for catalog expansion."""
    return _sd(
        name=name,
        url=url,
        category=category,
        description=description,
        type=type,
        apply_method=apply_method,
        quality_score=quality,
        requires_account=account,
        requires_portfolio=portfolio,
        requires_interview=interview,
        requires_experience=experience,
        requires_assessment=assessment,
        typical_hourly_rate_usd=rate,
        time_to_first_work_hours=first_work_h,
        payout_cadence_days=payout_days,
        estimated_payout_range=payout_range,
        language=language,
        argentina_ok=argentina_ok,
        source_family=family,
        tags=tags or [],
        priority=priority,
        last_verified=verified,
        payment_methods=payment_methods,
        source_confidence=source_confidence,
        registration_eligible=registration_eligible,
        tasks_available=tasks_available,
        payment_verified=payment_verified,
        min_withdrawal_usd=min_withdrawal_usd,
        task_frequency=task_frequency,
        country_restrictions=country_restrictions,
        english_reading_level=english_reading_level,
        english_writing_level=english_writing_level,
        english_spoken_level=english_spoken_level,
        oral_interview_required=oral_interview_required,
        english_phone_support_required=english_phone_support_required,
    )
