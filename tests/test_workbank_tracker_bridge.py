"""TD-22 bridge tests: WorkBank ready_to_apply → job_tracker.

Isolation: job_tracker._store_path is monkeypatched to a tmp file so the
real tracker.json is never touched. WorkBank uses an explicit tmp path.
"""

from __future__ import annotations

import pytest

from cores.direct_work_engine.workbank import WorkBank
from cores.opportunity.job_feeds import candidate_to_opportunity
from cores.opportunity.workbank_tracker import sync_ready_to_apply, work_item_to_job


def _gob_job(**attrs):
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


@pytest.fixture()
def tracker_tmp(tmp_path, monkeypatch):
    """Point job_tracker at a temp store — never the real tracker.json."""
    from cores.opportunity import job_tracker

    target = tmp_path / "tracker.json"
    monkeypatch.setattr(job_tracker, "_store_path", lambda: target)
    return target


def _bank_with_job(tmp_path):
    bank = WorkBank(tmp_path / "workbank.json")
    bank.daily_cycle([candidate_to_opportunity(_gob_job())], target=5)
    return bank


class TestWorkItemToJob:
    def test_preserves_identity_and_economics(self, tmp_path):
        bank = _bank_with_job(tmp_path)
        item = next(iter(bank._items.values()))
        job = work_item_to_job(item)

        assert job["workbank_id"] == item.id
        assert job["kind"] == "job"
        assert job["title"] == item.title
        assert job["url"] == "https://getonbrd.com/jobs/1"
        assert job["source"] == "getonbrd"
        assert job["country"] == "argentina"
        assert job["remote"] is True
        assert job["salary_min"] == 2000 and job["salary_max"] == 3500
        assert job["currency"] == "USD"
        assert job["detected_at"] == item.created_at
        ev = job["evidence"]
        assert ev["workbank_id"] == item.id
        assert ev["eligibility_status"] == item.eligibility_status


class TestSyncReadyToApply:
    def test_registers_job_at_saved_status(self, tmp_path, tracker_tmp):
        from cores.opportunity import job_tracker

        bank = _bank_with_job(tmp_path)
        report = sync_ready_to_apply(bank)

        assert report["scanned"] == 1
        assert report["synced"] == 1
        assert report["already_tracked"] == 0
        assert report["entries"][0]["tracker_status"] == "saved"

        jobs = job_tracker.list_jobs()
        assert len(jobs) == 1
        assert jobs[0]["job"]["workbank_id"] == report["entries"][0]["workbank_id"]
        # Human gate: never auto-advances past "saved".
        assert jobs[0]["status"] == "saved"

    def test_idempotent_second_sync(self, tmp_path, tracker_tmp):
        from cores.opportunity import job_tracker

        bank = _bank_with_job(tmp_path)
        first = sync_ready_to_apply(bank)
        second = sync_ready_to_apply(bank)

        assert first["synced"] == 1
        assert second["synced"] == 0
        assert second["already_tracked"] == 1
        assert len(job_tracker.list_jobs()) == 1

    def test_route_c_duplicate_by_url_not_duplicated(self, tmp_path, tracker_tmp):
        """A job already saved via Route C (search→save, no workbank_id) with
        the same URL must not produce a second tracker entry."""
        from cores.opportunity import job_tracker

        bank = _bank_with_job(tmp_path)
        item = next(iter(bank._items.values()))

        # Simulate Route C: same URL saved directly, no workbank_id.
        job_tracker.save_job({"title": item.title, "company": item.platform, "url": item.url})

        report = sync_ready_to_apply(bank)
        assert report["synced"] == 0
        assert report["already_tracked"] == 1
        assert len(job_tracker.list_jobs()) == 1

    def test_bounty_items_are_skipped(self, tmp_path, tracker_tmp):
        """kind != job never enters the application tracker."""
        from cores.direct_work_engine.workbank import WorkItem
        from cores.opportunity import job_tracker

        bank = WorkBank(tmp_path / "workbank.json")
        bank._items["b1"] = WorkItem(
            id="b1",
            title="Fix bug",
            platform="algora",
            category="dev_bounty",
            reward=50.0,
            barrier_score=90.0,
            employment_type="bounty",
            kind="bounty",
            compensation_type="BOUNTY_REWARD",
            eligibility_status="FULLY_ELIGIBLE",
            status="ready_to_deliver",
            ready_to_deliver=True,
        )
        bank._items["j1"] = WorkItem(
            id="j1",
            title="Dev job",
            platform="getonbrd",
            category="backend",
            reward=3000.0,
            barrier_score=90.0,
            employment_type="full_time",
            kind="job",
            status="ready_to_apply",
            url="https://getonbrd.com/jobs/9",
        )
        bank._items["j2"] = WorkItem(
            id="j2",
            title="Other job not ready",
            platform="getonbrd",
            category="backend",
            reward=1000.0,
            barrier_score=90.0,
            employment_type="full_time",
            kind="job",
            status="needs_access",
            url="https://getonbrd.com/jobs/10",
        )

        report = sync_ready_to_apply(bank)
        assert report["scanned"] == 1  # only j1
        assert report["skipped"] == 2  # bounty + not-ready job
        assert report["synced"] == 1
        jobs = job_tracker.list_jobs()
        assert len(jobs) == 1
        assert jobs[0]["job"]["workbank_id"] == "j1"
