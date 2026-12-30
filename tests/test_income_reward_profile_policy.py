"""Bounty-first income profile policy for OWNEX."""

from __future__ import annotations

from api.routers.direct_work import _income_max_profile
from cores.direct_work_engine.models import (
    CompensationType,
    EmploymentType,
    Opportunity,
    OpportunityCategory,
    OpportunityKind,
    PaymentMethod,
    WorkPlatform,
)
from cores.direct_work_engine.recommendation import IntelligentRecommender


def _opportunity(
    item_id: str,
    *,
    category: OpportunityCategory,
    employment_type: EmploymentType,
    kind: OpportunityKind,
    compensation_type: CompensationType,
) -> Opportunity:
    return Opportunity(
        id=item_id,
        title=item_id.replace("-", " ").title(),
        platform=WorkPlatform.OPIRE,
        category=category,
        payment=250.0,
        currency="USD",
        payment_method=PaymentMethod.CRYPTO,
        remote=True,
        employment_type=employment_type,
        kind=kind,
        compensation_type=compensation_type,
    )


def test_default_income_profile_is_bounty_first_and_excludes_personal_ai_evaluation() -> None:
    profile = _income_max_profile(None)

    assert OpportunityKind.JOB in profile.excluded_kinds
    assert {
        EmploymentType.FULL_TIME,
        EmploymentType.PART_TIME,
        EmploymentType.CONTRACT,
        EmploymentType.FREELANCE,
        EmploymentType.PROJECT,
        EmploymentType.RETAINER,
    } <= set(profile.excluded_employment_types)
    assert {
        OpportunityCategory.DATA_ANNOTATION,
        OpportunityCategory.SYNTHETIC_DATA,
        OpportunityCategory.AI_EVALUATION,
    } <= set(profile.excluded_categories)
    assert OpportunityCategory.AI_EVALUATION not in profile.preferred_categories
    assert {
        OpportunityCategory.BUG_BOUNTY,
        OpportunityCategory.DEV_BOUNTY,
        OpportunityCategory.SECURITY_RESEARCH,
        OpportunityCategory.OSS_BOUNTIES,
        OpportunityCategory.BACKEND,
        OpportunityCategory.INFRASTRUCTURE,
        OpportunityCategory.DEVOPS,
        OpportunityCategory.API_DEVELOPMENT,
        OpportunityCategory.SDK_DEVELOPMENT,
        OpportunityCategory.SMART_CONTRACTS,
        OpportunityCategory.AI_ENGINEERING,
        OpportunityCategory.ML_ENGINEERING,
        OpportunityCategory.LLM_ENGINEERING,
        OpportunityCategory.PROMPT_ENGINEERING,
    } <= set(profile.preferred_categories)


def test_recommender_keeps_reward_work_and_drops_jobs_freelance_and_personal_ai() -> None:
    profile = _income_max_profile(None)
    opportunities = [
        _opportunity(
            "full-time-role",
            category=OpportunityCategory.BACKEND,
            employment_type=EmploymentType.FULL_TIME,
            kind=OpportunityKind.JOB,
            compensation_type=CompensationType.SALARY_MONTHLY,
        ),
        _opportunity(
            "freelance-contract",
            category=OpportunityCategory.BACKEND,
            employment_type=EmploymentType.FREELANCE,
            kind=OpportunityKind.OTHER,
            compensation_type=CompensationType.UNKNOWN,
        ),
        _opportunity(
            "ai-evaluation-task",
            category=OpportunityCategory.AI_EVALUATION,
            employment_type=EmploymentType.MICROTASK,
            kind=OpportunityKind.TASK,
            compensation_type=CompensationType.TASK_REWARD,
        ),
        _opportunity(
            "infrastructure-bounty",
            category=OpportunityCategory.INFRASTRUCTURE,
            employment_type=EmploymentType.BOUNTY,
            kind=OpportunityKind.BOUNTY,
            compensation_type=CompensationType.BOUNTY_REWARD,
        ),
        _opportunity(
            "oss-task",
            category=OpportunityCategory.OSS_BOUNTIES,
            employment_type=EmploymentType.OPEN_CALL,
            kind=OpportunityKind.BOUNTY,
            compensation_type=CompensationType.BOUNTY_REWARD,
        ),
        _opportunity(
            "legacy-contract-bounty",
            category=OpportunityCategory.BACKEND,
            employment_type=EmploymentType.CONTRACT,
            kind=OpportunityKind.BOUNTY,
            compensation_type=CompensationType.BOUNTY_REWARD,
        ),
    ]

    filtered = IntelligentRecommender()._apply_profile_filter(opportunities, profile)

    assert [item.id for item in filtered] == [
        "infrastructure-bounty",
        "oss-task",
        "legacy-contract-bounty",
    ]


def test_workbank_cycle_applies_the_same_exclusions(tmp_path, monkeypatch) -> None:
    from cores.direct_work_engine import workbank as workbank_module
    from cores.direct_work_engine.workbank import WorkBank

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

    from core.execution_queue import mirror as execution_mirror
    from cores.direct_work_engine import execution_package

    monkeypatch.setattr(execution_mirror, "mirror_workbank_prepared", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(execution_package, "build_all_ready", lambda **_kwargs: {})

    profile = _income_max_profile(None)
    opportunities = [
        _opportunity(
            "full-time-role",
            category=OpportunityCategory.BACKEND,
            employment_type=EmploymentType.FULL_TIME,
            kind=OpportunityKind.JOB,
            compensation_type=CompensationType.SALARY_MONTHLY,
        ),
        _opportunity(
            "freelance-contract",
            category=OpportunityCategory.BACKEND,
            employment_type=EmploymentType.FREELANCE,
            kind=OpportunityKind.OTHER,
            compensation_type=CompensationType.UNKNOWN,
        ),
        _opportunity(
            "data-annotation-task",
            category=OpportunityCategory.DATA_ANNOTATION,
            employment_type=EmploymentType.MICROTASK,
            kind=OpportunityKind.TASK,
            compensation_type=CompensationType.TASK_REWARD,
        ),
        _opportunity(
            "ai-evaluation-task",
            category=OpportunityCategory.AI_EVALUATION,
            employment_type=EmploymentType.MICROTASK,
            kind=OpportunityKind.TASK,
            compensation_type=CompensationType.TASK_REWARD,
        ),
        _opportunity(
            "infrastructure-bounty",
            category=OpportunityCategory.INFRASTRUCTURE,
            employment_type=EmploymentType.BOUNTY,
            kind=OpportunityKind.BOUNTY,
            compensation_type=CompensationType.BOUNTY_REWARD,
        ),
    ]

    bank = WorkBank(tmp_path / "workbank.json")
    summary = bank.daily_cycle(opportunities, target=10, profile=profile, success_floor=0.0)

    assert summary["eligible_zero_barrier"] == 1
    assert summary["new_items_added"] == 1
    assert bank.get_item("infrastructure-bounty") is not None
    assert bank.get_item("full-time-role") is None
    assert bank.get_item("freelance-contract") is None
    assert bank.get_item("data-annotation-task") is None
    assert bank.get_item("ai-evaluation-task") is None
