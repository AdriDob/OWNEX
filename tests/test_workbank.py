"""Tests for the Work Bank (autonomous production of zero-barrier jobs) and the Extension Evaluator."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.routers.direct_work import router
from cores.direct_work_engine.extension import ExtensionEvaluator
from cores.direct_work_engine.models import (
    EmploymentType,
    ExperienceLevel,
    Opportunity,
    OpportunityCategory,
    PaymentMethod,
    UserProfile,
    WorkPlatform,
)
from cores.direct_work_engine.workbank import WorkBank

app = FastAPI()
app.include_router(router)
client = TestClient(app)


def make_opp(**overrides) -> Opportunity:
    data = {
        "id": "op-1",
        "title": "Fix a public OSS issue",
        "platform": WorkPlatform.OPIRE,
        "category": OpportunityCategory.DEV_BOUNTY,
        "payment": 500.0,
        "payment_method": PaymentMethod.PAYPAL,
        "employment_type": EmploymentType.BOUNTY,
    }
    data.update(overrides)
    return Opportunity(**data)


class TestWorkBank:
    def test_daily_cycle_prepares_ready_items(self, tmp_path) -> None:
        bank = WorkBank(tmp_path / "workbank.json")
        summary = bank.daily_cycle([make_opp()], target=10)
        assert summary["new_items_added"] == 1
        assert summary["ready_to_deliver"] == 1
        item = bank.get_item("op-1")
        assert item is not None
        assert item.ready_to_deliver is True
        assert item.status == "ready_to_deliver"
        assert item.access_status == "public"
        assert item.deliverables
        assert "reward_reported: USD 500.00" in item.deliverables
        assert "terms_check_pending: revisar términos actuales y elegibilidad antes de enviar" in item.deliverables
        assert not any(entry.startswith("reward_verified:") for entry in item.deliverables)

    def test_reward_is_verified_only_with_explicit_payment_evidence(self, tmp_path) -> None:
        bank = WorkBank(tmp_path / "workbank.json")
        bank.daily_cycle([make_opp(id="verified-reward", payment_proven=True)], target=1)
        item = bank.get_item("verified-reward")
        assert item is not None
        assert "reward_verified: USD 500.00" in item.deliverables
        assert not any(entry.startswith("reward_reported:") for entry in item.deliverables)

    def test_program_catalog_is_never_marked_delivery_ready(self, tmp_path) -> None:
        bank = WorkBank(tmp_path / "workbank.json")
        program = make_opp(
            id="hackerone_program_acme",
            category=OpportunityCategory.BUG_BOUNTY,
            payment=0.0,
            metadata={
                "source_kind": "bounty_program",
                "reward_basis": "program_maximum_only",
                "maximum_reward_usd": 250000.0,
                "scope_status": "not_reviewed",
                "argentina_eligibility": "not_verified",
                "kyc_status": "unknown",
            },
        )

        summary = bank.daily_cycle([program], target=10)
        item = bank.get_item(program.id)

        assert summary["new_items_added"] == 1
        assert item is not None
        assert item.reward == 0.0
        assert item.kind == "bounty"
        assert item.status == "needs_access"
        assert item.access_status == "needs_manual_setup"
        assert item.ready_to_deliver is False
        assert any("program_discovery:" in entry for entry in item.deliverables)
        assert any("scope_review_pending:" in entry for entry in item.deliverables)
        assert any("eligibility_review_pending:" in entry for entry in item.deliverables)
        assert any("human_submission_required:" in entry for entry in item.deliverables)
        assert bank.best_ready() == []

    def test_new_program_metadata_revokes_a_stale_ready_bounty_item(self, tmp_path) -> None:
        bank = WorkBank(tmp_path / "workbank.json")
        old_catalog_view = make_opp(
            id="hackerone_acme",
            platform=WorkPlatform.HACKERONE,
            category=OpportunityCategory.BUG_BOUNTY,
            payment=3000.0,
        )
        bank.daily_cycle([old_catalog_view], target=10)
        previously_ready = bank.get_item("hackerone_acme")
        assert previously_ready is not None
        assert previously_ready.ready_to_deliver is True
        original_created_at = previously_ready.created_at

        newly_verified_as_catalog = make_opp(
            id="hackerone_acme",
            platform=WorkPlatform.HACKERONE,
            category=OpportunityCategory.BUG_BOUNTY,
            payment=0.0,
            metadata={
                "source_kind": "bounty_program",
                "reward_basis": "program_maximum_only",
                "maximum_reward_usd": 250000.0,
                "scope_status": "not_reviewed",
                "argentina_eligibility": "not_verified",
                "kyc_status": "unknown",
            },
        )
        bank.daily_cycle(
            [newly_verified_as_catalog],
            target=10,
            profile=UserProfile(name="Reviewer"),
            success_floor=0.4,
        )

        item = bank.get_item("hackerone_acme")
        assert item is not None
        assert item.created_at == original_created_at
        assert item.reward == 0.0
        assert item.status == "needs_access"
        assert item.access_status == "needs_manual_setup"
        assert item.ready_to_deliver is False
        assert bank.best_ready() == []

    def test_needs_access_is_flagged_for_manual_platforms(self, tmp_path) -> None:
        bank = WorkBank(tmp_path / "workbank.json")
        bank.daily_cycle([make_opp(id="op-f", platform=WorkPlatform.FREELANCER)], target=10)
        item = bank.get_item("op-f")
        assert item is not None
        assert item.status == "needs_access"
        assert item.ready_to_deliver is False
        assert "perfil" in item.access_requirement.lower()
        assert bank.needs_access()

    def test_zero_barrier_filter_excludes_gated(self, tmp_path) -> None:
        bank = WorkBank(tmp_path / "workbank.json")
        gated = make_opp(
            id="op-hard",
            payment=5000.0,
            experience_required=ExperienceLevel.SENIOR,
            portfolio_required=True,
            interview_required=True,
            technical_test_required=True,
            registration_required=True,
            remote=False,
            payment_method=PaymentMethod.GIFT_CARD,
            time_to_payout_days=90,
            employment_type=EmploymentType.FULL_TIME,
        )
        summary = bank.daily_cycle([gated], target=10)
        assert summary["eligible_zero_barrier"] == 0
        assert bank.get_item("op-hard") is None

    def test_success_floor_drops_low_success_work_with_profile(self, tmp_path) -> None:
        bank = WorkBank(tmp_path / "workbank.json")
        low = make_opp(
            id="op-low",
            payment=3000.0,
            experience_required=ExperienceLevel.SENIOR,
            portfolio_required=True,
            interview_required=True,
        )
        profile = UserProfile(
            name="Tester",
            skills={"python"},
            platform_success_rates={"opire": 0.2},
            category_success_rates={OpportunityCategory.DEV_BOUNTY: 0.2},
        )
        summary = bank.daily_cycle([low], target=10, profile=profile, success_floor=0.4)
        assert summary["success_floor_rejected"] == 1
        assert bank.get_item("op-low") is None

    def test_success_floor_is_noop_without_profile(self, tmp_path) -> None:
        bank = WorkBank(tmp_path / "workbank.json")
        low = make_opp(
            id="op-lp",
            payment=3000.0,
            experience_required=ExperienceLevel.SENIOR,
            portfolio_required=True,
            interview_required=True,
        )
        summary = bank.daily_cycle([low], target=10)
        assert summary["success_floor_rejected"] == 0
        assert bank.get_item("op-lp") is not None

    def test_best_ready_orders_by_reward(self, tmp_path) -> None:
        bank = WorkBank(tmp_path / "workbank.json")
        bank.daily_cycle([make_opp(id="op-a", payment=100.0), make_opp(id="op-b", payment=900.0)], target=10)
        best = bank.best_ready(limit=10)
        assert best[0].id == "op-b"
        assert best[0].reward == 900.0

    def test_persistence_survives_restart(self, tmp_path) -> None:
        path = tmp_path / "workbank.json"
        WorkBank(path).daily_cycle([make_opp()], target=10)
        reloaded = WorkBank(path)
        item = reloaded.get_item("op-1")
        assert item is not None
        assert item.ready_to_deliver is True

    def test_mark_delivered(self, tmp_path) -> None:
        bank = WorkBank(tmp_path / "workbank.json")
        bank.daily_cycle([make_opp()], target=10)
        assert bank.mark_delivered("op-1") is True
        item = bank.get_item("op-1")
        assert item is not None
        assert item.status == "delivered"
        assert item.ready_to_deliver is False

    def test_daily_cycle_defaults_to_daily_goal(self, tmp_path) -> None:
        from cores.direct_work_engine.workbank import TARGETS

        assert TARGETS == {"daily": 10, "weekly": 100, "monthly": 1000}
        bank = WorkBank(tmp_path / "workbank.json")
        summary = bank.daily_cycle([make_opp()])
        assert summary["new_items_added"] == 1

    def test_weekly_and_monthly_ranking(self, tmp_path) -> None:
        bank = WorkBank(tmp_path / "workbank.json")
        bank.daily_cycle([make_opp(id=f"op-{i}", payment=float(i + 4)) for i in range(1, 16)], target=20)
        weekly = bank.best_weekly()
        monthly = bank.best_monthly()
        assert len(weekly) == 15
        assert weekly[0].id == "op-15"
        assert len(monthly) == 15
        assert monthly[0].reward == 19.0

    def test_progress_tracks_targets(self, tmp_path) -> None:
        bank = WorkBank(tmp_path / "workbank.json")
        bank.daily_cycle([make_opp()], target=10)
        progress = bank.progress()
        assert progress["daily"]["target"] == 10
        assert progress["daily"]["achieved"] == 1
        assert progress["monthly"]["pct"] == 0.1

    def test_run_daily_cycle_scheduler_entry(self, tmp_path) -> None:
        from cores.direct_work_engine import workbank as wb_module

        wb_module._workbank = WorkBank(tmp_path / "wb_sched.json")
        summary = wb_module.run_daily_cycle(target=5, opportunities=[make_opp()])
        assert summary["new_items_added"] == 1
        assert summary["ready_to_deliver"] == 1


class TestSchedulerJob:
    def test_direct_work_job_registered(self) -> None:
        from core.scheduler.jobs import get_all_jobs

        jobs = get_all_jobs()
        assert "direct_work" in jobs
        ids = [j.job_id for j in jobs["direct_work"]]
        assert "work_bank_daily_cycle" in ids
        handler = [j.handler for j in jobs["direct_work"] if j.job_id == "work_bank_daily_cycle"][0]
        assert handler == "cores.direct_work_engine.workbank:run_daily_cycle"


class TestExtensionEvaluator:
    def test_aligned_proposal_is_approved(self) -> None:
        proposal = ExtensionEvaluator().evaluate(
            "Adapters PayPal",
            "Conectar la plataforma PayPal para cobrar pagos y sincronizar ingresos automáticamente",
        )
        assert proposal.recommendation == "approve"
        assert proposal.value_score >= 0.45

    def test_duplicate_capability_is_declined(self) -> None:
        proposal = ExtensionEvaluator().evaluate("Discover engine", "Otro motor para descubrir oportunidades")
        assert proposal.recommendation == "decline"
        assert proposal.duplicates_existing is True

    def test_reasoning_is_human_readable(self) -> None:
        proposal = ExtensionEvaluator().evaluate("Algo", "descripción")
        assert proposal.reasoning
        assert "aprobación" in proposal.reasoning[-1]


class TestWorkBankApi:
    def test_cycle_and_state_endpoints(self, tmp_path) -> None:
        from unittest.mock import patch

        from cores.direct_work_engine.workbank import WorkBank

        with patch("api.routers.direct_work.get_workbank", return_value=WorkBank(tmp_path / "wb_api.json")):
            cycle = client.post(
                "/direct-work/workbank/cycle",
                json={
                    "opportunities": [_opp_dict(make_opp())],
                    "target": 10,
                },
            )
            assert cycle.status_code == 200
            body = cycle.json()
            assert body["new_items_added"] == 1
            state = client.get("/direct-work/workbank")
            assert state.status_code == 200
            assert state.json()["ready_to_deliver"] == 1
            assert "targets" in state.json()
            assert state.json()["targets"]["daily"]["target"] == 10
            assert state.json()["targets"]["weekly"]["target"] == 100
            assert state.json()["targets"]["monthly"]["target"] == 1000

    def test_extensions_evaluate_endpoint(self) -> None:
        response = client.post(
            "/direct-work/extensions/evaluate",
            json={"name": "Conector Stripe", "description": "Cobrar pagos internacionales y sincronizar ingresos"},
        )
        assert response.status_code == 200
        body = response.json()
        assert "recommendation" in body
        assert body["reasoning"]


def _opp_dict(opp: Opportunity) -> dict:
    from dataclasses import asdict

    return asdict(opp)
