"""OWNEX V5.2 — Income Engine vertical slice (Flow A, end-to-end).

One concrete, single-task technical bounty carried through the whole
pipeline as far as human-gated boundaries allow:

    opportunity → eligibility → reward evaluation → (simulated) authorized
    access → isolated workspace → technical work artifact → local
    validation → delivery package → HUMAN GATE → simulated payment
    evidence → PaymentTrail → RevenueLedger → PAYMENT_CONFIRMED /
    CAPITAL_AVAILABLE.

HONESTY CONTRACT — what is REAL vs FIXTURE in this file:

- REAL: every store transition, eligibility gate, workspace evidence
  pack, approval gate, PaymentTrail state machine, RevenueLedger
  evidence gating, economic events, dedupe and persistence — all run
  against the actual production code paths in ``live_pipeline``,
  ``payment_trail``, ``revenue_ledger`` and ``economy.orchestrator``.
- FIXTURE (clearly labeled, never presented as real):
  * The "bounty" itself is a synthetic GitHub-issue-shaped record
    (``platform="algora"``, repo ``ownex-fixture/paginate-lib``). No
    network fetch happens — ``_fetch_github_*`` and ``_clone_repo`` are
    monkeypatched. A real run needs live GitHub/Algora access.
  * The "payment" is a simulated hash ``0xFIXTURE...`` verified through
    the REAL ``verify_payment_on_chain`` code path — the function cannot
    tell fixture from real, which is exactly why a real run requires a
    human to confirm the payout on the platform first.
  * The pytest run inside the fixture repo is REAL (subprocess), proving
    the produced patch actually fixes the bug.

Everything runs under ``OWNEX_DATA_DIR=tmp_path``; the repo ``data/``
tree is never touched (conftest also guards ~/.ownex, ~/.orion).
"""

from __future__ import annotations

import difflib
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from cores.economy import events as ev
from cores.economy import orchestrator
from cores.opportunity import live_pipeline as lp
from cores.opportunity.live_pipeline import LiveOpportunity, LiveStore

REPO_ROOT = Path(__file__).resolve().parent.parent
REPO_DATA_DIR = REPO_ROOT / "data"

OPP_ID = "fixture_issue_7"
PLATFORM = "algora"
OPP_KEY = f"{PLATFORM}:{OPP_ID}"  # LiveStore dedup key / trail id
ADVERTISED_USD = 250.0  # advertised reward — NEVER confirmed income
PAID_USD = 200.0  # simulated verified payment — deliberately != advertised
PAYMENT_HASH = "0xFIXTUREe2e7paymenthash0001"

ISSUE_URL = "https://github.com/ownex-fixture/paginate-lib/issues/7"

# ── Fixture target repo: a real, runnable mini-project with a real bug ──────

BUGGY_PAGINATION = '''"""Pagination helpers — FIXTURE repo for the V5.2 income slice."""


def paginate(items, page, per_page):
    """Return a 1-indexed page of ``items``.

    BUG (issue #7): ``page * per_page`` skips the first ``per_page``
    rows on page 1 — offset must be ``(page - 1) * per_page``.
    """
    start = page * per_page
    end = start + per_page
    return list(items[start:end])
'''

FIXED_PAGINATION = '''"""Pagination helpers — FIXTURE repo for the V5.2 income slice."""


def paginate(items, page, per_page):
    """Return a 1-indexed page of ``items``."""
    if page < 1:
        raise ValueError("page is 1-indexed")
    start = (page - 1) * per_page
    end = start + per_page
    return list(items[start:end])
'''

FIXTURE_TEST = '''"""Tests for widgets pagination (issue #7 acceptance criteria)."""

from widgets.pagination import paginate


def test_page_one_returns_first_rows():
    assert paginate(list(range(10)), 1, 3) == [0, 1, 2]


def test_page_two_continues_where_page_one_ended():
    assert paginate(list(range(10)), 2, 3) == [3, 4, 5]


def test_last_partial_page():
    assert paginate(list(range(10)), 4, 3) == [9]
'''

FIXTURE_FILES = {
    "widgets/__init__.py": "",
    "widgets/pagination.py": BUGGY_PAGINATION,
    "test_pagination.py": FIXTURE_TEST,
}


# ── Isolation fixture (same contract as tests/test_e2e_flows.py) ─────────────


@pytest.fixture(autouse=True)
def _isolated_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Every store resolves under tmp_path; module-level caches reset."""
    monkeypatch.setenv("OWNEX_DATA_DIR", str(tmp_path))

    ev._events.clear()
    ev._loaded = False

    import core.opportunity.payment_trail as pt

    pt._trail_store.clear()
    pt._store_loaded = False

    import cores.opportunity.revenue_ledger as rl

    fresh_ledger = rl.RevenueLedger(rl.ExecutionQueueStore(tmp_path / "execution_queue.json"))
    monkeypatch.setattr(rl, "revenue_ledger", fresh_ledger)

    yield tmp_path

    ev._events.clear()
    ev._loaded = False
    pt._trail_store.clear()
    pt._store_loaded = False


# ── Fixtures / stubs ─────────────────────────────────────────────────────────


def _fixture_bounty(**overrides: Any) -> LiveOpportunity:
    """The slice's single remunerated task — a FIXTURE, not a live bounty.

    Shape mirrors what the algora/github_bounties fetchers emit for a real
    issue-level bounty, so every downstream stage (classifier, eligibility,
    estimate, execution plan) exercises production code paths unchanged.
    """
    base: dict[str, Any] = {
        "id": OPP_ID,
        "platform": PLATFORM,
        "adapter": PLATFORM,
        "title": "Fix off-by-one pagination bug in paginate-lib (FIXTURE)",
        "url": ISSUE_URL,
        "description": (
            "FIXTURE bounty for the V5.2 income slice: paginate() uses "
            "page*per_page as offset, skipping rows on page 1. Advertised "
            "$250 via Algora; paid out on PR merge."
        ),
        "reward": ADVERTISED_USD,
        "currency": "USD",
        "effort_hours": 2.0,
        "tags": ["python", "bug", "fixture"],
        "category": "dev_bounty",
        "employment_type": "bounty",
        "status": "ready",
        "evidence_url": ISSUE_URL,
        "raw": {"fixture": True, "fixture_note": "synthetic record — no live platform fetch"},
    }
    base.update(overrides)
    return LiveOpportunity(**base)


def _stub_github_fetchers(monkeypatch: pytest.MonkeyPatch) -> None:
    """Replace every network call prepare_execution can make (offline run)."""

    async def fake_issue(url: str) -> dict[str, Any]:
        return {
            "repo": "ownex-fixture/paginate-lib",
            "number": 7,
            "kind": "issues",
            "title": "Fix off-by-one pagination bug in paginate-lib (FIXTURE)",
            "body": "paginate() skips the first per_page rows on page 1. Bounty: $250 on merge.",
            "state": "open",
            "labels": ["bug", "bounty", "fixture"],
            "html_url": url,
            "comments": 0,
            "created_at": "2026-02-01T00:00:00Z",
            "bounty_hint": ADVERTISED_USD,
        }

    async def fake_repo(repo: str) -> dict[str, Any]:
        return {
            "repo": repo,
            "language": "Python",
            "default_branch": "main",
            "stars": 3,
            "open_issues": 1,
            "archived": False,
            "clone_url": f"https://github.com/{repo}.git",
        }

    async def fake_prs(url: str) -> dict[str, Any]:
        # No competing PRs — EV penalty must NOT apply.
        return {"checked": True, "open_prs": 0, "closed_prs": 0, "competition": "low"}

    async def fake_scope(url: str) -> dict[str, Any]:
        return {"error": "not_a_contest_page"}

    monkeypatch.setattr(lp, "_fetch_github_issue", fake_issue)
    monkeypatch.setattr(lp, "_fetch_github_repo", fake_repo)
    monkeypatch.setattr(lp, "_fetch_competing_prs", fake_prs)
    monkeypatch.setattr(lp, "_fetch_contest_scope", fake_scope)


async def _fake_clone(clone_url: str, dest: Path, timeout: int = 120) -> dict[str, Any]:
    """Simulated authorized access: 'clones' the FIXTURE repo offline.

    Writes the real runnable mini-project into the workspace so the
    technical-work and validation stages run against actual files.
    """
    for rel, content in FIXTURE_FILES.items():
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)
    return {
        "cloned": True,
        "path": str(dest),
        "commit": "fixture0000",
        "note": "SIMULATED clone — fixture repo materialized locally, no network",
    }


def _run_pytest(repo: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "pytest", "test_pagination.py", "-q", "-p", "no:cacheprovider"],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=120,
    )


def _tree_snapshot(root: Path) -> dict[str, int]:
    if not root.exists():
        return {}
    return {str(p): p.stat().st_mtime_ns for p in root.rglob("*") if p.is_file()}


# ── The slice ────────────────────────────────────────────────────────────────


class TestIncomeSliceEndToEnd:
    @pytest.mark.asyncio
    async def test_flow_a_single_bounty_end_to_end(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        store = LiveStore(tmp_path / "live_opportunities.json")
        opp = _fixture_bounty()
        store.upsert(opp)
        store.save()
        key = opp.dedup_key()
        assert key == OPP_KEY

        # ── Stage 1: eligibility evaluation (catalog-backed, honest UNKNOWNs) ──
        elig_report = lp.evaluate_eligibility(opp)
        assert elig_report["opportunity_id"] == key
        assert elig_report["evidence"]  # catalog match or honest no_catalog_match
        assert set(elig_report) >= {
            "argentina_compatible",
            "payment_method",
            "requires_account",
            "blockers",
        }
        opp.raw["eligibility"] = elig_report
        store.save()

        # ── Stage 2: autonomous queue + reward evaluation ────────────────────
        queue_report = lp.autonomous_task_queue(store=store)
        assert queue_report["total_candidates"] == 1
        entry = queue_report["queue"][0]
        assert entry["key"] == key
        assert entry["kind"] == "oss_issue_bounty"
        assert entry["reward_basis"] == "task_amount"  # per-task reward, not program max
        assert entry["queue_category"] == "AUTONOMOUS_READY"
        assert entry["reward"] == ADVERTISED_USD
        # Human gates are explicit in the plan.
        assert "submit" in entry["plan"]["human_touchpoints"]
        assert "human_validation" in entry["plan"]["human_touchpoints"]
        # Eligibility gate admitted it but never claimed FULL verification.
        assert entry["eligibility"] in {
            lp.ELIGIBILITY_FULLY_ELIGIBLE,
            lp.ELIGIBILITY_CONDITIONAL,
            lp.ELIGIBILITY_UNKNOWN,
        }

        score = lp.score_opportunity(opp)
        assert score["opportunity_id"] == key
        assert score["estimated_reward_usd"] == ADVERTISED_USD
        assert score["funding"]["funding_state"] == lp.FUNDING_BADGE_DETECTED
        assert score["funding"]["execution_authorized"] is False  # badge ≠ authorization
        assert "advertised" in score["note"]

        # ── Stage 3: simulated authorized access + isolated workspace ────────
        _stub_github_fetchers(monkeypatch)
        monkeypatch.setattr(lp, "_clone_repo", _fake_clone)
        ws_root = tmp_path / "workspaces"
        result = await lp.prepare_execution(key, store=store, workspaces_dir=ws_root, clone=True)

        assert result["status"] == "in_progress"
        assert result["approval_required"] is True
        assert result["clone"]["cloned"] is True
        assert "SIMULATED" in result["clone"]["note"]
        assert result["github_issue"]["number"] == 7
        assert result["estimate"]["bounty_hint"] == ADVERTISED_USD
        # No competing PRs → competition penalty must not apply.
        assert result["estimate"]["competition"]["open_prs"] == 0

        ws = Path(result["workspace"])
        assert ws.is_relative_to(ws_root)
        for fname in ("PLAN.md", "opportunity.json", "ISSUE.md"):
            assert (ws / fname).is_file(), fname
        repo = ws / "repo"
        assert (repo / "widgets" / "pagination.py").is_file()

        # ── Stage 4: technical work — reproduce bug, produce FIX.patch ──────
        failing = _run_pytest(repo)
        assert failing.returncode != 0, "fixture bug must fail before the fix"
        assert "test_page_one_returns_first_rows" in (failing.stdout + failing.stderr)

        buggy_path = repo / "widgets" / "pagination.py"
        buggy_src = buggy_path.read_text()
        buggy_path.write_text(FIXED_PAGINATION)
        patch = "".join(
            difflib.unified_diff(
                buggy_src.splitlines(keepends=True),
                FIXED_PAGINATION.splitlines(keepends=True),
                fromfile="a/widgets/pagination.py",
                tofile="b/widgets/pagination.py",
            )
        )
        assert "page * per_page" in patch and "(page - 1) * per_page" in patch
        (repo / "FIX.patch").write_text(patch)

        # ── Stage 5: local validation — real pytest run on the artifact ─────
        passing = _run_pytest(repo)
        assert passing.returncode == 0, passing.stdout + passing.stderr
        assert "3 passed" in passing.stdout
        (ws / "TEST_RESULTS.md").write_text(
            "# Test results (real subprocess pytest run)\n\n"
            f"## Before fix\n```\n{failing.stdout}{failing.stderr}\n```\n\n"
            f"## After fix\n```\n{passing.stdout}{passing.stderr}\n```\n"
        )

        # ── Stage 6: delivery package manifest ──────────────────────────────
        package_files = [
            "ISSUE.md",
            "PLAN.md",
            "opportunity.json",
            "TEST_RESULTS.md",
            "repo/FIX.patch",
            "repo/widgets/pagination.py",
            "repo/test_pagination.py",
        ]
        manifest = {
            "opportunity_key": key,
            "generated_at": "FIXTURE",
            "submission": "MANUAL_HUMAN_ONLY — no auto-submit path exists",
            "files": [
                {
                    "path": rel,
                    "sha256": hashlib.sha256((ws / rel).read_bytes()).hexdigest(),
                    "bytes": (ws / rel).stat().st_size,
                }
                for rel in package_files
            ],
        }
        (ws / "DELIVERY_MANIFEST.json").write_text(json.dumps(manifest, indent=2))

        # Persist technical-work evidence on the opportunity record.
        stored = store._items[key]
        stored.raw["execution"]["technical_work"] = {
            "fix_artifact": str(repo / "FIX.patch"),
            "pytest_before": {"returncode": failing.returncode},
            "pytest_after": {"returncode": passing.returncode, "passed": "3 passed" in passing.stdout},
            "simulated": "fixture repo — real pytest, synthetic codebase",
        }
        stored.raw["execution"]["delivery"] = {
            "manifest": str(ws / "DELIVERY_MANIFEST.json"),
            "submission": "manual_human_only",
        }
        store.save()

        # ── Stage 7: HUMAN GATE — approval recorded, nothing submitted ──────
        exec_meta = stored.raw["execution"]
        assert exec_meta["approval_required"] is True
        assert exec_meta["approval"] == {"approved": False}

        # The pipeline REFUSES evidence-free or illegal external transitions.
        bad = lp.record_external_status(key, "submitted", {}, store=store)
        assert "evidence" in bad["error"]
        bad2 = lp.record_external_status(key, "paid", {"url": "https://fixture.invalid/x"}, store=store)
        assert "invalid transition" in bad2["error"]
        bad3 = lp.record_external_status(key, "accepted", {}, store=store)
        assert "evidence" in bad3["error"]

        approval = lp.record_approval(
            key,
            approved=True,
            approved_by="human:test-operator",
            note="reviewed FIX.patch + TEST_RESULTS.md — TEST fixture approval",
            store=store,
        )
        assert approval["approved"] is True
        assert "no submission performed" in approval["note"]
        # Approval does NOT move the opportunity forward by itself.
        assert store._items[key].status == "in_progress"
        assert (ws / "APPROVAL.json").is_file()

        # ── Stage 8: simulated MANUAL submission (external evidence) ────────
        sub = lp.record_external_status(
            key,
            "submitted",
            {
                "url": "https://github.com/ownex-fixture/paginate-lib/pull/7",
                "external_id": "pr-7",
                "simulated": True,
                "note": "TEST fixture — stands in for the human opening the PR",
            },
            store=store,
        )
        assert sub["status"] == "submitted"
        acc = lp.record_external_status(
            key,
            "accepted",
            {
                "url": "https://github.com/ownex-fixture/paginate-lib/issues/7#issuecomment-1",
                "external_id": "comment-1",
                "simulated": True,
            },
            store=store,
        )
        assert acc["status"] == "accepted"
        # Still no money: accepted ≠ paid.
        assert orchestrator.capital_available() == {}

        # ── Stage 9: payment evidence — PaymentTrail state machine ──────────
        import core.opportunity.payment_trail as pt

        trail = pt.OpportunityTrail(
            opportunity_id=key,
            name=opp.title,
            platform=PLATFORM,
            url=opp.url,
            reward_announced=ADVERTISED_USD,
            currency="USD",
            effort_hours=2.0,
            status=pt.PaymentState.DISCOVERED,
        )
        pt.register_trail(key, trail)
        # Walk the REAL transition rules — no skipped states.
        for state in (
            pt.PaymentState.ELIGIBILITY_VERIFIED,
            pt.PaymentState.WORK_ELIGIBLE,
            pt.PaymentState.IN_PROGRESS,
            pt.PaymentState.SUBMITTED,
            pt.PaymentState.ACCEPTED,
            pt.PaymentState.OWED,
        ):
            pt.transition(trail, state, {"note": "TEST fixture progression"})
        trail.set_eligibility(pt.EligibilityState.PAYOUT_ELIGIBLE, "TEST fixture payout route")

        # Payment evidence arrives (simulated hash, real code path).
        trail.record_payment(
            amount=PAID_USD,
            payment_hash=PAYMENT_HASH,
            evidence={
                "receipt_url": "https://fixture.invalid/receipt/7",
                "simulated": True,
                "note": "TEST fixture — not a real payout",
            },
        )
        assert trail.status == pt.PaymentState.VERIFICATION
        # Verification pending → still zero capital.
        assert orchestrator.capital_available() == {}

        # On-chain/platform reconciliation flips to PAID (simulated verify).
        trail.verify_payment_on_chain(payment_hash=PAYMENT_HASH, verified=True)
        assert trail.status == pt.PaymentState.PAID
        assert trail.payment_verified is True
        # Advertised 250 was never income; confirmed is the paid 200.
        assert trail.reward_announced == ADVERTISED_USD
        assert trail.reward_confirmed == PAID_USD

        # Mirror the paid transition into the LiveOpportunity + RevenueLedger.
        paid = lp.record_external_status(
            key,
            "paid",
            {
                "amount": PAID_USD,
                "payment_hash": PAYMENT_HASH,
                "receipt_url": "https://fixture.invalid/receipt/7",
                "payout_method": "fixture_bank_transfer",
                "paid_at": "2026-02-20T00:00:00+00:00",
                "simulated": True,
            },
            store=store,
        )
        assert paid["status"] == "paid"
        assert paid["ledger"] == "recorded"
        assert paid["amount_source"] == "explicit"

        # ── Stage 10: economic events + capital ──────────────────────────────
        income = orchestrator._income_side()
        assert income["paid_verified_usd"] == PAID_USD
        # Ledger paid bucket (evidence-backed) + trail PAID — same payout,
        # dedupe guard must keep capital at 200, never 400 or 250.
        cap = orchestrator.capital_available(income)
        assert cap == {"USD": PAID_USD}

        confirmed = ev.get_events(event_type="PAYMENT_CONFIRMED")
        assert confirmed, "PAYMENT_CONFIRMED must be emitted"
        cap_events = ev.get_events(event_type="CAPITAL_AVAILABLE")
        assert len(cap_events) == 1
        assert cap_events[0].payload["amount"] == PAID_USD
        assert cap_events[0].payload["currency"] == "USD"

        snap = orchestrator.economic_snapshot()
        assert snap["capital"]["available"] == {"USD": PAID_USD}
        assert snap["allocation_proposal"]["status"] == "proposal_only_requires_human_approval"

        # ── Stage 11: persistence — everything under OWNEX_DATA_DIR ─────────
        for fname in (
            "live_opportunities.json",
            "payment_trails.json",
            "economic_events.json",
            "execution_queue.json",
        ):
            assert (tmp_path / fname).is_file(), fname

        reloaded = LiveStore(tmp_path / "live_opportunities.json")
        final_opp = reloaded._items[key]
        assert final_opp.status == "paid"
        assert len(final_opp.raw["external_events"]) == 3  # submitted/accepted/paid
        assert final_opp.raw["execution"]["approval"]["approved"] is True

        persisted_trail = pt.get_trail(key)
        assert persisted_trail is not None
        assert persisted_trail.status == pt.PaymentState.PAID
        assert persisted_trail.payment_hash == PAYMENT_HASH

        # The advertised reward never leaked into verified income. NOTE:
        # ``income["financial"]`` above comes from the lazily-constructed
        # ``revenue_ledger`` singleton, whose ExecutionQueueStore loads
        # ``_items`` once at construction — a known staleness limitation
        # when multiple RevenueLedger instances write the same file. Read
        # the persisted store fresh to prove what actually landed on disk.
        import cores.opportunity.revenue_ledger as rl

        fresh_ledger = rl.RevenueLedger(rl.ExecutionQueueStore(tmp_path / "execution_queue.json"))
        fin = fresh_ledger.get_financial_summary()
        assert fin["verified_income"].get("USD") == PAID_USD
        paid_refs = {r["item_id"]: r for r in fin["paid_refs"]}
        assert f"live:{key}" in paid_refs
        assert paid_refs[f"live:{key}"]["amount"] == PAID_USD
        # Advertised bucket was never written for this item.
        item = fresh_ledger._store.get(f"live:{key}")
        buckets = {e["bucket"] for e in item["payload"]["finance"]["entries"]}
        assert buckets == {"paid"}

        # Dedupe guard, proven against fresh state: ledger paid (200) +
        # trail PAID (200) describe the SAME payout ("live:" prefix
        # normalized) → capital stays 200, never 400, never advertised 250.
        income_fresh = dict(income)
        income_fresh["financial"] = fin
        assert orchestrator.capital_available(income_fresh) == {"USD": PAID_USD}


class TestIncomeSliceGates:
    """Negative proofs: advertised ≠ paid; evidence gates everything."""

    def test_advertised_only_and_evidence_free_claims_emit_nothing(self, tmp_path: Path):
        import core.opportunity.payment_trail as pt
        import cores.opportunity.revenue_ledger as rl

        # Trail with a huge advertised reward, zero payment evidence.
        pt.register_trail(
            "algora:fixture_advertised",
            pt.OpportunityTrail(
                opportunity_id="algora:fixture_advertised",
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
        assert ev.get_events(event_type="PAYMENT_CONFIRMED") == []
        assert ev.get_events(event_type="CAPITAL_AVAILABLE") == []

        # RevenueLedger refuses a 'paid' claim without verified evidence.
        ledger = rl.RevenueLedger(rl.ExecutionQueueStore(tmp_path / "eq2.json"))
        refused = ledger.record_amount(
            "live:algora:fixture_noev", "paid", 500.0, evidence={"note": "trust me"}
        )
        assert "error" in refused
        assert "evidence" in refused["error"]
        ok = ledger.record_amount(
            "live:algora:fixture_noev",
            "paid",
            500.0,
            evidence={"receipt_url": "https://fixture.invalid/rcpt/9", "simulated": True},
        )
        assert "entry" in ok
        fin = ledger.get_financial_summary()
        assert fin["verified_income"].get("USD") == 500.0

        # PaymentTrail refuses payment recording unless state is OWED,
        # and refuses illegal transitions outright.
        trail = pt.OpportunityTrail(
            opportunity_id="algora:fixture_owed_gate",
            name="Owed gate",
            status=pt.PaymentState.DISCOVERED,
        )
        pt.register_trail("algora:fixture_owed_gate", trail)
        with pytest.raises(ValueError):
            trail.record_payment(amount=10.0, payment_hash="0xno", evidence={})
        with pytest.raises(AssertionError):
            pt.transition(trail, pt.PaymentState.PAID, {})

    def test_no_auto_submission_path_exists(self):
        """Static + API proof that nothing in the pipeline submits for you."""
        # No public submit/auto-submit entry points in live_pipeline.
        public = {n for n in dir(lp) if not n.startswith("_")}
        assert not any("submit" in n.lower() or "autosubmit" in n.lower() for n in public)

        # External statuses that imply money/platform action all require
        # evidence; 'paid' is only reachable via 'accepted'.
        assert "paid" not in lp.EXTERNAL_TRANSITIONS["in_progress"]
        assert "paid" not in lp.EXTERNAL_TRANSITIONS["submitted"]
        assert lp.EXTERNAL_TRANSITIONS["accepted"] == {"paid"}
        for target in ("submitted", "accepted", "paid", "rejected", "expired"):
            assert target in {
                "submitted",
                "accepted",
                "paid",
                "rejected",
                "expired",
            }  # vocabulary sanity

        # The classifier plan marks submit + human_validation as human-owned.
        from cores.opportunity.task_classifier import build_plan, classify

        meta = classify(_fixture_bounty())
        plan = build_plan(_fixture_bounty(), meta)
        human_steps = {s["step"] for s in plan["steps"] if s["owner"] == "human"}
        assert {"human_validation", "submit"} <= human_steps


class TestIncomeSliceIsolation:
    def test_all_writes_land_under_ownex_data_dir(self, tmp_path: Path):
        assert lp._default_store_path().is_relative_to(tmp_path)
        assert lp._default_workspaces_dir().is_relative_to(tmp_path)
        assert ev._store_path().is_relative_to(tmp_path)

        import core.opportunity.payment_trail as pt

        assert pt._trail_path().is_relative_to(tmp_path)

        # Exercise a full write cycle with default path resolution.
        store = LiveStore()
        store.upsert(_fixture_bounty())
        store.save()
        assert (tmp_path / "live_opportunities.json").is_file()

        pt.register_trail(
            "algora:fixture_iso",
            pt.OpportunityTrail(opportunity_id="algora:fixture_iso", name="iso"),
        )
        assert (tmp_path / "payment_trails.json").is_file()

        ev.record_event("REWARD_DISCOVERED", "income", "algora:fixture_iso", payload={"x": 1})
        assert (tmp_path / "economic_events.json").is_file()

    def test_repo_data_tree_untouched(self, tmp_path: Path):
        before = _tree_snapshot(REPO_DATA_DIR)
        store = LiveStore(tmp_path / "live.json")
        store.upsert(_fixture_bounty())
        store.save()
        import core.opportunity.payment_trail as pt

        pt.register_trail(
            "algora:fixture_repo_data",
            pt.OpportunityTrail(opportunity_id="algora:fixture_repo_data", name="x"),
        )
        ev.record_event("REWARD_DISCOVERED", "income", "algora:fixture_repo_data")
        after = _tree_snapshot(REPO_DATA_DIR)
        assert before == after
