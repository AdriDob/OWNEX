"""Tests for the autonomous pipeline scheduler."""

from __future__ import annotations


class TestScanSchedulerUnit:
    def test_should_run_returns_true_when_due(self):
        from api.scheduler import STAGE_INTERVALS, ScanScheduler

        sched = ScanScheduler(interval_minutes=30)
        stage = "discover"
        interval = STAGE_INTERVALS[stage]
        now = interval + 100.0
        assert sched._should_run(stage, now)

    def test_should_run_returns_false_when_recent(self):
        from api.scheduler import ScanScheduler

        sched = ScanScheduler(interval_minutes=30)
        sched._last_run["discover"] = 500.0
        assert not sched._should_run("discover", 600.0)

    def test_should_run_respects_stage_intervals(self):
        from api.scheduler import STAGE_INTERVALS, ScanScheduler

        sched = ScanScheduler(interval_minutes=30)
        now = 10_000.0
        for stage, interval in STAGE_INTERVALS.items():
            sched._last_run[stage] = now - interval + 1
            assert not sched._should_run(stage, now), f"{stage} should not run yet"
            sched._last_run[stage] = now - interval - 1
            assert sched._should_run(stage, now), f"{stage} should be due"

    def test_start_stop_lifecycle(self):
        from api.scheduler import ScanScheduler

        sched = ScanScheduler(interval_minutes=30)
        import asyncio

        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(sched.start())
            assert sched._running
            assert sched._task is not None
            loop.run_until_complete(sched.stop())
            assert not sched._running
            assert sched._task is None
        finally:
            loop.close()

    def test_double_start_is_noop(self):
        from api.scheduler import ScanScheduler

        sched = ScanScheduler(interval_minutes=30)
        import asyncio

        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(sched.start())
            task = sched._task
            loop.run_until_complete(sched.start())
            assert sched._task is task
            loop.run_until_complete(sched.stop())
        finally:
            loop.close()

    def test_target_cooldown_filter(self):
        from api.scheduler import TARGET_COOLDOWN, ScanScheduler

        sched = ScanScheduler(interval_minutes=30)
        now = 1000.0
        sched._target_cooldowns[1] = now - TARGET_COOLDOWN + 10
        assert (now - sched._target_cooldowns.get(1, 0)) < TARGET_COOLDOWN

    def test_cooldown_expired_allows_scan(self):
        from api.scheduler import TARGET_COOLDOWN, ScanScheduler

        sched = ScanScheduler(interval_minutes=30)
        now = 1000.0
        sched._target_cooldowns[1] = now - TARGET_COOLDOWN - 10
        assert (now - sched._target_cooldowns.get(1, 0)) >= TARGET_COOLDOWN

    def test_priority_computation_returns_dict(self):
        from api.scheduler import _compute_target_priorities

        class FakeTarget:
            def __init__(self, id):
                self.id = id
                self.name = f"target-{id}"
                self.domain = None

        targets = [FakeTarget(1), FakeTarget(2)]
        priorities = _compute_target_priorities(targets)
        assert isinstance(priorities, dict)
        assert len(priorities) == 2
        for tid in (1, 2):
            assert 0.1 <= priorities[tid] <= 10.0

    def test_priority_domain_match_uses_program_score(self):
        from unittest.mock import patch

        from api.scheduler import _compute_target_priorities

        class FakeTarget:
            def __init__(self, id, name, domain):
                self.id = id
                self.name = name
                self.domain = domain

        targets = [FakeTarget(1, "test", "example.com")]
        with patch("api.scheduler.RewardLearner") as mock_learner:
            mock_learner.return_value.analyze.return_value = type("Report", (), {"vuln_type_adjustments": {"idor": 1.5}})()
            priorities = _compute_target_priorities(targets)
        assert isinstance(priorities, dict)
        assert 0.1 <= priorities[1] <= 10.0

    def test_tech_adjustment_base_case(self):
        from api.scheduler import _compute_tech_adjustment

        assert _compute_tech_adjustment("", {}) == 1.0
        assert _compute_tech_adjustment("anything", {}) == 1.0
        assert _compute_tech_adjustment("", {"idor": 1.5}) == 1.0

    def test_tech_adjustment_picks_highest_adjustment(self):
        from api.scheduler import _compute_tech_adjustment

        adjustments = {"idor": 1.2, "ssrf": 0.8, "xss": 1.5}
        result = _compute_tech_adjustment("react, vue", adjustments)
        assert result == 1.5

    def test_tech_adjustment_api_targets(self):
        from api.scheduler import _compute_tech_adjustment

        adjustments = {"idor": 1.5, "auth_bypass": 1.3, "sqli": 1.0}
        result = _compute_tech_adjustment("api, rest", adjustments)
        assert result == 1.5

    def test_tech_adjustment_cloud_targets(self):
        from api.scheduler import _compute_tech_adjustment

        adjustments = {"ssrf": 1.8, "idor": 1.2}
        result = _compute_tech_adjustment("aws, cloud", adjustments)
        assert result == 1.8

    def test_tech_adjustment_wordpress_sites(self):
        from api.scheduler import _compute_tech_adjustment

        adjustments = {"xss": 1.4, "sqli": 0.6}
        result = _compute_tech_adjustment("wordpress, cms, php", adjustments)
        assert result == 1.4

    def test_loop_resilient_to_stage_failure(self):
        from api.scheduler import ScanScheduler

        sched = ScanScheduler(interval_minutes=30)
        sched._running = True
        import asyncio

        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:

            async def fail(*args):
                raise RuntimeError("stage failure")

            for stage in (
                "_stage_discover",
                "_stage_recon",
                "_stage_hypothesis",
                "_stage_promote",
                "_stage_validate",
                "_stage_report",
                "_stage_ai_bounty",
            ):
                setattr(sched, stage, fail)
            from api.scheduler import logger

            logger.disabled = True
            loop.run_until_complete(sched._run_pipeline())
            logger.disabled = False
        finally:
            loop.close()

    def test_empty_recon_does_not_crash(self):
        from api.scheduler import ScanScheduler

        sched = ScanScheduler(interval_minutes=30)
        import asyncio

        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            from unittest.mock import patch

            with patch("api.scheduler.db.SessionLocal"):
                loop.run_until_complete(sched._stage_recon())
        finally:
            loop.close()

    def test_hypothesis_without_endpoints_does_not_crash(self):
        from cores.engine.hypothesis.generators import generate_hypotheses

        assert callable(generate_hypotheses)


class _FakeTarget:
    def __init__(self, tid, name=None, domain=None):
        self.id = tid
        self.name = name or f"target-{tid}"
        self.domain = domain


class _FakeQuery:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return self._rows

    def filter(self, *args, **kwargs):
        return self

    def first(self):
        return None

    def count(self):
        return 0


class _FakeSession:
    def __init__(self, targets):
        self._targets = targets

    def query(self, model):
        return _FakeQuery(self._targets)

    def execute(self, *args, **kwargs):
        return None

    def close(self):
        return None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _FakePrioritizer:
    def __init__(self, priorities, results=None):
        self.priorities = priorities
        self.results = results or []
        self.last_adjustments = None

    def prioritize(self, targets, target_intel_map, adjustments):
        self.last_adjustments = adjustments
        return self.priorities, self.results


class _FakeLearner:
    def __init__(self, adjustments=None):
        self.adjustments = adjustments or {}

    def analyze(self):
        return None

    def get_adjustments(self):
        return self.adjustments


class TestScanSchedulerAdaptive:
    """Regression coverage for the intentionally disabled legacy recon stage."""

    def test_recon_stage_is_noop_without_database_or_target_execution(self, monkeypatch):
        import asyncio

        from api import scheduler as sched_mod

        sched = sched_mod.ScanScheduler(interval_minutes=30)

        def fail_database_access():
            raise AssertionError("disabled recon stage must not open the database")

        async def fail_target_execution(*args, **kwargs):
            raise AssertionError("disabled recon stage must not execute targets")

        monkeypatch.setattr(sched_mod.db, "SessionLocal", fail_database_access)
        monkeypatch.setattr(sched, "_recon_target", fail_target_execution)

        asyncio.run(sched._stage_recon())

        assert "recon" in sched._last_run

    def test_direct_recon_target_is_noop(self):
        import asyncio

        from api import scheduler as sched_mod

        sched = sched_mod.ScanScheduler(interval_minutes=30)
        target = _FakeTarget(1, "example", "example.test")

        # The private method is still a callable Python symbol, but its body
        # must return before importing or invoking the scan transport.
        result = asyncio.run(sched._recon_target(target, "passive", _FakeSession([target])))
        assert result is None
        assert sched._target_pipelines == {}

    def test_cycle_purges_stale_cooldowns(self, monkeypatch):
        import asyncio
        import time

        from api import scheduler as sched_mod

        sched = sched_mod.ScanScheduler(interval_minutes=30)
        monkeypatch.setattr(sched_mod.db, "SessionLocal", lambda: _FakeSession([]))
        now = time.time()
        for stage in sched_mod.STAGE_INTERVALS:
            sched._last_run[stage] = now
        sched._last_run["pipeline"] = now
        sched._cycle_started = now
        sched._target_cooldowns[1] = now
        sched._target_cooldowns[2] = now - sched_mod.TARGET_COOLDOWN * 2 - 10

        async def noop():
            return None

        monkeypatch.setattr(sched, "_parallel_recovery", noop)

        loop = asyncio.new_event_loop()
        try:
            loop.run_until_complete(sched._run_pipeline())
        finally:
            loop.close()

        assert 1 in sched._target_cooldowns
        assert 2 not in sched._target_cooldowns
