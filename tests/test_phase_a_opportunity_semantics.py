"""Phase A — canonical opportunity semantics.

Covers: JOB/TASK/BOUNTY/COMPETITION/OTHER classification, compensation types,
eligibility states (UNKNOWN never auto-promotes), the Get on Board adapter
(candidate_to_opportunity), and WorkBank routing (jobs -> ready_to_apply,
never ready_to_deliver).
"""

from __future__ import annotations

from cores.direct_work_engine.models import (
    CompensationType,
    EligibilityStatus,
    EmploymentType,
    Opportunity,
    OpportunityCategory,
    OpportunityKind,
    WorkPlatform,
)
from cores.direct_work_engine.workbank import WorkBank
from cores.opportunity.job_feeds import candidate_to_opportunity


def _gob_job(**attrs) -> dict:
    base = {
        "id": "gob-1",
        "attributes": {
            "title": "Backend Engineer",
            "remote": True,
            "countries": ["Argentina"],
            "employment_type": "full_time",
            "min_salary": 2000,
            "max_salary": 3500,
            "currency": "USD",
            "lang": "es",
        },
        "links": {"public_url": "https://getonbrd.com/jobs/1"},
    }
    base["attributes"].update(attrs)
    return base


class TestCanonicalEnums:
    def test_kind_values(self):
        assert {k.value for k in OpportunityKind} == {"job", "task", "bounty", "competition", "other"}

    def test_compensation_values(self):
        assert {c.value for c in CompensationType} == {
            "SALARY_MONTHLY",
            "HOURLY_COMPENSATION",
            "TASK_REWARD",
            "BOUNTY_REWARD",
            "PROJECT_BUDGET",
            "RECURRING_REVENUE",
            "UNKNOWN",
        }

    def test_eligibility_values(self):
        assert {e.value for e in EligibilityStatus} == {
            "FULLY_ELIGIBLE",
            "CONDITIONAL",
            "UNKNOWN",
            "INELIGIBLE",
        }

    def test_invalid_strings_coerce_to_unknown_other(self):
        opp = Opportunity(
            id="x",
            title="t",
            platform=WorkPlatform.OTHER,
            category=OpportunityCategory.BACKEND,
            compensation_type="NOT_A_TYPE",
            eligibility_status="MAYBE",
            kind="weird",
        )
        assert opp.compensation_type == CompensationType.UNKNOWN
        assert opp.eligibility_status == EligibilityStatus.UNKNOWN
        assert opp.kind == OpportunityKind.OTHER


class TestDeriveKind:
    def _opp(self, employment_type=EmploymentType.CONTRACT, compensation=CompensationType.UNKNOWN, category=OpportunityCategory.BACKEND):
        return Opportunity(
            id="k",
            title="t",
            platform=WorkPlatform.OTHER,
            category=category,
            employment_type=employment_type,
            compensation_type=compensation,
        )

    def test_job_kinds(self):
        for et in (EmploymentType.FULL_TIME, EmploymentType.PART_TIME, EmploymentType.CONTRACT, EmploymentType.FREELANCE):
            assert self._opp(employment_type=et).derive_kind() == OpportunityKind.JOB

    def test_bounty(self):
        assert self._opp(employment_type=EmploymentType.BOUNTY).derive_kind() == OpportunityKind.BOUNTY
        assert self._opp(compensation=CompensationType.BOUNTY_REWARD).derive_kind() == OpportunityKind.BOUNTY

    def test_competition(self):
        assert self._opp(employment_type=EmploymentType.CHALLENGE).derive_kind() == OpportunityKind.COMPETITION
        assert self._opp(category=OpportunityCategory.COMPETITIONS).derive_kind() == OpportunityKind.COMPETITION

    def test_task(self):
        assert self._opp(employment_type=EmploymentType.MICROTASK).derive_kind() == OpportunityKind.TASK
        assert self._opp(compensation=CompensationType.TASK_REWARD).derive_kind() == OpportunityKind.TASK

    def test_unclassified_stays_other(self):
        # employment_type=None (fuente no lo informó) nunca se promueve a JOB
        assert self._opp(employment_type=None).derive_kind() == OpportunityKind.OTHER

    def test_ambiguous_contract_with_reward_money_stays_other(self):
        # CONTRACT (puede ser default) + comp UNKNOWN + payment>0 = ambiguo:
        # el dinero parece recompensa, no salario → OTHER, nunca JOB adivinado.
        opp = self._opp(employment_type=EmploymentType.CONTRACT)
        opp.payment = 250.0
        assert opp.derive_kind() == OpportunityKind.OTHER

    def test_contract_without_money_is_job(self):
        opp = self._opp(employment_type=EmploymentType.CONTRACT)
        assert opp.payment == 0.0
        assert opp.derive_kind() == OpportunityKind.JOB

    def test_salary_comp_implies_job_regardless_of_et(self):
        opp = self._opp(employment_type=None, compensation=CompensationType.SALARY_MONTHLY)
        assert opp.derive_kind() == OpportunityKind.JOB

    def test_explicit_kind_wins(self):
        opp = self._opp(employment_type=EmploymentType.BOUNTY)
        opp.kind = OpportunityKind.JOB
        assert opp.derive_kind() == OpportunityKind.JOB


class TestGetOnBoardAdapter:
    def test_salary_job_is_job_not_reward(self):
        opp = candidate_to_opportunity(_gob_job())
        assert opp is not None
        assert opp.kind == OpportunityKind.JOB
        assert opp.derive_kind() == OpportunityKind.JOB
        assert opp.compensation_type == CompensationType.SALARY_MONTHLY
        # monthly salary must NOT become a one-time payment reward
        assert opp.payment == 0.0
        assert opp.metadata["salary_max"] == 3500
        assert opp.metadata["currency"] == "USD"
        assert opp.platform == WorkPlatform.GET_ON_BOARD
        assert opp.source == "getonbrd"
        assert opp.payment_proven is False

    def test_bounty_maps_reward_and_kind(self):
        opp = candidate_to_opportunity(_gob_job(employment_type="bounty", min_salary=50, max_salary=150, countries=["Worldwide"]))
        assert opp.compensation_type == CompensationType.BOUNTY_REWARD
        assert opp.kind == OpportunityKind.BOUNTY
        assert opp.payment == 150.0
        assert opp.category == OpportunityCategory.BUG_BOUNTY

    def test_partial_data_stays_unknown(self):
        opp = candidate_to_opportunity({"attributes": {"title": "Mystery"}, "links": {}})
        assert opp.compensation_type == CompensationType.UNKNOWN
        assert opp.eligibility_status == EligibilityStatus.UNKNOWN
        assert opp.payment == 0.0
        assert opp.id.startswith("gob-")  # deterministic fallback id

    def test_duplicate_input_same_id(self):
        job = _gob_job()
        del job["id"]
        a = candidate_to_opportunity(job)
        b = candidate_to_opportunity(dict(job))
        assert a.id == b.id  # idempotent: hash of url+title

    def test_unknown_country_never_fully_eligible(self):
        opp = candidate_to_opportunity(_gob_job(countries=[], remote_zone=None))
        assert opp.eligibility_status in (EligibilityStatus.UNKNOWN, EligibilityStatus.CONDITIONAL)
        assert opp.eligibility_status != EligibilityStatus.FULLY_ELIGIBLE

    def test_excluded_country_ineligible(self):
        opp = candidate_to_opportunity(_gob_job(countries=["United States"], remote_zone="US only"))
        assert opp.eligibility_status == EligibilityStatus.INELIGIBLE

    def test_argentina_latam_conditional(self):
        opp = candidate_to_opportunity(_gob_job(countries=["Latam"]))
        assert opp.eligibility_status == EligibilityStatus.CONDITIONAL

    def test_remote_false_ineligible(self):
        opp = candidate_to_opportunity(_gob_job(remote=False))
        assert opp.eligibility_status == EligibilityStatus.INELIGIBLE

    def test_missing_remote_not_ineligible(self):
        job = _gob_job()
        del job["attributes"]["remote"]
        opp = candidate_to_opportunity(job)
        assert opp.eligibility_status != EligibilityStatus.INELIGIBLE

    def test_unknown_language_preserved_empty(self):
        job = _gob_job()
        del job["attributes"]["lang"]
        opp = candidate_to_opportunity(job)
        assert opp.language_required == ""

    def test_invalid_input_returns_none(self):
        assert candidate_to_opportunity(None) is None
        assert candidate_to_opportunity({}) is None
        assert candidate_to_opportunity({"attributes": {}}) is None

    def test_salary_range_preserved_in_metadata(self):
        opp = candidate_to_opportunity(_gob_job(min_salary=1500, max_salary=4000))
        assert opp.metadata["salary_min"] == 1500
        assert opp.metadata["salary_max"] == 4000
        assert "argentina" in opp.metadata["countries"]


class TestWorkBankRouting:
    def _bank(self, tmp_path):
        return WorkBank(store_path=tmp_path / "wb.json")

    def _job_opp(self):
        return candidate_to_opportunity(_gob_job())

    def test_job_routes_to_ready_to_apply(self, tmp_path):
        bank = self._bank(tmp_path)
        result = bank.daily_cycle([self._job_opp()], target=5)
        item = bank._items["gob-1"]
        assert item.kind == "job"
        assert item.status == "ready_to_apply"
        assert item.ready_to_deliver is False
        assert "ready_to_apply" not in result.get("rejected", {})

    def test_bounty_routes_to_delivery_not_apply(self, tmp_path):
        bank = self._bank(tmp_path)
        opp = candidate_to_opportunity(_gob_job(employment_type="bounty", min_salary=50, max_salary=150, countries=["Worldwide"]))
        bank.daily_cycle([opp], target=5)
        item = bank._items[opp.id]
        assert item.kind == "bounty"
        assert item.status != "ready_to_apply"

    def test_job_never_ready_to_deliver(self, tmp_path):
        bank = self._bank(tmp_path)
        bank.daily_cycle([self._job_opp()], target=5)
        for item in bank._items.values():
            if item.kind == "job":
                assert item.ready_to_deliver is False
                assert item.status != "ready_to_deliver"

    def test_persistence_roundtrip_kind(self, tmp_path):
        bank = self._bank(tmp_path)
        bank.daily_cycle([self._job_opp()], target=5)
        bank2 = self._bank(tmp_path)
        assert bank2._items["gob-1"].kind == "job"
        assert bank2._items["gob-1"].status == "ready_to_apply"

    def test_persistence_preserves_salary_semantics(self, tmp_path):
        """Opportunity → WorkItem → workbank.json → WorkItem keeps salary range,
        compensation type, eligibility and provenance — not just reward=0."""
        bank = self._bank(tmp_path)
        bank.daily_cycle([self._job_opp()], target=5)
        bank2 = self._bank(tmp_path)
        item = bank2._items["gob-1"]
        assert item.kind == "job"
        assert item.compensation_type == "SALARY_MONTHLY"
        assert item.eligibility_status == "CONDITIONAL"
        assert item.salary_min == 2000
        assert item.salary_max == 3500
        assert item.currency == "USD"
        assert item.source == "getonbrd"
        assert item.reward == 0.0  # salary is NOT a task reward

    def test_historical_items_without_kind_stay_unclassified(self, tmp_path):
        """Legacy workbank.json rows lacking `kind` load as 'other' — visible,
        not silently dropped."""
        import json

        path = tmp_path / "wb.json"
        path.write_text(
            json.dumps(
                {
                    "items": [
                        {
                            "id": "old-1",
                            "title": "Legacy",
                            "platform": "algora",
                            "category": "dev_bounty",
                            "reward": 100.0,
                            "barrier_score": 50.0,
                            "employment_type": "bounty",
                            "status": "ready_to_deliver",
                            "ready_to_deliver": True,
                            "deliverables": ["x"],
                        }
                    ]
                }
            )
        )
        bank = self._bank(tmp_path)
        item = bank._items["old-1"]
        assert item.kind == "other"
        assert item.status == "ready_to_deliver"  # unchanged, not hidden


class TestWorkItemGeographyAndProvenance:
    """country / remote / source_ref sobreviven Opportunity → JSON → reload."""

    def _bank(self, tmp_path):
        return WorkBank(store_path=tmp_path / "wb.json")

    def test_full_roundtrip_preserves_geo_and_provenance(self, tmp_path):
        bank = self._bank(tmp_path)
        bank.daily_cycle([candidate_to_opportunity(_gob_job())], target=5)
        bank2 = self._bank(tmp_path)
        item = bank2._items["gob-1"]
        assert item.country == "argentina"
        assert item.remote is True
        assert item.source_ref == "https://getonbrd.com/jobs/1"
        assert item.url == "https://getonbrd.com/jobs/1"

    def test_remote_true_and_none_preserved_via_pipeline(self, tmp_path):
        # remote=True pasa el pipeline; remote=None (no informado) también —
        # unknown no es hard-reject, queda UNKNOWN en elegibilidad.
        for tag, mutate in [("t", lambda j: None), ("n", lambda j: j["attributes"].pop("remote"))]:
            d = tmp_path / f"wb-{tag}.json"
            bank = WorkBank(store_path=d)
            job = _gob_job()
            mutate(job)
            opp = candidate_to_opportunity(job)
            bank.daily_cycle([opp], target=5)
            item = WorkBank(store_path=d)._items[opp.id]
            assert item.remote is (True if tag == "t" else None)

    def test_remote_false_preserved_at_persistence_layer(self, tmp_path):
        # remote=False nunca llega por daily_cycle (not_remote hard-reject —
        # correcto), pero si existe en storage debe recargar como False exacto.
        import json

        d = tmp_path / "wb-f.json"
        d.write_text(
            json.dumps(
                {
                    "items": [
                        {
                            "id": "onsite-1",
                            "title": "Onsite",
                            "platform": "x",
                            "category": "backend",
                            "reward": 0.0,
                            "barrier_score": 50.0,
                            "employment_type": "contract",
                            "kind": "job",
                            "remote": False,
                            "status": "ready_to_apply",
                        }
                    ]
                }
            )
        )
        item = WorkBank(store_path=d)._items["onsite-1"]
        assert item.remote is False

    def test_country_absent_stays_none(self, tmp_path):
        bank = self._bank(tmp_path / "a")
        job = _gob_job(countries=[], remote_zone=None)
        opp = candidate_to_opportunity(job)
        bank.daily_cycle([opp], target=5)
        item = WorkBank(store_path=tmp_path / "a" / "wb.json")._items[opp.id]
        assert item.country is None  # no inferido

    def test_source_ref_absent_stays_none(self, tmp_path):
        bank = self._bank(tmp_path)
        job = _gob_job()
        job["links"] = {}
        opp = candidate_to_opportunity(job)
        bank.daily_cycle([opp], target=5)
        item = WorkBank(store_path=tmp_path / "wb.json")._items[opp.id]
        assert item.source_ref is None
        assert item.source == "getonbrd"  # source siempre conocido (adapter)

    def test_legacy_items_load_new_fields_as_none(self, tmp_path):
        import json

        path = tmp_path / "wb.json"
        path.write_text(
            json.dumps(
                {
                    "items": [
                        {
                            "id": "old-2",
                            "title": "Legacy",
                            "platform": "algora",
                            "category": "dev_bounty",
                            "reward": 50.0,
                            "barrier_score": 60.0,
                            "employment_type": "bounty",
                            "status": "ready_to_deliver",
                            "ready_to_deliver": True,
                            "deliverables": ["x"],
                        }
                    ]
                }
            )
        )
        bank = self._bank(tmp_path)
        item = bank._items["old-2"]
        assert item.country is None
        assert item.remote is None
        assert item.source_ref is None
        assert item.kind == "other"
        assert item.status == "ready_to_deliver"


class TestRemoteAndPaymentTruth:
    def test_remote_none_preserved_not_fabricated(self):
        job = _gob_job()
        del job["attributes"]["remote"]
        opp = candidate_to_opportunity(job)
        assert opp.remote is None  # unknown stays unknown in the model too

    def test_remote_explicit_false_preserved(self):
        opp = candidate_to_opportunity(_gob_job(remote=False))
        assert opp.remote is False

    def test_international_payment_other_method_stays_none(self):
        opp = candidate_to_opportunity(_gob_job())
        assert opp.payment_method.value == "other"
        assert opp.international_payment is None  # rail desconocido, no False

    def test_international_payment_known_method_inferred(self):
        from cores.direct_work_engine.models import Opportunity, OpportunityCategory, PaymentMethod, WorkPlatform

        opp = Opportunity(
            id="p",
            title="t",
            platform=WorkPlatform.OTHER,
            category=OpportunityCategory.BACKEND,
            payment_method=PaymentMethod.PAYPAL,
        )
        assert opp.international_payment is True
