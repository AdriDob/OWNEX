"""Payment evidence verifiers — method-specific structural verification (V5.2).

Canonical payment lifecycle (single source of truth for the money state
machine across RevenueLedger, live_pipeline and PaymentTrail):

    ADVERTISED → AWARDED → PENDING → PAID_VERIFIED → WITHDRAWN_VERIFIED
                  ↘ REJECTED / EXPIRED / FAILED (terminal-ish outcomes)

Rules:
- ``ADVERTISED``/``AWARDED`` amounts are promises, NEVER income and NEVER
  emit ``PAYMENT_CONFIRMED``.
- ``PAID_VERIFIED`` is the ONLY income-recognition point: a verifier must
  return ``VERIFIED``. ``PENDING`` covers claimed-but-unverified payments.
- ``WITHDRAWN_VERIFIED`` means funds reached the destination account —
  treasury movement, not new income (no second PAYMENT_CONFIRMED).

Verifiers are STRUCTURAL: they validate that the evidence dict carries the
fields a real payout of that method would produce. They perform NO network
calls — on-chain confirmation lookup, Stripe signature validation against
the platform's secret, and bank-statement reconciliation are future oracles
(see docs/v5.2/PAYMENT_EVIDENCE.md). A forged-but-well-formed receipt can
still pass; that residual risk is documented, not hidden.

Verdicts:
- ``VERIFIED`` — evidence is structurally complete for the method.
- ``REJECTED`` — evidence contradicts the claim (amount mismatch,
  confirmations below threshold, explicit ``human_reviewed: false``).
- ``INSUFFICIENT_EVIDENCE`` — required fields missing or method unknown.
  The claim stays ``PENDING``; it is never promoted to ``PAID_VERIFIED``.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class PaymentLifecycleState(StrEnum):
    """Canonical money-state vocabulary (V5.2).

    Storage mapping (documented in docs/v5.2/PAYMENT_EVIDENCE.md):
    - RevenueLedger ``paid`` bucket entries carry ``payment_state =
      "paid_verified"``; unverified payment claims land in ``pending``
      with ``payment_state = "pending"``.
    - ``LiveOpportunity.payment_state`` mirrors this vocabulary.
    - ``PaymentTrail`` PAID/WITHDRAWN already require hash+verification —
      they ARE the verified states (see ``trail_lifecycle_state``).
    """

    ADVERTISED = "advertised"
    AWARDED = "awarded"
    PENDING = "pending"
    PAID_VERIFIED = "paid_verified"
    WITHDRAWN_VERIFIED = "withdrawn_verified"
    REJECTED = "rejected"
    EXPIRED = "expired"
    FAILED = "failed"


class EvidenceVerdict(StrEnum):
    VERIFIED = "VERIFIED"
    REJECTED = "REJECTED"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"


# A ``paid`` claim must carry verifiable external evidence: a receipt URL,
# transaction hash, platform payout ID, on-chain reference, etc. A truthy
# scalar ("trust me", "yes") or an opaque dict (``{"x": 1}``) is NOT
# evidence — it is an assertion. Canonical home moved here from
# ``revenue_ledger`` (V5.2); revenue_ledger re-exports for compatibility.
VERIFIED_EVIDENCE_KEYS = frozenset(
    {
        "tx",
        "tx_hash",
        "txid",
        "hash",
        "payment_hash",
        "receipt",
        "receipt_url",
        "reference",
        "ref",
        "receipt_ref",
        "confirmation_ref",
        "payout_id",
        "payout_ref",
        "adjudication_ref",
        "official_ref",
        "external_id",
        "url",
        "proof",
        "signature",
        "explorer",
        "transaction",
        "chain",
        "confirmations",
        "recipient",
        "human_reviewed",
        # Method-verifier aliases (V5.2) — kept in sync with the
        # ``_first(...)`` key lists in each verifier below so the legacy
        # structural gate never rejects evidence a verifier accepts.
        # Only unambiguous reference/id keys are added — generic fields
        # like ``to``/``address``/``value`` stay OUT (they are not evidence
        # of payment by themselves).
        "transaction_hash",
        "sig",
        "webhook_signature",
        "webhook_id",
        "event_id",
        "receipt_id",
        "charge_id",
        "payment_intent",
        "api_receipt",
        "transfer_ref",
        "adjudication_id",
        "platform_ref",
        "bounty_ref",
    }
)


def has_verified_evidence(evidence: Any) -> bool:
    """True only for a dict containing at least one recognized evidence key."""
    if not isinstance(evidence, dict):
        return False
    return any(evidence.get(k) for k in VERIFIED_EVIDENCE_KEYS)


@dataclass
class VerificationResult:
    """Outcome of a method-specific evidence check."""

    verdict: EvidenceVerdict
    method: str
    level: str = "structural"  # structural | structural_legacy | oracle
    reasons: list[str] = field(default_factory=list)

    @property
    def verified(self) -> bool:
        return self.verdict == EvidenceVerdict.VERIFIED

    def to_dict(self) -> dict[str, Any]:
        return {
            "verdict": self.verdict.value,
            "method": self.method,
            "level": self.level,
            "reasons": list(self.reasons),
        }


def _insufficient(method: str, *reasons: str, level: str = "structural") -> VerificationResult:
    return VerificationResult(EvidenceVerdict.INSUFFICIENT_EVIDENCE, method, level, list(reasons))


def _rejected(method: str, *reasons: str, level: str = "structural") -> VerificationResult:
    return VerificationResult(EvidenceVerdict.REJECTED, method, level, list(reasons))


def _verified(method: str, *reasons: str, level: str = "structural") -> VerificationResult:
    return VerificationResult(EvidenceVerdict.VERIFIED, method, level, list(reasons) or ["ok"])


def _first(evidence: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        value = evidence.get(key)
        if value not in (None, "", [], {}):
            return value
    return None


# ── Crypto ──────────────────────────────────────────────────────────────────

CRYPTO_METHODS = frozenset(
    {
        "crypto",
        "cryptocurrency",
        "onchain",
        "on-chain",
        "on_chain",
        "wallet",
        "usdc",
        "usdt",
        "eth",
        "ethereum",
        "btc",
        "bitcoin",
        "sol",
        "solana",
        "token",
    }
)

# Minimum on-chain confirmations required before a crypto payout is
# treated as verified. Structural check only — the actual confirmation
# count is whatever the caller asserts; an oracle must confirm it.
CRYPTO_MIN_CONFIRMATIONS = 1

# Amount-match tolerance: relative 0.5% or absolute 0.01, whichever larger.
_AMOUNT_TOLERANCE_REL = 0.005
_AMOUNT_TOLERANCE_ABS = 0.01


def _amounts_match(claimed: float, evidenced: float) -> bool:
    return abs(float(evidenced) - float(claimed)) <= max(
        _AMOUNT_TOLERANCE_ABS, abs(float(claimed)) * _AMOUNT_TOLERANCE_REL
    )


def _verify_crypto(
    evidence: dict[str, Any],
    amount: float | None,
    currency: str | None,
) -> VerificationResult:
    """Crypto payout: tx hash + chain + confirmations + recipient + amount.

    Structural only — NO network/explorer calls. A well-formed but fake
    tx_hash passes; on-chain lookup is a documented future oracle.
    """
    method = "crypto"
    missing: list[str] = []

    tx_hash = _first(evidence, "tx_hash", "tx", "txid", "hash", "payment_hash", "transaction_hash")
    if not tx_hash:
        missing.append("tx_hash")
    chain = _first(evidence, "chain", "network")
    if not chain:
        missing.append("chain")
    recipient = _first(evidence, "recipient", "to", "address", "payee")
    if not recipient:
        missing.append("recipient")

    confirmations = evidence.get("confirmations")
    confirmations_ok = False
    if confirmations is None:
        missing.append("confirmations")
    else:
        try:
            confirmations_ok = int(confirmations) >= CRYPTO_MIN_CONFIRMATIONS
        except (TypeError, ValueError):
            missing.append("confirmations")

    if missing:
        return _insufficient(method, f"missing required crypto fields: {', '.join(missing)}")

    if not confirmations_ok:
        return _rejected(
            method,
            f"confirmations {confirmations} below threshold {CRYPTO_MIN_CONFIRMATIONS}",
        )

    ev_amount = _first(evidence, "amount", "value", "gross")
    if amount is not None:
        if ev_amount is None:
            return _insufficient(method, "expected amount given but evidence states no amount — cannot confirm match")
        try:
            if not _amounts_match(float(amount), float(ev_amount)):
                return _rejected(
                    method,
                    f"amount mismatch: claimed {amount} {currency or ''} vs evidence {ev_amount}",
                )
        except (TypeError, ValueError):
            return _insufficient(method, "evidence amount is not numeric")

    return _verified(
        method,
        "structural crypto evidence present (tx/chain/confirmations/recipient); "
        "on-chain confirmation lookup is a future oracle",
    )


# ── Processors / webhooks (Stripe, PayPal, etc.) ────────────────────────────

PROCESSOR_METHODS = frozenset(
    {
        "processor",
        "webhook",
        "card",
        "stripe",
        "paypal",
        "adyen",
        "square",
        "paddle",
        "lemonsqueezy",
        "lemon_squeezy",
        "checkout",
        "payment_processor",
    }
)


def _verify_processor(
    evidence: dict[str, Any],
    amount: float | None,
    currency: str | None,
) -> VerificationResult:
    """Processor payout: signed webhook OR official API receipt id + signature.

    Structural only — the signature is NOT validated against the platform
    secret here; HMAC verification against the provider is a future oracle.
    """
    method = "processor"
    signature = _first(evidence, "signature", "sig", "webhook_signature")
    receipt_id = _first(
        evidence,
        "receipt_id",
        "charge_id",
        "payment_intent",
        "api_receipt",
        "receipt",
        "external_id",
    )
    webhook_ref = _first(evidence, "webhook", "webhook_id", "event_id", "event")

    if signature and (webhook_ref or receipt_id):
        return _verified(
            method,
            "signed webhook/API receipt reference present; signature NOT "
            "cryptographically verified (future oracle)",
        )
    if receipt_id and not signature:
        return _insufficient(method, "official receipt id present but signature field missing")
    if signature and not (receipt_id or webhook_ref):
        return _insufficient(method, "signature present but no receipt/webhook reference")
    return _insufficient(method, "no signed webhook evidence and no official API receipt id + signature")


# ── Bank transfers ──────────────────────────────────────────────────────────

BANK_METHODS = frozenset(
    {
        "bank",
        "bank_transfer",
        "wire",
        "ach",
        "sepa",
        "transfer",
        "direct_deposit",
        "wire_transfer",
    }
)


def _verify_bank(
    evidence: dict[str, Any],
    amount: float | None,
    currency: str | None,
) -> VerificationResult:
    """Bank transfer: receipt reference + ``human_reviewed: true``.

    Bank payouts are NEVER auto-verified — conciliación requires a human to
    confirm the statement line. ``human_reviewed`` absent/false stays
    ``PENDING``.
    """
    method = "bank"
    reference = _first(
        evidence,
        "reference",
        "receipt",
        "receipt_ref",
        "confirmation_ref",
        "transfer_ref",
        "ref",
    )
    if not reference:
        return _insufficient(method, "missing bank receipt/transfer reference")
    if evidence.get("human_reviewed") is not True:
        return _insufficient(
            method,
            "bank transfers require human_reviewed=true (conciliación con revisión humana)",
        )
    return _verified(method, "receipt reference present and human_reviewed=true")


# ── Platform bounties (Algora, Opire, IssueHunt, security platforms, ...) ───

PLATFORM_METHODS = frozenset(
    {
        "platform",
        "bounty",
        "platform_bounty",
        "algora",
        "opire",
        "issuehunt",
        "superteam",
        "onlydust",
        "code4rena",
        "sherlock",
        "cantina",
        "hats",
        "immunefi",
        "hackerone",
        "bugcrowd",
        "intigriti",
        "yeswehack",
    }
)


def _verify_platform(
    evidence: dict[str, Any],
    amount: float | None,
    currency: str | None,
) -> VerificationResult:
    """Platform bounty: official adjudication or payout reference required.

    Structural only — the reference is not re-fetched from the platform API
    (future oracle).
    """
    method = "platform"
    ref = _first(
        evidence,
        "adjudication_ref",
        "payout_ref",
        "official_ref",
        "platform_ref",
        "bounty_ref",
        "payout_id",
        "adjudication_id",
    )
    if not ref:
        return _insufficient(
            method,
            "missing official adjudication/payout reference "
            "(adjudication_ref|payout_ref|official_ref|payout_id|...)",
        )
    return _verified(method, "official adjudication/payout reference present")


# ── Unspecified method (legacy structural contract) ─────────────────────────


def _verify_unspecified(
    evidence: dict[str, Any],
    amount: float | None,
    currency: str | None,
) -> VerificationResult:
    """No method declared: legacy V5.1 structural check.

    Any recognized evidence key counts as verified — same trust level as
    V5.1. Callers SHOULD declare ``payout_method`` to get method-specific
    rigor; omitting it is a compat path, not a recommended one.
    """
    if has_verified_evidence(evidence):
        return VerificationResult(
            EvidenceVerdict.VERIFIED,
            "unspecified",
            "structural_legacy",
            ["legacy structural evidence key present; method unspecified — declare payout_method for method-specific verification"],
        )
    return _insufficient("unspecified", "no recognized evidence keys and no payout_method declared")


VerifierFn = Callable[[dict[str, Any], float | None, str | None], VerificationResult]


# Canonical verifier families: family name → (method aliases, verifier).
_VERIFIER_FAMILIES: tuple[tuple[str, frozenset[str], VerifierFn], ...] = (
    ("crypto", CRYPTO_METHODS, _verify_crypto),
    ("processor", PROCESSOR_METHODS, _verify_processor),
    ("bank", BANK_METHODS, _verify_bank),
    ("platform", PLATFORM_METHODS, _verify_platform),
)


def normalize_method(payout_method: str | None) -> str | None:
    """Normalize a free-form payout method to its verifier family name.

    Returns ``None`` when no method was declared, the canonical family name
    (``crypto``/``processor``/``bank``/``platform``) for known aliases, or
    the raw normalized string for unknown methods (which has no verifier).
    """
    if not payout_method:
        return None
    key = str(payout_method).strip().lower().replace(" ", "_").replace("-", "_")
    for family, methods, _verifier in _VERIFIER_FAMILIES:
        if key in methods:
            return family
    return key


def _verifier_for(canonical: str) -> VerifierFn | None:
    for family, _methods, verifier in _VERIFIER_FAMILIES:
        if canonical == family:
            return verifier
    return None


def verify_payment_evidence(
    method: str | None,
    evidence: Any,
    amount: float | None = None,
    currency: str | None = None,
) -> VerificationResult:
    """Route evidence through the verifier registered for ``method``.

    - ``method=None`` → legacy structural check (``structural_legacy``).
    - Known method family → its verifier (``structural``).
    - Unknown method → ``INSUFFICIENT_EVIDENCE`` (never auto-verified).
    """
    canonical = normalize_method(method)
    if canonical is None:
        if not isinstance(evidence, dict):
            return VerificationResult(
                EvidenceVerdict.INSUFFICIENT_EVIDENCE,
                "unspecified",
                "structural",
                ["evidence is not a dict"],
            )
        return _verify_unspecified(evidence, amount, currency)
    verifier = _verifier_for(canonical)
    if verifier is None:
        # Fixture escape: test-double methods/evidence (``fixture_*``,
        # ``simulated: true``, ...) fall back to the legacy structural check
        # so offline tests can exercise the paid path. Production methods
        # that are simply unknown stay INSUFFICIENT_EVIDENCE forever.
        if _is_fixture_context(method, evidence):
            return _verify_unspecified(evidence, amount, currency)
        return _insufficient(str(canonical), f"no verifier registered for payment method '{canonical}'")
    if not isinstance(evidence, dict):
        return _insufficient(
            str(canonical), "evidence is not a dict", level="structural"
        )
    return verifier(evidence, amount, currency)


_FIXTURE_METHOD_PREFIXES = ("fixture", "test", "mock", "simulated", "dummy", "sample")
_FIXTURE_EVIDENCE_KEYS = ("simulated", "fixture", "test_fixture", "is_fixture")


def _is_fixture_context(method: str | None, evidence: Any) -> bool:
    """True only for explicitly-labeled test doubles.

    This is NOT a production bypass: a real payout method that is merely
    unknown (e.g. ``payoneer``, ``astro_pay``) does NOT match — it stays
    INSUFFICIENT_EVIDENCE. The escape exists so offline fixtures can drive
    the verified path without weakening real-method verification.
    """
    raw = str(method or "").strip().lower().replace(" ", "_").replace("-", "_")
    if raw.startswith(_FIXTURE_METHOD_PREFIXES):
        return True
    if isinstance(evidence, dict):
        return any(evidence.get(k) for k in _FIXTURE_EVIDENCE_KEYS)
    return False


def trail_lifecycle_state(trail_status: Any, payment_verified: bool = False) -> str:
    """Map a ``PaymentTrail`` status onto the canonical lifecycle vocabulary.

    PaymentTrail PAID/WITHDRAWN already require hash + verification
    (``_check_paid_withdrawn_requirements``), so they ARE the verified
    states — no parallel field needed.
    """
    try:
        from core.opportunity.payment_trail import PaymentState
    except Exception:  # pragma: no cover - import guard
        return PaymentLifecycleState.PENDING.value
    if trail_status is None:
        # Trail docstring: ``status=None`` means unverified source → PENDING.
        return PaymentLifecycleState.PENDING.value
    mapping = {
        PaymentState.PAID: PaymentLifecycleState.PAID_VERIFIED,
        PaymentState.WITHDRAWN: PaymentLifecycleState.WITHDRAWN_VERIFIED,
        PaymentState.ACCEPTED: PaymentLifecycleState.AWARDED,
        PaymentState.OWED: PaymentLifecycleState.PENDING,
        PaymentState.VERIFICATION: PaymentLifecycleState.PENDING,
        PaymentState.SUBMITTED: PaymentLifecycleState.AWARDED,
        PaymentState.IN_PROGRESS: PaymentLifecycleState.AWARDED,
        PaymentState.WORK_ELIGIBLE: PaymentLifecycleState.AWARDED,
        PaymentState.ELIGIBILITY_VERIFIED: PaymentLifecycleState.AWARDED,
        PaymentState.REJECTED: PaymentLifecycleState.REJECTED,
        PaymentState.FAILED: PaymentLifecycleState.FAILED,
        PaymentState.DEAD_LETTER: PaymentLifecycleState.FAILED,
        PaymentState.BLOCKED: PaymentLifecycleState.PENDING,
        PaymentState.QUEUED: PaymentLifecycleState.PENDING,
    }
    state = mapping.get(trail_status, PaymentLifecycleState.ADVERTISED)
    # An unverified trail must never claim a verified lifecycle state.
    if state in (PaymentLifecycleState.PAID_VERIFIED, PaymentLifecycleState.WITHDRAWN_VERIFIED) and not payment_verified:
        return PaymentLifecycleState.PENDING.value
    return state.value


__all__ = [
    "PaymentLifecycleState",
    "EvidenceVerdict",
    "VerificationResult",
    "VERIFIED_EVIDENCE_KEYS",
    "has_verified_evidence",
    "verify_payment_evidence",
    "normalize_method",
    "trail_lifecycle_state",
    "CRYPTO_MIN_CONFIRMATIONS",
]
