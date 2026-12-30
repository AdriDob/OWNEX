"""First-payout WorkBank selector: task rewards vs programme ceilings and prize pools."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.routers.direct_work import router
from core.execution_queue import mirror as execution_mirror
from cores.direct_work_engine import execution_package
from cores.direct_work_engine import workbank as workbank_module
from cores.direct_work_engine.models import (
    CompensationType,
    EligibilityStatus,
    EmploymentType,
    Opportunity,
    OpportunityCategory,
    OpportunityKind,
    PaymentMethod,
    WorkPlatform,
)
from cores.direct_work_engine.workbank import WorkBank, WorkItem

app = FastAPI()
app.include_router(router)
client = TestClient(app)


def _item(
    item_id: str,
    *,
    platform: str,
    category: str,
    reward: float,
    kind: str,
    compensation_type: str,
    status: str = "needs_access",
    ready: bool = False,
    reward_basis: str = "unknown",
    effort: float | None = None,
    eligibility_status: str = "FULLY_ELIGIBLE",
) -> WorkItem:
    return WorkItem(
        id=item_id,
        title=item_id.replace("-", " ").title(),
        platform=platform,
        category=category,
        reward=reward,
        barrier_score=85.0,
        employment_type="bounty" if kind in {"bounty", "competition"} else "microtask",
        kind=kind,
        compensation_type=compensation_type,
        status=status,
        ready_to_deliver=ready,
        url=f"https://{platform}.example/{item_id}",
        source=platform,
        source_ref=f"{platform}:{item_id}",
        payout_method="USDC" if platform != "outlier" else "UNKNOWN",
        eligibility_status=eligibility_status,
        reward_basis=reward_basis,
        estimated_time_hours=effort,
    )


def test_selector_does_not_treat_program_max_or_prize_pool_as_task_rewards(tmp_path) -> None:
    bank = WorkBank(tmp_path / "workbank.json")
    bank._items["oss-task"] = _item(
        "oss-task",
        platform="algora",
        category="dev_bounty",
        reward=180.0,
        kind="bounty",
        compensation_type="BOUNTY_REWARD",
        status="ready_to_deliver",
        ready=True,
        effort=3.0,
    )
    # Legacy state says ready; the current selector must still reclassify it.
    bank._items["security-program"] = _item(
        "security-program",
        platform="hackerone",
        category="bug_bounty",
        reward=500_000.0,
        kind="bounty",
        compensation_type="BOUNTY_REWARD",
        status="ready_to_deliver",
        ready=True,
        effort=30.0,
    )
    bank._items["audit-contest"] = _item(
        "audit-contest",
        platform="cantina",
        category="competitions",
        reward=2_000_000.0,
        kind="competition",
        compensation_type="UNKNOWN",
        status="research_required",
        effort=40.0,
    )
    bank._items["ai-evaluation"] = _item(
        "ai-evaluation",
        platform="outlier",
        category="ai_evaluation",
        reward=45.0,
        kind="task",
        compensation_type="TASK_REWARD",
        status="needs_access",
        effort=2.0,
    )

    report = bank.selection_report(limit=10)

    assert report["counts"] == {
        "ready_for_delivery": 1,
        "needs_access_task_reward": 0,
        "personal_assistance_tasks": 1,
        "security_program_leads": 1,
        "contest_prize_pools": 1,
        "reward_basis_review": 0,
    }
    assert report["next_action"] == {
        "type": "prepare_delivery",
        "item_id": "oss-task",
        "title": "Oss Task",
    }
    assert report["ready_for_delivery"][0]["individual_task_reward"] == 180.0
    assert report["security_program_leads"][0]["reward_basis"] == "program_max_payout"
    assert report["security_program_leads"][0]["individual_task_reward"] is None
    assert report["contest_prize_pools"][0]["reward_basis"] == "contest_prize_pool"
    assert report["contest_prize_pools"][0]["individual_task_reward"] is None
    assert report["security_program_leads"][0]["status"] == "research_required"
    assert report["security_program_leads"][0]["ready_to_deliver"] is False
    assert report["personal_assistance_tasks"][0]["id"] == "ai-evaluation"
    assert report["personal_assistance_tasks"][0]["individual_task_reward"] is None
    assert report["personal_assistance_tasks"][0]["personal_task_reward"] == 45.0
    assert report["personal_assistance_tasks"][0]["ownex_income_eligible"] is False
    assert report["personal_assistance_tasks"][0]["income_lane"] == "personal_assistance"
    assert bank.delivery_block_reason("ai-evaluation").startswith("Esta tarea pertenece al carril de asistencia personal")
    assert [item.id for item in bank.best_ready()] == ["oss-task"]
    assert bank.to_dict()["ready_to_deliver"] == 1


def test_daily_cycle_selects_task_amount_before_larger_program_ceiling(tmp_path, monkeypatch) -> None:
    class _Score:
        total = 95.0

    class _Scorer:
        def score(self, _opportunity):
            return _Score()

    class _StrictFilter:
        def reject(self, _opportunity):
            return []

    class _Bus:
        def publish(self, _event):
            return None

    monkeypatch.setattr(workbank_module, "ZeroBarrierScorer", _Scorer)
    monkeypatch.setattr(workbank_module, "StrictFilter", _StrictFilter)
    monkeypatch.setattr(workbank_module, "get_agent_bus", lambda: _Bus())
    monkeypatch.setattr(execution_mirror, "mirror_workbank_prepared", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(execution_package, "build_all_ready", lambda **_kwargs: {})

    program = Opportunity(
        id="program-max",
        title="Security program up to $500k",
        platform=WorkPlatform.HACKERONE,
        category=OpportunityCategory.BUG_BOUNTY,
        payment=500_000.0,
        payment_method=PaymentMethod.CRYPTO,
        remote=True,
        employment_type=EmploymentType.BOUNTY,
        kind=OpportunityKind.BOUNTY,
        compensation_type=CompensationType.BOUNTY_REWARD,
        estimated_time_hours=30.0,
    )
    task = Opportunity(
        id="funded-issue",
        title="Fix a funded OSS issue",
        platform=WorkPlatform.ALGORA,
        category=OpportunityCategory.DEV_BOUNTY,
        payment=180.0,
        payment_method=PaymentMethod.CRYPTO,
        remote=True,
        employment_type=EmploymentType.BOUNTY,
        kind=OpportunityKind.BOUNTY,
        compensation_type=CompensationType.BOUNTY_REWARD,
        eligibility_status="FULLY_ELIGIBLE",
        estimated_time_hours=3.0,
        url="https://github.com/acme/project/issues/123",
        source="algora",
        source_ref="algora:issue-123",
    )

    bank = WorkBank(tmp_path / "workbank.json")
    summary = bank.daily_cycle([program, task], target=1, success_floor=0.0)

    assert summary["new_items_added"] == 1
    assert bank.get_item("funded-issue") is not None
    assert bank.get_item("program-max") is None
    assert bank.get_item("funded-issue").reward_basis == "task_amount"


def test_workbank_recommendations_endpoint_returns_selection_report(tmp_path, monkeypatch) -> None:
    bank = WorkBank(tmp_path / "workbank.json")
    bank._items["issue"] = _item(
        "issue",
        platform="opire",
        category="dev_bounty",
        reward=75.0,
        kind="bounty",
        compensation_type="BOUNTY_REWARD",
        status="ready_to_deliver",
        ready=True,
        effort=1.5,
    )
    monkeypatch.setattr("api.routers.direct_work.get_workbank", lambda: bank)

    response = client.get("/direct-work/workbank/recommendations?limit=5")

    assert response.status_code == 200
    body = response.json()
    assert body["next_action"]["type"] == "prepare_delivery"
    assert body["ready_for_delivery"][0]["id"] == "issue"
    assert body["ready_for_delivery"][0]["reward_basis"] == "task_amount"


def test_legacy_contest_category_is_not_misclassified_as_security_program(tmp_path) -> None:
    bank = WorkBank(tmp_path / "workbank.json")
    bank._items["contest-legacy"] = _item(
        "contest-legacy",
        platform="cantina",
        category="bug_bounty",
        reward=250_000.0,
        kind="competition",
        compensation_type="UNKNOWN",
        status="ready_to_deliver",
        ready=True,
    )

    report = bank.selection_report()

    assert report["counts"]["contest_prize_pools"] == 1
    assert report["counts"]["security_program_leads"] == 0
    item = report["contest_prize_pools"][0]
    assert item["reward_basis"] == "contest_prize_pool"
    assert item["status"] == "research_required"
    assert item["ready_to_deliver"] is False


def test_program_max_cannot_be_prepared_or_marked_delivered(tmp_path, monkeypatch) -> None:
    import asyncio

    import pytest
    from fastapi import HTTPException

    from api.routers import direct_work

    bank = WorkBank(tmp_path / "workbank.json")
    bank._items["legacy-program"] = _item(
        "legacy-program",
        platform="hackerone",
        category="bug_bounty",
        reward=500_000.0,
        kind="bounty",
        compensation_type="BOUNTY_REWARD",
        status="ready_to_deliver",
        ready=True,
    )
    monkeypatch.setattr(direct_work, "get_workbank", lambda: bank)

    assert bank.delivery_block_reason("legacy-program")
    assert bank.mark_delivered("legacy-program") is False
    with pytest.raises(HTTPException) as prepare_error:
        asyncio.run(direct_work.direct_work_deliver_prepare("legacy-program"))
    assert prepare_error.value.status_code == 409
    with pytest.raises(HTTPException) as approve_error:
        asyncio.run(direct_work.direct_work_deliver_approve("legacy-program"))
    assert approve_error.value.status_code == 409
    with pytest.raises(HTTPException) as auto_error:
        asyncio.run(direct_work.direct_work_auto_submit("legacy-program"))
    assert auto_error.value.status_code == 409


def test_unknown_argentina_eligibility_never_enters_delivery_ready(tmp_path) -> None:
    bank = WorkBank(tmp_path / "workbank.json")
    bank._items["unverified-task"] = _item(
        "unverified-task",
        platform="algora",
        category="dev_bounty",
        reward=220.0,
        kind="bounty",
        compensation_type="BOUNTY_REWARD",
        status="ready_to_deliver",
        ready=True,
        eligibility_status="UNKNOWN",
    )

    report = bank.selection_report()
    item = report["needs_access_task_reward"][0]

    assert report["counts"]["ready_for_delivery"] == 0
    assert report["counts"]["needs_access_task_reward"] == 1
    assert report["next_action"]["type"] == "resolve_access"
    assert item["status"] == "needs_access"
    assert item["ready_to_deliver"] is False
    assert item["selectable_for_delivery"] is False
    assert bank.best_ready() == []
    assert "Argentina" in (bank.delivery_block_reason("unverified-task") or "")


def test_legacy_ineligible_workbank_item_is_blocked_and_not_recommended(tmp_path) -> None:
    bank = WorkBank(tmp_path / "workbank.json")
    bank._items["ineligible-legacy"] = _item(
        "ineligible-legacy",
        platform="algora",
        category="dev_bounty",
        reward=320.0,
        kind="bounty",
        compensation_type="BOUNTY_REWARD",
        status="ready_to_deliver",
        ready=True,
        eligibility_status="INELIGIBLE",
    )

    item = bank.get_item("ineligible-legacy")
    report = bank.selection_report()

    assert item is not None
    assert item.to_dict()["status"] == "blocked"
    assert report["counts"]["ready_for_delivery"] == 0
    assert report["counts"]["needs_access_task_reward"] == 0
    assert report["counts"]["reward_basis_review"] == 0
    assert bank.best_ready() == []
    assert "INELIGIBLE" in (bank.delivery_block_reason("ineligible-legacy") or "")


def test_daily_cycle_keeps_reward_task_needs_access_until_eligibility_evidence(tmp_path, monkeypatch) -> None:
    class _Score:
        total = 95.0

    class _Scorer:
        def score(self, _opportunity):
            return _Score()

    class _StrictFilter:
        def reject(self, _opportunity):
            return []

    class _Bus:
        def publish(self, _event):
            return None

    monkeypatch.setattr(workbank_module, "ZeroBarrierScorer", _Scorer)
    monkeypatch.setattr(workbank_module, "StrictFilter", _StrictFilter)
    monkeypatch.setattr(workbank_module, "get_agent_bus", lambda: _Bus())
    monkeypatch.setattr(execution_mirror, "mirror_workbank_prepared", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(execution_package, "build_all_ready", lambda **_kwargs: {})

    task = Opportunity(
        id="unverified-funded-issue",
        title="Funded issue with unverified payout eligibility",
        platform=WorkPlatform.ALGORA,
        category=OpportunityCategory.DEV_BOUNTY,
        payment=220.0,
        payment_method=PaymentMethod.CRYPTO,
        remote=True,
        employment_type=EmploymentType.BOUNTY,
        kind=OpportunityKind.BOUNTY,
        compensation_type=CompensationType.BOUNTY_REWARD,
        url="https://github.com/acme/project/issues/456",
        source="algora",
        source_ref="algora:issue-456",
    )
    bank = WorkBank(tmp_path / "workbank.json")
    ineligible_task = Opportunity(
        id="argentina-ineligible-issue",
        title="Issue without an Argentina payout path",
        platform=WorkPlatform.ALGORA,
        category=OpportunityCategory.DEV_BOUNTY,
        payment=320.0,
        payment_method=PaymentMethod.CRYPTO,
        remote=True,
        employment_type=EmploymentType.BOUNTY,
        kind=OpportunityKind.BOUNTY,
        compensation_type=CompensationType.BOUNTY_REWARD,
        eligibility_status=EligibilityStatus.INELIGIBLE,
    )
    summary = bank.daily_cycle([task, ineligible_task], target=2, success_floor=0.0)

    item = bank.get_item("unverified-funded-issue")
    assert item is not None
    assert summary["ready_to_deliver"] == 0
    assert item.status == "needs_access"
    assert item.ready_to_deliver is False
    assert "Argentina" in item.access_requirement
    assert bank.get_item("argentina-ineligible-issue") is None
    assert summary["rejected"]["argentina-ineligible-issue"] == ["ineligible_for_argentina_or_payout"]
