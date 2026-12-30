from cores.opportunity.payout_readiness import (
    CONDITIONAL,
    INELIGIBLE,
    UNKNOWN,
    VERIFIED,
    assess_payout_readiness,
)


def terms(**changes):
    data = {
        "verification_status": "source_verified",
        "supported_countries": ["AR"],
        "method": "USDC",
        "currency": "USDC",
        "network": "Ethereum",
        "kyc_required": False,
        "minimum_payout": 25,
        "fee_disclosure": "Network fee paid by recipient.",
        "evidence_url": "https://example.org/payout",
        "verified_at": "2026-12-29T12:00:00Z",
    }
    data.update(changes)
    return data


def test_missing_terms_are_unknown():
    assert assess_payout_readiness(None)["status"] == UNKNOWN


def test_missing_country_code_is_unknown_not_ineligible():
    result = assess_payout_readiness(terms(), country="")
    assert result["status"] == UNKNOWN
    assert result["reasons"] == ["country_code_missing"]


def test_country_explicitly_excluded_is_ineligible():
    assert assess_payout_readiness(terms(unsupported_countries=["AR"]))["status"] == INELIGIBLE


def test_country_absent_from_supported_list_is_ineligible():
    assert assess_payout_readiness(terms(supported_countries=["US"]))["status"] == INELIGIBLE


def test_complete_argentina_payout_route_is_verified():
    result = assess_payout_readiness(terms())
    assert result["status"] == VERIFIED
    assert result["method"] == "USDC" and result["network"] == "Ethereum"
    assert result["kyc_required"] is False


def test_unknown_kyc_or_fee_details_are_conditional():
    result = assess_payout_readiness(terms(kyc_required=None, fee_disclosure=""))
    assert result["status"] == CONDITIONAL
    assert "kyc_requirement_unknown" in result["reasons"]


def test_unverified_source_claim_is_not_verified():
    result = assess_payout_readiness(terms(verification_status=""))
    assert result["status"] == CONDITIONAL


def test_timezone_naive_timestamp_is_rejected():
    result = assess_payout_readiness(terms(verified_at="2026-12-29T12:00:00"))
    assert result["status"] == CONDITIONAL
    assert "verification_timestamp_invalid" in result["reasons"]


def test_crypto_currency_requires_network_even_with_generic_method():
    result = assess_payout_readiness(terms(method="bank transfer", currency="USDC", network=""))
    assert result["status"] == CONDITIONAL
    assert "payout_network_missing" in result["reasons"]


def test_crypto_network_required_and_invalid_terms_fail_closed():
    result = assess_payout_readiness(
        terms(network="", evidence_url="http://bad", minimum_payout=float("nan"))
    )
    assert result["status"] == CONDITIONAL
    assert "payout_network_missing" in result["reasons"]
    assert "payout_evidence_url_invalid" in result["reasons"]
    assert "minimum_payout_missing_or_invalid" in result["reasons"]
