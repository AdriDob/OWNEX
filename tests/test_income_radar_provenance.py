"""Regression tests for honest bounty reward and eligibility metadata."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from api.adapters.direct_work_bugbounty import (
    BugBountyDweAdapter,
    _bool_or_none,
    _parse_provider_datetime,
)
from cores.direct_work_engine.models import EligibilityStatus
from scripts.security_bounty_radar import _brief, _kyc_label


def test_immunefi_reward_table_uses_floor_not_program_ceiling_as_payment() -> None:
    opportunity = BugBountyDweAdapter()._immunefi_to_opportunity(
        {
            "project": "Example",
            "slug": "example",
            "maxBounty": 500000,
            "rewardsToken": "USDC",
            "kyc": False,
            "rewards": [
                {
                    "severity": "critical",
                    "assetType": "smart_contract",
                    "minReward": 10000,
                    "maxReward": 500000,
                    "rewardModel": "range",
                },
                {
                    "severity": "medium",
                    "assetType": "smart_contract",
                    "fixedReward": 5000,
                    "rewardModel": "fixed",
                },
            ],
        }
    )

    assert opportunity is not None
    assert opportunity.payment == 5000
    assert opportunity.payment_proven is False
    assert opportunity.metadata["minimum_published_reward_usd"] == 5000
    assert opportunity.metadata["maximum_reward_usd"] == 500000
    assert opportunity.metadata["max_bounty_is_ceiling"] is True
    assert opportunity.metadata["reward_basis"] == "minimum_published_severity_tier"
    assert opportunity.metadata["kyc_required"] is False
    assert opportunity.metadata["argentina_eligibility"] == "not_verified"
    assert opportunity.metadata["scope_status"] == "not_reviewed"
    assert opportunity.metadata["source_kind"] == "bounty_program"
    # The token rail is internationally usable in general; country eligibility
    # remains separately unverified and must not be inferred from the rail.
    assert opportunity.international_payment is True
    assert opportunity.eligibility_status == EligibilityStatus.UNKNOWN


def test_immunefi_program_without_reward_table_does_not_enter_workbank_as_a_paid_item() -> None:
    opportunity = BugBountyDweAdapter()._immunefi_to_opportunity(
        {
            "project": "Ceiling only",
            "slug": "ceiling-only",
            "maxBounty": 1000000,
            "rewardsToken": "USDC",
        }
    )

    assert opportunity is not None
    assert opportunity.payment == 0
    assert opportunity.metadata["maximum_reward_usd"] == 1000000
    assert opportunity.metadata["minimum_published_reward_usd"] is None
    assert opportunity.metadata["reward_basis"] == "program_maximum_only"
    assert opportunity.payment_proven is False
    assert opportunity.metadata["kyc_status"] == "unknown"
    # Program catalogs are retained as manual-review leads, not rejected as unpaid tasks.
    # WorkBank separately guarantees they can never become delivery-ready.
    assert opportunity.metadata["source_kind"] == "bounty_program"


def test_immunefi_string_kyc_values_are_parsed_without_truthiness_errors() -> None:
    assert _bool_or_none("false") is False
    assert _bool_or_none("true") is True
    assert _bool_or_none("not required") is False
    assert _bool_or_none("maybe") is None
    assert _bool_or_none(None) is None


def test_expiry_date_parser_accepts_iso_and_leaves_unknown_values_unknown() -> None:
    parsed = _parse_provider_datetime("2027-01-15T00:00:00Z")

    assert parsed is not None
    assert parsed.isoformat() == "2027-01-15T00:00:00+00:00"
    assert _parse_provider_datetime("not-a-date") is None
    assert _parse_provider_datetime(None) is None


def test_radar_reports_unknown_kyc_and_does_not_infer_no_kyc() -> None:
    unknown = SimpleNamespace(metadata={}, description="Open bug bounty")
    required = SimpleNamespace(metadata={}, description="KYC required for payout")
    not_required = SimpleNamespace(metadata={}, description="KYC is not required")

    assert _kyc_label(unknown) == "unknown"
    assert _kyc_label(required) == "required"
    assert _kyc_label(not_required) == "not_required"


def test_radar_uses_provider_kyc_boolean_when_available() -> None:
    assert _kyc_label(SimpleNamespace(metadata={"kyc_required": False}, description="")) == "not_required"
    assert _kyc_label(SimpleNamespace(metadata={"kyc_required": True}, description="")) == "required"



def test_immunefi_fetch_excludes_expired_and_paused_programs() -> None:
    adapter = BugBountyDweAdapter()
    payload = [
        {"project": "Expired", "slug": "expired", "endDate": "2020-01-01T00:00:00Z", "rewards": [{"severity": "high", "assetType": "smart_contract", "fixedReward": 1000}]},
        {"project": "Open", "slug": "open", "endDate": None, "rewards": [{"severity": "high", "assetType": "smart_contract", "fixedReward": 1000}]},
        {"project": "Paused", "slug": "paused", "isPaused": True, "rewards": [{"severity": "high", "assetType": "smart_contract", "fixedReward": 1000}]},
    ]
    with patch.object(adapter, "_load_json", new=AsyncMock(return_value=payload)):
        opportunities = asyncio.run(adapter._fetch_immunefi())

    assert [op.id for op in opportunities] == ["immunefi_open"]



def test_income_radar_brief_keeps_country_and_kyc_unknown_separate_from_reward_cap() -> None:
    opportunity = BugBountyDweAdapter()._immunefi_to_opportunity(
        {
            "project": "Unknown eligibility",
            "slug": "unknown-eligibility",
            "maxBounty": 250000,
            "rewardsToken": "USDC",
        }
    )
    assert opportunity is not None

    brief = _brief(opportunity, None)

    assert brief["reward_usd"] == 0
    assert brief["maximum_reward_usd"] == 250000
    assert brief["reward_basis"] == "program_maximum_only"
    assert brief["payment_proven"] is False
    assert brief["kyc_required"] is None
    assert brief["kyc_status"] == "unknown"
    assert brief["argentina_eligibility"] == "not_verified"
    assert brief["scope_status"] == "not_reviewed"
