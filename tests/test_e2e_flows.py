"""E2E-style integration tests for OWNEX cross-domain flows.

Exercises the three most important flows end-to-end using ONLY local/temp
state — ``OWNEX_DATA_DIR`` is monkeypatched to ``tmp_path`` for every test
and every network fetcher is stubbed. The real stores under ``<repo>/data``
are never touched.

- Flow A (reward work): LiveStore → autonomous_task_queue →
  prepare_execution(clone=False) → workspace evidence pack + persisted
  execution metadata.
- Flow B (economy): evidence-backed payment → PAYMENT_CONFIRMED event →
  CAPITAL_AVAILABLE only after on-chain reconciliation → orchestrator
  snapshot reflects verified capital; advertised-only rewards emit nothing.
- Flow C (persistence): OWNEX_DATA_DIR isolation — every store resolves
  under the temp dir and the repo ``data/`` tree is byte-identical after
  the run; investment legacy-state migration helper covered.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from cores.economy import events as ev
from cores.economy import orchestrator
from cores.opportunity import live_pipeline as lp
from cores.opportunity import task_classifier  # noqa: F401  (import sanity for Flow A)
from cores.opportunity.live_pipeline import LiveOpportunity, LiveStore

REPO_ROOT = Path(__file__).resolve().parent.parent
REPO_DATA_DIR = REPO_ROOT / "data"

GITHUB_ISSUE_URL = "https://github.com/acme/widgets/issues/42"


@pytest.fixture(autouse=True)
def _isolated_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Every store resolves under tmp_path; module-level caches reset."""
    monkeypatch.setenv("OWNEX_DATA_DIR", str(tmp_path))

    # EconomicEvent store: in-memory list + lazy-load flag.
    ev._events.clear()
    ev._loaded = False

    # Payment trail store: same pattern.
    import core.opportunity.payment_trail as pt

    pt._trail_store.clear()
    pt._store_loaded = False

    # Revenue ledger singleton was constructed at import time and may point
    # at the real repo data dir — swap in a store rooted at tmp_path so the
    # orchestrator's income side can never read/write real state.
    import cores.opportunity.revenue_ledger as rl

    fresh_ledger = rl.RevenueLedger(rl.ExecutionQueueStore(tmp_path / "execution_queue.json"))
    monkeypatch.setattr(rl, "revenue_ledger", fresh_ledger)

    yield tmp_path

    ev._events.clear()
    ev._loaded = False
    pt._trail_store.clear()
    pt._store_loaded = False


def _github_issue_bounty(**overrides: Any) -> LiveOpportunity:
    base: dict[str, Any] = {
        "id": "algora_42",
        "platform": "algora",
        "adapter": "algora",
        "title": "Fix pagination bug in widgets list",
        "url": GITHUB_ISSUE_URL,
        "description": "Offset pagination skips rows when filters are applied.",
        "reward": 250.0,
        "currency": "USD",
        "effort_hours": 3.0,
        "tags": ["python", "bug"],
        "category": "dev_bounty",
        "employment_type": "bounty",
        "status": "ready",
        "evidence_url": GITHUB_ISSUE_URL,
    }
    base.update(overrides)
    return LiveOpportunity(**base)


def _stub_github_fetchers(monkeypatch: pytest.MonkeyPatch) -> None:
    """Replace every network call prepare_execution can make."""

    async def fake_issue(url: str) -> dict[str, Any]:
        return {
            "repo": "acme/widgets",
            "number": 42,
            "kind": "issues",
            "title": "Fix pagination bug in widgets list",
            "body": "Offset pagination skips rows. Bounty: $250.",
            "state": "open",
            "labels": ["bug", "bounty"],
            "html_url": url,
            "comments": 3,
            "created_at": "2026-01-01T00:00:00Z",
            "bounty_hint": 250.0,
        }

    async def fake_repo(repo: str) -> dict[str, Any]:
        return {
            "repo": repo,
            "language": "Python",
            "default_branch": "main",
            "stars": 120,
            "open_issues": 7,
            "archived": False,
            "clone_url": f"https://github.com/{repo}.git",
        }

    async def fake_prs(url: str) -> dict[str, Any]:
        return {"checked": True, "open_prs": 0, "closed_prs": 2, "competition": "low"}

    async def fake_scope(url: str) -> dict[str, Any]:
        return {"error": "not_a_contest_page"}

    monkeypatch.setattr(lp, "_fetch_github_issue", fake_issue)
    monkeypatch.setattr(lp, "_fetch_github_repo", fake_repo)
    monkeypatch.setattr(lp, "_fetch_competing_prs", fake_prs)
    monkeypatch.setattr(lp, "_fetch_contest_scope", fake_scope)


# ── Flow A: reward work ──────────────────────────────────────────────────────


class TestFlowARewardWork:
    @pytest.mark.asyncio
    async def test_queue_then_prepare_execution_writes_workspace(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        store = LiveStore(tmp_path / "live_opportunities.json")
        opp = _github_issue_bounty()
        store.upsert(opp)
        # An out-of-scope item must be classified but never queued.
        store.upsert(
            LiveOpportunity(
                id="sponsors_1",
                platform="github_sponsors",
                adapter="github_sponsors",
                title="Sponsor me",
                url="https://github.com/sponsors/octocat",
                reward=0.0,
                status="ready",
            )
        )
        store.save()
        key = opp.dedup_key()

        # 1) autonomous_task_queue returns classified, ranked entries.
        queue_report = lp.autonomous_task_queue(store=store)
        assert queue_report["total_candidates"] == 1
        entry = queue_report["queue"][0]
        assert entry["key"] == key
        assert entry["kind"] == "oss_issue_bounty"
        assert entry["reward_basis"] == "task_amount"
        assert entry["queue_category"] == "AUTONOMOUS_READY"
        assert entry["plan"]["ownex_steps"]  # OWNEX-owned steps present
        assert "submit" in entry["plan"]["human_touchpoints"]
        assert queue_report["summary_by_kind"].get("INELIGIBLE") == 1

        # 2) prepare_execution with clone=False — all network stubbed.
        _stub_github_fetchers(monkeypatch)
        ws_root = tmp_path / "workspaces"
        result = await lp.prepare_execution(
            key, store=store, workspaces_dir=ws_root, clone=False
        )

        assert result["status"] == "in_progress"
        assert result["clone"] is None  # clone=False honoured
        assert result["task_kind"] == "oss_issue_bounty"
        assert result["estimate"]["advertised_reward"] == 250.0
        assert result["github_issue"]["repo"] == "acme/widgets"

        ws = Path(result["workspace"])
        assert ws.is_relative_to(ws_root)
        for fname in ("PLAN.md", "opportunity.json", "ISSUE.md"):
            assert (ws / fname).is_file(), fname

        plan = json.loads((ws / "PLAN.md").read_text())
        assert plan["kind"] == "oss_issue_bounty"
        assert plan["reward_basis"] == "task_amount"
        assert "human_validation" in plan["human_touchpoints"]
        assert plan["estimate"]["bounty_hint"] == 250.0

        opp_json = json.loads((ws / "opportunity.json").read_text())
        assert opp_json["id"] == "algora_42"
        assert opp_json["url"] == GITHUB_ISSUE_URL

        # 3) Execution metadata persisted on the store + disk.
        stored = store._items[key]
        assert stored.status == "in_progress"
        exec_meta = stored.raw["execution"]
        assert exec_meta["workspace"] == str(ws)
        assert exec_meta["approval_required"] is True
        assert exec_meta["approval"] == {"approved": False}
        assert exec_meta["task_kind"] == "oss_issue_bounty"
        assert exec_meta["evidence"]["github_issue"]["number"] == 42
        assert exec_meta["evidence"]["github_repo"]["language"] == "Python"
        assert exec_meta["clone"] is None  # clone=False → no clone attempted
        assert "clone" not in exec_meta["evidence"]

        # Store round-trips: a fresh LiveStore sees the same state.
        reloaded = LiveStore(tmp_path / "live_opportunities.json")
        reloaded_opp = reloaded._items[key]
        assert reloaded_opp.status == "in_progress"
        assert reloaded_opp.raw["execution"]["workspace"] == str(ws)

    @pytest.mark.asyncio
    async def test_prepare_execution_rejects_expired_and_unknown(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ):
        _stub_github_fetchers(monkeypatch)
        store = LiveStore(tmp_path / "live.json")
        store.upsert(_github_issue_bounty(status="expired"))
        key = "algora:algora_42"

        expired = await lp.prepare_execution(key, store=store, workspaces_dir=tmp_path / "ws", clone=False)
        assert expired["error"] == "opportunity is expired"

        missing = await lp.prepare_execution("algora:nope", store=store, workspaces_dir=tmp_path / "ws", clone=False)
        assert "unknown opportunity" in missing["error"]
        # No workspace dirs created for rejected preparations.
        assert not (tmp_path / "ws").exists() or not any((tmp_path / "ws").iterdir())

    def test_classifier_marks_advertised_reward_honestly(self):
        """Queue entries must carry reward_basis, never imply confirmed pay."""
        meta = task_classifier.classify(_github_issue_bounty())
        assert meta["reward_basis"] == "task_amount"
        assert meta["reward_class"] == "SPECIFIC_REWARD_TASK"
        # A program-listing platform is never a task reward.
        program = task_classifier.classify(
            LiveOpportunity(
                id="h1",
                platform="hackerone",
                adapter="hackerone",
                title="Program",
                url="https://hackerone.com/programs/acme",
                reward=10000.0,
                category="bug_bounty",
            )
        )
        assert program["reward_basis"] == "program_max_payout"
        assert not task_classifier.is_autonomous(program)


# ── Flow B: economy ──────────────────────────────────────────────────────────


def _register_owed_trail(opportunity_id: str, announced: float) -> Any:
    """Seed a trail at OWED — the state right before payment evidence."""
    import core.opportunity.payment_trail as pt

    pt.register_trail(
        opportunity_id,
        pt.OpportunityTrail(
            opportunity_id=opportunity_id,
            name=f"Bounty {opportunity_id}",
            platform="algora",
            reward_announced=announced,
            currency="USD",
            status=pt.PaymentState.OWED,
        ),
    )
    return pt.get_trail(opportunity_id)


class TestFlowBEconomy:
    def test_confirmed_payment_then_capital_only_after_reconciliation(self, tmp_path: Path):
        import core.opportunity.payment_trail as pt

        trail = _register_owed_trail("e2e_paid", announced=500.0)
        assert trail is not None

        # Duplicate registration of the same opportunity is deduped.
        pt.register_trail(
            "e2e_paid",
            pt.OpportunityTrail(opportunity_id="e2e_paid", name="dup", status=pt.PaymentState.OWED),
        )
        assert len(pt.get_all_trails()) == 1
        trail = pt.get_trail("e2e_paid")

        # Payment evidence arrives → VERIFICATION, still NOT capital.
        trail.record_payment(
            amount=250.0,
            payment_hash="0xpay_e2e_1",
            evidence={"receipt_url": "https://pay.example/rcpt/1", "platform": "algora"},
        )
        assert trail.status == pt.PaymentState.VERIFICATION

        income = orchestrator._income_side()
        assert orchestrator.capital_available(income) == {}
        before = orchestrator.publish_capital_event(income)
        assert before["emitted"] == 0
        assert ev.get_events(event_type="CAPITAL_AVAILABLE") == []

        # Reconciliation: on-chain verification flips to PAID.
        trail.verify_payment_on_chain(payment_hash="0xpay_e2e_1", verified=True)
        assert trail.status == pt.PaymentState.PAID
        assert trail.payment_verified is True

        # Income engine emits the PAYMENT_CONFIRMED contract event.
        confirmed = ev.emit_payment_confirmed(
            "e2e_paid",
            250.0,
            "USD",
            evidence={"payment_hash": "0xpay_e2e_1", "receipt_url": "https://pay.example/rcpt/1"},
        )
        assert confirmed.event_type == "PAYMENT_CONFIRMED"
        assert confirmed.entity_id == "e2e_paid"
        assert confirmed.payload["amount"] == 250.0

        # Now — and only now — capital is deployable and the event fires.
        income = orchestrator._income_side()
        assert income["trails_by_state"].get("paid") == 1
        assert income["paid_verified_usd"] == 250.0
        assert orchestrator.capital_available(income) == {"USD": 250.0}

        published = orchestrator.publish_capital_event(income)
        # The PAID transition may have already auto-published; either way
        # exactly one CAPITAL_AVAILABLE event must exist for this state.
        assert published["emitted"] + published.get("deduplicated", 0) >= 1
        cap_event = ev.get_events(event_type="CAPITAL_AVAILABLE")
        assert len(cap_event) == 1
        assert cap_event[0].source_engine == "orchestrator"
        assert cap_event[0].payload["amount"] == 250.0
        assert cap_event[0].payload["currency"] == "USD"

        # The unified snapshot reflects verified capital, not announced.
        snap = orchestrator.economic_snapshot()
        assert snap["capital"]["available"] == {"USD": 250.0}
        assert snap["allocation_proposal"]["status"] == "proposal_only_requires_human_approval"
        # Advertised 500 never leaks into deployable capital.
        assert snap["capital"]["available"]["USD"] == 250.0

        # Both event types persisted under OWNEX_DATA_DIR.
        events_file = tmp_path / "economic_events.json"
        assert events_file.is_file()
        persisted = json.loads(events_file.read_text())["events"]
        types = {e["event_type"] for e in persisted}
        assert {"PAYMENT_CONFIRMED", "CAPITAL_AVAILABLE"} <= types
        trails_file = tmp_path / "payment_trails.json"
        assert trails_file.is_file()
        assert json.loads(trails_file.read_text())["items"][0]["opportunity_id"] == "e2e_paid"

        # Re-publishing the same capital state is idempotent (dedup by key).
        republished = orchestrator.publish_capital_event(income)
        assert republished["emitted"] == 0
        assert len(ev.get_events(event_type="CAPITAL_AVAILABLE")) == 1

    def test_advertised_only_reward_emits_nothing(self, tmp_path: Path):
        import core.opportunity.payment_trail as pt

        # A trail with an advertised reward but zero verified payment.
        pt.register_trail(
            "e2e_advertised",
            pt.OpportunityTrail(
                opportunity_id="e2e_advertised",
                name="Advertised only",
                platform="algora",
                reward_announced=99999.0,
                currency="USD",
                status=pt.PaymentState.DISCOVERED,
            ),
        )
        income = orchestrator._income_side()
        assert income["paid_verified_usd"] == 0.0
        assert orchestrator.capital_available(income) == {}

        published = orchestrator.publish_capital_event(income)
        assert published["emitted"] == 0
        assert ev.get_events(event_type="CAPITAL_AVAILABLE") == []
        assert ev.get_events(event_type="PAYMENT_CONFIRMED") == []

        snap = orchestrator.economic_snapshot()
        assert snap["capital"]["available"] == {}
        assert snap["allocation_proposal"]["investable"] == {}

    def test_unverified_payment_emits_no_capital_event(self, tmp_path: Path):
        """VERIFICATION state (hash recorded, not reconciled) is not capital."""
        import core.opportunity.payment_trail as pt

        trail = _register_owed_trail("e2e_unverified", announced=100.0)
        trail.record_payment(amount=100.0, payment_hash="0xunverified", evidence={"k": "v"})
        assert trail.status == pt.PaymentState.VERIFICATION
        assert trail.payment_verified is False

        income = orchestrator._income_side()
        assert income["paid_verified_usd"] == 0.0
        assert orchestrator.publish_capital_event(income)["emitted"] == 0


# ── Flow C: persistence / isolation ──────────────────────────────────────────


def _tree_snapshot(root: Path) -> dict[str, int]:
    if not root.exists():
        return {}
    return {str(p): p.stat().st_mtime_ns for p in root.rglob("*") if p.is_file()}


class TestFlowCPersistence:
    def test_all_stores_resolve_under_ownex_data_dir(self, tmp_path: Path):
        assert lp._default_store_path().is_relative_to(tmp_path)
        assert lp._default_workspaces_dir().is_relative_to(tmp_path)
        assert ev._store_path().is_relative_to(tmp_path)

        import core.opportunity.payment_trail as pt

        assert pt._trail_path().is_relative_to(tmp_path)

    def test_writes_land_in_tmp_and_repo_data_untouched(self, tmp_path: Path):
        before = _tree_snapshot(REPO_DATA_DIR)

        # Exercise every persistence path with default resolution.
        store = LiveStore()  # default → $OWNEX_DATA_DIR/live_opportunities.json
        store.upsert(_github_issue_bounty())
        store.save()
        assert (tmp_path / "live_opportunities.json").is_file()

        ev.record_event("REWARD_DISCOVERED", "income", "e2e_item", payload={"x": 1})
        assert (tmp_path / "economic_events.json").is_file()

        import core.opportunity.payment_trail as pt

        pt.register_trail("e2e_c", pt.OpportunityTrail(opportunity_id="e2e_c", name="C"))
        assert (tmp_path / "payment_trails.json").is_file()

        # Nothing outside tmp_path was created or modified.
        after = _tree_snapshot(REPO_DATA_DIR)
        assert before == after

    def test_default_store_path_without_env_points_to_repo_data(self, monkeypatch):
        """Documents the fallback contract (read-only check, no writes)."""
        monkeypatch.delenv("OWNEX_DATA_DIR", raising=False)
        assert lp._default_store_path() == REPO_DATA_DIR / "live_opportunities.json"
        assert ev._store_path() == REPO_DATA_DIR / "economic_events.json"

    def test_investment_legacy_state_migration(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        """One-shot copy of legacy ~/.orion/investment into OWNEX_DATA_DIR."""
        import core.investment._paths as ipaths

        legacy = tmp_path / "legacy_home" / ".orion" / "investment"
        legacy.mkdir(parents=True)
        (legacy / "manager_state.json").write_text(json.dumps({"active_strategies": {"s1": {}}}))
        monkeypatch.setattr(ipaths, "_legacy_dir", lambda: legacy)
        monkeypatch.setenv("OWNEX_DATA_DIR", str(tmp_path / "ownex"))

        new_dir = ipaths.data_dir()
        assert new_dir == tmp_path / "ownex" / "investment"
        assert (new_dir / "manager_state.json").exists()
        # Second call is idempotent — legacy still exists but is not re-copied.
        assert ipaths.data_dir() == new_dir
        # Legacy source is preserved, never deleted.
        assert (legacy / "manager_state.json").exists()
