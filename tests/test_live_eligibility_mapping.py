"""Eligibility propagation: live eligibility report → DWE Opportunity.

Contract under test: catalog-level evidence can produce UNKNOWN,
CONDITIONAL or INELIGIBLE — never FULLY_ELIGIBLE — and the status must
survive into WorkBank WorkItems via ``eligibility_status``.
"""

from __future__ import annotations

from cores.direct_work_engine.models import EligibilityStatus
from cores.direct_work_engine.workbank import WorkBank
from cores.opportunity.live_pipeline import LiveOpportunity, to_dwe_opportunity


def _opp(report: dict | None) -> LiveOpportunity:
    raw = {"eligibility": report} if report is not None else {}
    return LiveOpportunity(
        id="x1",
        platform="algora",
        adapter="test",
        title="Fix bug $100",
        url="https://algora.io/x",
        reward=100.0,
        raw=raw,
    )


_FULL_REPORT = {
    "evidence": "catalog:Algora",
    "argentina_compatible": "yes",
    "payment_method": "platform_supported",
    "requires_account": "yes",
    "requires_interview": "no",
    "requires_experience": "no",
    "requires_portfolio": "no",
    "requires_assessment": "no",
    "blockers": [],
}


def test_no_report_stays_unknown():
    assert to_dwe_opportunity(_opp(None)).eligibility_status == EligibilityStatus.UNKNOWN


def test_no_catalog_match_stays_unknown():
    report = {**_FULL_REPORT, "evidence": "no_catalog_match"}
    assert to_dwe_opportunity(_opp(report)).eligibility_status == EligibilityStatus.UNKNOWN


def test_fully_resolved_report_is_conditional_never_fully_eligible():
    status = to_dwe_opportunity(_opp(_FULL_REPORT)).eligibility_status
    assert status == EligibilityStatus.CONDITIONAL


def test_unknown_dimension_keeps_unknown():
    report = {**_FULL_REPORT, "requires_portfolio": "unknown"}
    assert to_dwe_opportunity(_opp(report)).eligibility_status == EligibilityStatus.UNKNOWN


def test_no_argentina_path_is_ineligible():
    report = {
        **_FULL_REPORT,
        "argentina_compatible": "no",
        "payment_method": "unknown",
        "blockers": ["no_argentina_path"],
    }
    assert to_dwe_opportunity(_opp(report)).eligibility_status == EligibilityStatus.INELIGIBLE


def test_eligibility_survives_workbank_persistence(tmp_path):
    bank = WorkBank(tmp_path / "wb.json")
    bank.daily_cycle([to_dwe_opportunity(_opp(_FULL_REPORT))])
    item = next(iter(bank._items.values()))
    assert item.eligibility_status == EligibilityStatus.CONDITIONAL.value


# ---------------------------------------------------------------------------
# V4.2/V5: queue eligibility vocabulary (live_pipeline.queue_eligibility)
# ---------------------------------------------------------------------------

from types import SimpleNamespace  # noqa: E402

from cores.opportunity.live_pipeline import queue_eligibility  # noqa: E402

_AUTONOMOUS_META = {
    "kind": "oss_issue_bounty",
    "queue_category": "AUTONOMOUS_READY",
    "onboarding_required": False,
    "in_scope": True,
}


def _src(**kw):
    base = dict(
        name="Algora",
        argentina_ok=True,
        payment_methods="usdc",
        requires_account=True,
        requires_interview=None,
        requires_experience=None,
        requires_portfolio=None,
        requires_assessment=None,
    )
    base.update(kw)
    return SimpleNamespace(**base)


class TestQueueEligibilityMapping:
    def test_out_of_scope_is_ineligible(self):
        meta = {**_AUTONOMOUS_META, "kind": "out_of_scope", "queue_category": "INELIGIBLE", "in_scope": False}
        out = queue_eligibility(_opp(None), meta, {})
        assert out["status"] == "INELIGIBLE"

    def test_onboarding_gated_is_human_onboarding_required(self):
        meta = {**_AUTONOMOUS_META, "queue_category": "HUMAN_ONBOARDING_REQUIRED", "onboarding_required": True}
        out = queue_eligibility(_opp(None), meta, {})
        assert out["status"] == "HUMAN_ONBOARDING_REQUIRED"

    def test_no_evidence_is_unknown_never_promoted(self):
        out = queue_eligibility(_opp(None), _AUTONOMOUS_META, {})
        assert out["status"] == "UNKNOWN"

    def test_ineligible_report_wins_over_catalog(self):
        report = {
            **_FULL_REPORT,
            "argentina_compatible": "no",
            "payment_method": "unknown",
            "blockers": ["no_argentina_path"],
        }
        out = queue_eligibility(_opp(report), _AUTONOMOUS_META, {"algora": _src()})
        assert out["status"] == "INELIGIBLE"

    def test_account_requiring_source_is_conditional(self):
        # requires_account=True in catalog → human step → CONDITIONAL.
        out = queue_eligibility(_opp(_FULL_REPORT), _AUTONOMOUS_META, {"algora": _src()})
        assert out["status"] == "CONDITIONAL"

    def test_fully_resolved_no_account_report_is_fully_eligible(self):
        report = {**_FULL_REPORT, "requires_account": "no"}
        src = _src(requires_account=False, requires_interview=False,
                   requires_experience=False, requires_portfolio=False,
                   requires_assessment=False)
        out = queue_eligibility(_opp(report), _AUTONOMOUS_META, {"algora": src})
        assert out["status"] == "FULLY_ELIGIBLE"

    def test_argentina_restricted_no_payout_is_ineligible(self):
        src = _src(argentina_ok=False, payment_methods="")
        out = queue_eligibility(_opp(None), _AUTONOMOUS_META, {"algora": src})
        assert out["status"] == "INELIGIBLE"
        assert "no_argentina_payout_path" in out["reasons"]

    def test_unknown_argentina_stays_unknown(self):
        src = _src(argentina_ok=None, payment_methods="")
        out = queue_eligibility(_opp(None), _AUTONOMOUS_META, {"algora": src})
        assert out["status"] == "UNKNOWN"
