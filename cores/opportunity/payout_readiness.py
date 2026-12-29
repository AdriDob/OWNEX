"""Evidence-based payout readiness, independent from reward amount and payment state."""
from __future__ import annotations
import math
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

UNKNOWN, CONDITIONAL, VERIFIED, INELIGIBLE = "UNKNOWN", "CONDITIONAL", "VERIFIED", "INELIGIBLE"

def assess_payout_readiness(terms: Any, country: str = "AR") -> dict[str, Any]:
    """Assess a payout route using only independently curated source evidence."""
    if not isinstance(terms, dict):
        terms = {}
    country = str(country or "").strip().upper()
    unsupported = terms.get("unsupported_countries")
    if isinstance(unsupported, list) and country in {str(x).strip().upper() for x in unsupported}:
        return _result(INELIGIBLE, ["country_explicitly_unsupported"], terms)
    supported = terms.get("supported_countries")
    if not isinstance(supported, list):
        return _result(UNKNOWN, ["country_support_not_verified"], terms)
    if country not in {str(x).strip().upper() for x in supported}:
        return _result(INELIGIBLE, ["country_not_in_supported_country_list"], terms)
    reasons = []
    method, currency = _nonempty(terms.get("method")), _nonempty(terms.get("currency"))
    network, evidence = _nonempty(terms.get("network")), _nonempty(terms.get("evidence_url"))
    if not method: reasons.append("payout_method_missing")
    if not currency: reasons.append("payout_currency_missing")
    if isinstance(terms.get("kyc_required"), bool) is False: reasons.append("kyc_requirement_unknown")
    if not _valid_url(evidence): reasons.append("payout_evidence_url_invalid")
    if not _valid_timestamp(_nonempty(terms.get("verified_at"))): reasons.append("verification_timestamp_invalid")
    if not _nonempty(terms.get("fee_disclosure")): reasons.append("fee_disclosure_missing")
    minimum = terms.get("minimum_payout")
    try:
        valid_minimum = not isinstance(minimum, bool) and isinstance(minimum, (int, float)) and math.isfinite(float(minimum)) and minimum >= 0
    except (OverflowError, TypeError, ValueError):
        valid_minimum = False
    if not valid_minimum: reasons.append("minimum_payout_missing_or_invalid")
    if method and any(x in method.lower() for x in ("crypto", "stablecoin", "wallet")) and not network:
        reasons.append("payout_network_missing")
    if str(terms.get("verification_status") or "").upper() != "SOURCE_VERIFIED":
        reasons.append("source_verification_missing")
    return _result(VERIFIED if not reasons else CONDITIONAL, reasons, terms)

def _result(status: str, reasons: list[str], terms: dict[str, Any]) -> dict[str, Any]:
    return {"status": status, "reasons": reasons, "method": _nonempty(terms.get("method")),
            "currency": _nonempty(terms.get("currency")), "network": _nonempty(terms.get("network")),
            "kyc_required": terms.get("kyc_required") if isinstance(terms.get("kyc_required"), bool) else None}

def _nonempty(value: Any) -> str | None:
    return value.strip() or None if isinstance(value, str) else None

def _valid_url(value: str | None) -> bool:
    if not value or any(c.isspace() for c in value): return False
    try:
        p = urlsplit(value)
        return p.scheme.lower() == "https" and bool(p.hostname) and p.username is None and p.password is None
    except ValueError:
        return False

def _valid_timestamp(value: str | None) -> bool:
    if not value: return False
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
        return True
    except (TypeError, ValueError):
        return False
