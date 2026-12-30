"""Tests for task_classifier + autonomous_task_queue."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from cores.opportunity.live_pipeline import LiveOpportunity, LiveStore, autonomous_task_queue
from cores.opportunity.task_classifier import build_plan, classify, is_autonomous


def _opp(**kw) -> SimpleNamespace:
    base = dict(
        platform="algora",
        adapter="algora",
        category="dev_bounty",
        title="Fix parser bug",
        url="https://github.com/acme/lib/issues/42",
        reward=150.0,
        currency="USD",
        status="ready",
    )
    base.update(kw)
    return SimpleNamespace(**base)


class TestClassify:
    def test_github_issue_bounty_is_oss_issue(self):
        meta = classify(_opp())
        assert meta["kind"] == "oss_issue_bounty"
        assert meta["reward_basis"] == "task_amount"
        assert meta["autonomy_score"] >= 0.45
        assert is_autonomous(meta)

    def test_security_program_is_program_listing(self):
        meta = classify(_opp(platform="hackerone", adapter="hackerone", category="bug_bounty", url="https://hackerone.com/programs/acme", reward=10000.0))
        assert meta["kind"] == "security_program"
        assert meta["reward_basis"] == "program_max_payout"
        assert not is_autonomous(meta)
        assert "live_target_testing" in meta["autonomy_blockers"]

    def test_audit_contest_is_autonomous(self):
        meta = classify(_opp(platform="code4rena", adapter="code4rena", category="bug_bounty", url="https://code4rena.com/audits/2026-01-acme", reward=20000.0))
        assert meta["kind"] == "audit_contest"
        assert meta["reward_basis"] == "shared_prize_pool"
        assert is_autonomous(meta)

    def test_security_program_fixed_schedule_requires_verified_source_evidence(self):
        program = _opp(
            platform="hackerone",
            adapter="hackerone",
            category="bug_bounty",
            url="https://hackerone.com/programs/acme",
            reward=10000.0,
            reward_terms={
                "basis": "fixed_reward_schedule",
                "verification_status": "source_verified",
                "evidence_url": "https://hackerone.com/acme/policy",
                "typical_reward_usd": 250.0,
            },
        )
        meta = classify(program)
        assert meta["reward_basis"] == "fixed_reward_schedule"
        assert meta["typical_reward_usd"] == 250.0

    def test_unverified_reward_schedule_stays_program_max(self):
        program = _opp(
            platform="hackerone",
            adapter="hackerone",
            category="bug_bounty",
            url="https://hackerone.com/programs/acme",
            reward=10000.0,
            reward_terms={
                "basis": "fixed_reward_schedule",
                "verification_status": "reported",
                "evidence_url": "https://hackerone.com/acme/policy",
                "typical_reward_usd": 250.0,
            },
        )
        assert classify(program)["reward_basis"] == "program_max_payout"

    def test_generic_metadata_cannot_self_assert_source_verified_schedule(self):
        program = _opp(
            platform="hackerone",
            adapter="hackerone",
            category="bug_bounty",
            url="https://hackerone.com/programs/acme",
            reward=10000.0,
            metadata={
                "reward_terms": {
                    "basis": "fixed_reward_schedule",
                    "verification_status": "source_verified",
                    "evidence_url": "https://hackerone.com/acme/policy",
                    "typical_reward_usd": 250.0,
                }
            },
        )
        assert classify(program)["reward_basis"] == "program_max_payout"

    def test_raw_adapter_payload_cannot_self_assert_source_verified_schedule(self):
        program = _opp(
            platform="hackerone",
            adapter="hackerone",
            category="bug_bounty",
            url="https://hackerone.com/programs/acme",
            reward=10000.0,
            raw={
                "reward_terms": {
                    "basis": "fixed_reward_schedule",
                    "verification_status": "source_verified",
                    "evidence_url": "https://hackerone.com/acme/policy",
                    "typical_reward_usd": 250.0,
                }
            },
        )
        assert classify(program)["reward_basis"] == "program_max_payout"

    @pytest.mark.parametrize("invalid_reward", [float("nan"), float("inf"), float("-inf")])
    def test_non_finite_typical_reward_is_not_verified(self, invalid_reward):
        program = _opp(
            platform="hackerone",
            adapter="hackerone",
            category="bug_bounty",
            url="https://hackerone.com/programs/acme",
            reward=10000.0,
            reward_terms={
                "basis": "fixed_reward_schedule",
                "verification_status": "source_verified",
                "evidence_url": "https://hackerone.com/acme/policy",
                "typical_reward_usd": invalid_reward,
            },
        )
        assert classify(program)["reward_basis"] == "program_max_payout"

    @pytest.mark.parametrize(
        "evidence_url",
        [
            "http://hackerone.com/acme/policy",
            "https:///missing-host",
            "https://user:password@hackerone.com/acme/policy",
            "https://hackerone.com/acme/policy with-space",
        ],
    )
    def test_malformed_or_non_https_evidence_url_is_not_verified(self, evidence_url):
        program = _opp(
            platform="hackerone",
            adapter="hackerone",
            category="bug_bounty",
            url="https://hackerone.com/programs/acme",
            reward=10000.0,
            reward_terms={
                "basis": "fixed_reward_schedule",
                "verification_status": "source_verified",
                "evidence_url": evidence_url,
                "typical_reward_usd": 250.0,
            },
        )
        assert classify(program)["reward_basis"] == "program_max_payout"

    def test_payout_readiness_defaults_to_unknown_without_curated_terms(self):
        meta = classify(_opp())
        assert meta["payout_readiness"] == "UNKNOWN"
        assert meta["payout_method"] is None
        assert meta["payout_kyc_required"] is None

    def test_curated_argentina_payout_evidence_is_exposed(self):
        program = _opp(
            payout_terms={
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
            },
        )
        meta = classify(program)
        assert meta["payout_readiness"] == "VERIFIED"
        assert meta["payout_method"] == "USDC"
        assert meta["payout_network"] == "Ethereum"
        assert meta["payout_kyc_required"] is False

    def test_sponsors_out_of_scope(self):
        meta = classify(_opp(platform="github_sponsors", adapter="github_sponsors", category="dev_bounty", url="https://github.com/sponsors/foo"))
        assert meta["kind"] == "out_of_scope"
        assert meta["reward_basis"] == "not_task_reward"
        assert not is_autonomous(meta)

    def test_freelancer_out_of_scope(self):
        meta = classify(_opp(platform="freelancer", adapter="freelancer", category="freelance", url="https://www.freelancer.com/projects/1"))
        assert meta["kind"] == "out_of_scope"

    def test_synack_blocked(self):
        meta = classify(_opp(platform="synack", adapter="synack", category="bug_bounty", url="https://www.synack.com/red-team"))
        assert meta["autonomy_score"] == 0.0
        assert "invite_only" in meta["autonomy_blockers"]

    def test_dict_input_supported(self):
        meta = classify({"platform": "opire", "url": "https://github.com/a/b/issues/1", "reward": 50})
        assert meta["kind"] == "oss_issue_bounty"


class TestBuildPlan:
    def test_oss_plan_has_human_validation_before_submit(self):
        plan = build_plan(_opp())
        owners = [s["owner"] for s in plan["steps"]]
        assert owners[-3:] == ["human", "human", "ownex"] or "human_validation" in owners
        assert plan["human_touchpoints"]
        assert "submit" in plan["human_touchpoints"]
        assert plan["reward_basis"] == "task_amount"

    def test_security_program_plan_marks_human_testing(self):
        plan = build_plan(_opp(platform="bugcrowd", adapter="bugcrowd", category="bug_bounty", url="https://bugcrowd.com/acme", reward=5000.0))
        assert any(s["step"] == "test_and_report" and s["owner"] == "human" for s in plan["steps"])


class TestAutonomousTaskQueue:
    def _store(self, tmp_path) -> LiveStore:
        store = LiveStore(tmp_path / "live.json")
        store._items["algora:i1"] = LiveOpportunity(
            id="i1",
            platform="algora",
            adapter="algora",
            title="OSS bounty",
            url="https://github.com/a/b/issues/1",
            reward=100.0,
            category="dev_bounty",
        )
        store._items["bugcrowd:p1"] = LiveOpportunity(
            id="p1",
            platform="bugcrowd",
            adapter="bugcrowd",
            title="Program",
            url="https://bugcrowd.com/x",
            reward=8000.0,
            category="bug_bounty",
        )
        store._items["sponsors:s1"] = LiveOpportunity(
            id="s1",
            platform="github_sponsors",
            adapter="github_sponsors",
            title="Sponsor",
            url="https://github.com/sponsors/x",
            reward=0.0,
            category="dev_bounty",
        )
        return store

    def test_queue_only_autonomous(self, tmp_path):
        result = autonomous_task_queue(store=self._store(tmp_path))
        keys = [e["key"] for e in result["queue"]]
        assert keys == ["algora:i1"]
        assert result["summary_by_kind"]["NEEDS_EXTERNAL_ACCESS"] == 1
        assert result["summary_by_kind"]["INELIGIBLE"] == 1
        assert result["summary_by_kind"]["AUTONOMOUS_READY"] == 1

    def test_queue_includes_plan(self, tmp_path):
        result = autonomous_task_queue(store=self._store(tmp_path))
        entry = result["queue"][0]
        assert "plan" in entry
        assert entry["plan"]["kind"] == "oss_issue_bounty"

    def test_queue_sorted_by_score_then_reward(self, tmp_path):
        store = self._store(tmp_path)
        store._items["algora:i2"] = LiveOpportunity(
            id="i2",
            platform="algora",
            adapter="algora",
            title="Bigger",
            url="https://github.com/a/b/issues/2",
            reward=500.0,
            category="dev_bounty",
        )
        result = autonomous_task_queue(store=store)
        assert result["queue"][0]["reward"] == 500.0


def _live(
    opp_id: str,
    *,
    platform: str = "algora",
    adapter: str = "algora",
    title: str = "OSS bounty",
    url: str = "https://github.com/a/b/issues/1",
    reward: float = 100.0,
    category: str = "dev_bounty",
    status: str = "ready",
    raw: dict | None = None,
) -> LiveOpportunity:
    return LiveOpportunity(
        id=opp_id,
        platform=platform,
        adapter=adapter,
        title=title,
        url=url,
        reward=reward,
        currency="USD",
        category=category,
        status=status,
        raw=raw or {},
    )


def _store_with(tmp_path, opps: list[LiveOpportunity]) -> LiveStore:
    store = LiveStore(tmp_path / "live.json")
    for opp in opps:
        store._items[opp.dedup_key()] = opp
    return store


class TestQueueEligibilityGate:
    """V4.2/V5: eligibility filtering BEFORE ranking."""

    def test_ineligible_argentina_report_excluded(self, tmp_path):
        report = {
            "evidence": "catalog:RestrictedSrc",
            "argentina_compatible": "no",
            "payment_method": "unknown",
            "requires_account": "yes",
            "requires_interview": "no",
            "requires_experience": "no",
            "requires_portfolio": "no",
            "requires_assessment": "no",
            "blockers": ["no_argentina_path"],
        }
        store = _store_with(tmp_path, [_live("i1", raw={"eligibility": report})])
        result = autonomous_task_queue(store=store)
        assert result["queue"] == []
        assert result["excluded_by_eligibility"]["INELIGIBLE"] == 1

    def test_ineligible_via_catalog_fields(self, tmp_path, monkeypatch):
        import cores.opportunity.live_pipeline as lp

        src = SimpleNamespace(
            name="Algora",
            argentina_ok=False,
            payment_methods="",
            requires_account=True,
            requires_interview=None,
            requires_experience=None,
            requires_portfolio=None,
            requires_assessment=None,
        )
        monkeypatch.setattr(lp, "_catalog_index", lambda: {"algora": src})
        store = _store_with(tmp_path, [_live("i1")])
        result = autonomous_task_queue(store=store)
        assert result["queue"] == []
        assert result["excluded_by_eligibility"]["INELIGIBLE"] == 1

    def test_onboarding_gated_source_never_queued(self, tmp_path):
        # taskmarket is in task_classifier._ONBOARDING_GATED — even with a
        # github-issue URL and a reward it must not become executable.
        store = _store_with(
            tmp_path,
            [_live("t1", platform="taskmarket", adapter="taskmarket", url="https://github.com/a/b/issues/9", reward=500.0)],
        )
        result = autonomous_task_queue(store=store)
        assert result["queue"] == []
        assert result["summary_by_kind"]["HUMAN_ONBOARDING_REQUIRED"] == 1

    def test_unknown_platform_incomplete_data_not_queued(self, tmp_path):
        store = _store_with(
            tmp_path,
            [_live("u1", platform="mystery", adapter="mystery", url="https://example.com/x", reward=50.0)],
        )
        result = autonomous_task_queue(store=store)
        assert result["queue"] == []
        assert result["summary_by_kind"]["UNKNOWN"] == 1

    def test_expired_status_never_queued(self, tmp_path):
        store = _store_with(tmp_path, [_live("e1", status="expired")])
        result = autonomous_task_queue(store=store)
        assert result["queue"] == []
        assert result["total_candidates"] == 0

    def test_unknown_eligibility_still_ranked_but_flagged(self, tmp_path, monkeypatch):
        import cores.opportunity.live_pipeline as lp

        monkeypatch.setattr(lp, "_catalog_index", lambda: {})
        store = _store_with(tmp_path, [_live("i1")])
        result = autonomous_task_queue(store=store)
        assert len(result["queue"]) == 1
        entry = result["queue"][0]
        assert entry["eligibility"] == "UNKNOWN"
        assert "eligibility" in entry and "rank_score" in entry

    def test_fully_eligible_requires_fully_resolved_no_account_report(self, tmp_path, monkeypatch):
        import cores.opportunity.live_pipeline as lp

        src = SimpleNamespace(
            name="PublicBoard",
            argentina_ok=True,
            payment_methods="usdc",
            requires_account=False,
            requires_interview=False,
            requires_experience=False,
            requires_portfolio=False,
            requires_assessment=False,
        )
        monkeypatch.setattr(lp, "_catalog_index", lambda: {"algora": src})
        report = {
            "evidence": "catalog:PublicBoard",
            "argentina_compatible": "yes",
            "payment_method": "platform_supported",
            "requires_account": "no",
            "requires_interview": "no",
            "requires_experience": "no",
            "requires_portfolio": "no",
            "requires_assessment": "no",
            "blockers": [],
        }
        store = _store_with(tmp_path, [_live("i1", raw={"eligibility": report})])
        result = autonomous_task_queue(store=store)
        assert result["queue"][0]["eligibility"] == "FULLY_ELIGIBLE"


class TestCompetitionAwareRanking:
    """V4.2/V5: winner-take-all bounties penalized by competing PRs."""

    def test_bounty_without_competitors_untouched(self, tmp_path):
        store = _store_with(tmp_path, [_live("i1", reward=100.0)])
        result = autonomous_task_queue(store=store)
        entry = result["queue"][0]
        assert entry["competition"]["applied"] is False
        assert entry["rank_score"] > 0

    def test_open_prs_progressive_penalty(self, tmp_path):
        clean = _live("i1", reward=100.0)
        contested = _live(
            "i2",
            reward=100.0,
            raw={"competition": {"checked": True, "open_prs": 3, "closed_prs": 0}},
        )
        store = _store_with(tmp_path, [clean, contested])
        result = autonomous_task_queue(store=store)
        by_key = {e["key"]: e for e in result["queue"]}
        assert by_key["algora:i1"]["rank_score"] > by_key["algora:i2"]["rank_score"]
        comp = by_key["algora:i2"]["competition"]
        assert comp["applied"] is True
        assert comp["multiplier"] == 0.25  # 1/(1+3)

    def test_single_open_pr_halves_ev_proxy(self, tmp_path):
        store = _store_with(
            tmp_path,
            [_live("i1", raw={"competition": {"checked": True, "open_prs": 1, "closed_prs": 0}})],
        )
        entry = autonomous_task_queue(store=store)["queue"][0]
        assert entry["competition"]["multiplier"] == 0.5

    def test_closed_prs_and_resolved_issue_are_stronger_signals(self, tmp_path):
        closed = _live(
            "i1",
            reward=100.0,
            raw={"competition": {"checked": True, "open_prs": 0, "closed_prs": 2}},
        )
        resolved = _live("i2", reward=100.0, raw={"issue_state": "closed"})
        store = _store_with(tmp_path, [closed, resolved])
        result = autonomous_task_queue(store=store)
        by_key = {e["key"]: e for e in result["queue"]}
        # closed PRs → extra 0.5 factor on top of no open-PR decay
        assert by_key["algora:i1"]["competition"]["multiplier"] == 0.5
        assert by_key["algora:i1"]["competition"]["resolved"] is False
        # resolved/closed issue → same stronger negative signal
        assert by_key["algora:i2"]["competition"]["resolved"] is True
        assert by_key["algora:i2"]["competition"]["multiplier"] == 0.5

    def test_open_and_closed_prs_compound(self, tmp_path):
        store = _store_with(
            tmp_path,
            [
                _live(
                    "i1",
                    raw={
                        "competition": {
                            "checked": True,
                            "open_prs": 2,
                            "closed_prs": 1,
                        }
                    },
                )
            ],
        )
        entry = autonomous_task_queue(store=store)["queue"][0]
        assert entry["competition"]["multiplier"] == round((1 / 3) * 0.5, 4)


class TestAuditContestEconomics:
    """Audit contests: prize pool is never an individual reward."""

    _CANTINA_URL = "https://cantina.xyz/competitions/2026-01-acme"

    def _contest(self, raw=None, reward=50000.0) -> LiveOpportunity:
        return _live(
            "c1",
            platform="cantina",
            adapter="cantina",
            title="Audit contest",
            url=self._CANTINA_URL,
            reward=reward,
            raw=raw or {},
        )

    def test_prize_pool_not_penalized_by_pr_counts(self, tmp_path):
        raw = {"competition": {"checked": True, "open_prs": 9, "closed_prs": 9}}
        store = _store_with(tmp_path, [self._contest(raw)])
        result = autonomous_task_queue(store=store)
        entry = result["queue"][0]
        assert entry["kind"] == "audit_contest"
        assert entry["competition"]["applied"] is False
        assert entry["competition"]["reason"] == "audit_contest_prize_pool_model"

    def test_economics_block_synthesized_with_ev_unknown(self, tmp_path):
        store = _store_with(tmp_path, [self._contest()])
        entry = autonomous_task_queue(store=store)["queue"][0]
        econ = entry["economics"]
        assert econ["kind"] == "AUDIT_CONTEST"
        assert econ["total_prize_pool_usd"] == 50000.0
        assert econ["individual_reward_range_usd"] is None
        assert econ["ev_status"] == "EV_UNKNOWN"

    def test_economics_block_surfaced_from_execution_metadata(self, tmp_path):
        stored = {
            "kind": "AUDIT_CONTEST",
            "total_prize_pool_usd": 75000.0,
            "individual_reward_range_usd": None,
            "entry_fee_usd": 30.0,
            "entry_fee_currency": "USDC",
            "ev_status": "EV_UNKNOWN",
        }
        raw = {"execution": {"estimate": {"economics": stored}}}
        store = _store_with(tmp_path, [self._contest(raw)])
        entry = autonomous_task_queue(store=store)["queue"][0]
        assert entry["economics"]["total_prize_pool_usd"] == 75000.0
        assert entry["economics"]["entry_fee_usd"] == 30.0
