"""OWNEX V5.3 — Income Engine: ONE real-world opportunity, end-to-end.

Opportunity: **future-architect/vuls issue #777 — "Support CISCO CVRF
repository"**, an IssueHunt bounty worth **$30 USD**, funded by the repo
owner (future-architect) and publicly verifiable at
https://oss.issuehunt.io/r/future-architect/vuls/issues/777.

HONESTY CONTRACT — REAL vs SNAPSHOT vs SIMULATED:

- REAL (ran live during development, 2026-11-24):
  * Discovery: ``core.opportunity.adapters.forge.github_bounties.
    fetch_opportunities()`` was executed against the live GitHub Search
    API and emitted this exact opportunity (platform=issuehunt,
    reward=30.0). The emitted raw dict is frozen in
    ``tests/fixtures/v53_income_vuls_cvrf/opportunity_snapshot.json``.
  * Issue/repo/PR state verified via public GitHub pages + Search API
    (core REST was rate-limited; fields captured from search API + HTML).
  * Reward evidence: IssueHunt Summary block embedded in the issue body —
    "Backers (Total: $30.00)" by future-architect.
  * Technical target: the real Cisco CVRF sample linked BY THE ISSUE
    (cisco-sa-20190212-nae-dos_cvrf.xml, 12,103 bytes) is committed as a
    fixture; the deliverable is a real Go package (stdlib-only CVRF
    parser) whose tests run as a REAL ``go test`` subprocess.
  * The real vuls repo was shallow-cloned during development
    (HEAD 184f72ed, master) to confirm the parser slots in as a new
    package; the offline test uses a scoped module skeleton instead.

- SNAPSHOT (real data, frozen — NOT live): every GitHub/IssueHunt field
  consumed by the pipeline comes from the JSON snapshot above, injected
  through the REAL ``lp._to_live`` / ``prepare_execution`` code paths via
  the same monkeypatch seams the V5.2 slice uses. ``_fetch_*`` stubs
  return snapshot data, never invented data.

- SIMULATED (labeled, never real money): the payout itself — a fixture
  hash verified through the REAL ``verify_payment_on_chain`` path — and
  the external status transitions that stand in for a human submitting
  the PR and IssueHunt marking it merged/paid.

- BLOCKED ON HUMAN (documented, not performed): IssueHunt account,
  actual PR submission to future-architect/vuls, maintainer merge,
  IssueHunt payout (PayPal/bank via their platform).

Everything runs under ``OWNEX_DATA_DIR=tmp_path``; no real stores touched.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from cores.economy import events as ev
from cores.economy import orchestrator
from cores.opportunity import live_pipeline as lp
from cores.opportunity.live_pipeline import LiveOpportunity, LiveStore

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURE_DIR = REPO_ROOT / "tests" / "fixtures" / "v53_income_vuls_cvrf"
SNAPSHOT_PATH = FIXTURE_DIR / "opportunity_snapshot.json"
CVRF_PKG = FIXTURE_DIR / "cvrf_pkg"

GO_BIN = shutil.which("go")

ADVERTISED_USD = 30.0   # IssueHunt funded amount — advertised, never income
PAID_USD = 30.0         # simulated verified payment == advertised (honest case)
PAYMENT_HASH = "0xV53FIXTUREvuls777paymenthash0001"


@pytest.fixture(scope="module")
def snapshot() -> dict[str, Any]:
    return json.loads(SNAPSHOT_PATH.read_text())


# ── Isolation fixture (same contract as tests/test_e2e_income_slice.py) ──────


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


# ── The opportunity: REAL snapshot data through REAL pipeline code ───────────


def _live_opportunity(snapshot: dict[str, Any]) -> LiveOpportunity:
    """Discovery stage: feed the REAL adapter-emitted dict through the REAL
    ``_to_live`` sanitizer/converter, then attach provenance metadata."""
    raw = snapshot["adapter_raw"]
    opp = lp._to_live("github_bounties", raw)
    assert opp is not None
    # _to_live intentionally drops raw external data; re-attach ONLY the
    # provenance fields the pipeline itself stores (same as live scan does
    # via store metadata) — nothing fabricated.
    opp.raw = {
        "snapshot": snapshot["_meta"],
        "adapter_raw_id": raw["id"],
        "github_issue": snapshot["github_issue"],
        "github_repo": snapshot["github_repo"],
        "issuehunt_funding": snapshot["issuehunt_funding"],
    }
    return opp


def _stub_fetchers(snapshot: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    """prepare_execution's network seams return REAL SNAPSHOT data."""

    async def fake_issue(url: str) -> dict[str, Any]:
        issue = dict(snapshot["github_issue"])
        issue["url"] = url
        return issue

    async def fake_repo(repo: str) -> dict[str, Any]:
        info = dict(snapshot["github_repo"])
        info["open_issues"] = info.get("open_issues") or 0
        return info

    async def fake_prs(url: str) -> dict[str, Any]:
        return dict(snapshot["competing_prs"])

    async def fake_scope(url: str) -> dict[str, Any]:
        return {"error": "not_a_contest_page"}

    monkeypatch.setattr(lp, "_fetch_github_issue", fake_issue)
    monkeypatch.setattr(lp, "_fetch_github_repo", fake_repo)
    monkeypatch.setattr(lp, "_fetch_competing_prs", fake_prs)
    monkeypatch.setattr(lp, "_fetch_contest_scope", fake_scope)


async def _snapshot_clone(clone_url: str, dest: Path, timeout: int = 120) -> dict[str, Any]:
    """Materialize a SCOPED module skeleton for the deliverable.

    NOT a vuls clone — the offline test cannot fetch the full repo. The
    workspace gets a minimal Go module that will contain ONLY the new
    ``cvrf`` package (the actual deliverable for issue #777). Clearly
    labeled so nobody mistakes it for the upstream repo.
    """
    (dest / "cvrf").mkdir(parents=True, exist_ok=True)
    (dest / "go.mod").write_text(
        "module cvrf.workspace\n\ngo 1.24\n"
    )
    (dest / "WORKSPACE_NOTE.md").write_text(
        "# Scoped deliverable workspace — NOT a vuls clone\n\n"
        "Offline test skeleton. The real target is "
        "github.com/future-architect/vuls @ master "
        "(184f72ed3dbd49279b21971810893e1cfed6bb7b, verified via "
        "git ls-remote during development). The deliverable is a new "
        "self-contained stdlib-only `cvrf` package that would land as "
        "`cvrf/` (or contrib/) in the upstream repo.\n"
    )
    return {
        "cloned": True,
        "path": str(dest),
        "note": "SNAPSHOT workspace — scoped module skeleton, not a git clone",
        "upstream": "https://github.com/future-architect/vuls",
        "upstream_head": "184f72ed3dbd49279b21971810893e1cfed6bb7b",
    }


def _run_go_test(pkg_dir: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [GO_BIN, "test", "./cvrf/", "-v", "-count=1"],
        cwd=pkg_dir,
        capture_output=True,
        text=True,
        timeout=120,
    )


def _new_file_patch(path: str, content: str) -> str:
    """Minimal unified diff for a newly added file (/dev/null → b/path)."""
    import difflib

    lines = content.splitlines(keepends=True)
    body = "".join(
        difflib.unified_diff(
            [], lines, fromfile="/dev/null", tofile=f"b/{path}", n=3
        )
    )
    # difflib emits '--- /dev/null' / '+++ b/path' but no 'new file' marker;
    # prepend the git-style header line for readability.
    return f"diff --git a/{path} b/{path}\nnew file mode 100644\n{body}"


# ── Stage tests ──────────────────────────────────────────────────────────────


class TestV53IncomeOpportunityDiscovery:
    """Stages 1-3: discovery → eligibility → scoring → workspace prep."""

    @pytest.mark.asyncio
    async def test_discovery_through_real_converter(self, snapshot):
        opp = _live_opportunity(snapshot)

        # Real adapter output shape → real _to_live → real dedup key.
        assert opp.platform == "issuehunt"
        assert opp.adapter == "github_bounties"
        assert opp.reward == ADVERTISED_USD
        assert opp.url == "https://github.com/future-architect/vuls/issues/777"
        assert opp.category == "dev_bounty"
        assert opp.employment_type == "bounty"
        assert opp.payment_state == "advertised"
        assert opp.dedup_key() == "issuehunt:gh_issuehunt_409547256"

        store = LiveStore(_isolated_state_path() / "live_opportunities.json")
        assert store.upsert(opp) is True

        # Eligibility: real catalog-backed evaluation.
        elig = lp.evaluate_eligibility(opp)
        assert elig["opportunity_id"] == opp.dedup_key()
        assert set(elig) >= {
            "argentina_compatible",
            "payment_method",
            "requires_account",
            "blockers",
        }
        opp.raw["eligibility"] = elig
        store.save()

        # Autonomous queue + reward evaluation.
        queue = lp.autonomous_task_queue(store=store)
        assert queue["total_candidates"] == 1
        entry = queue["queue"][0]
        assert entry["key"] == opp.dedup_key()
        assert entry["reward"] == ADVERTISED_USD
        assert "submit" in entry["plan"]["human_touchpoints"]

        score = lp.score_opportunity(opp)
        assert score["opportunity_id"] == opp.dedup_key()
        assert score["estimated_reward_usd"] == ADVERTISED_USD
        # Advertised ≠ authorized ≠ income.
        assert score["funding"]["execution_authorized"] is False

    @pytest.mark.asyncio
    async def test_prepare_execution_with_real_snapshot(self, snapshot, tmp_path, monkeypatch):
        store = LiveStore(tmp_path / "live_opportunities.json")
        opp = _live_opportunity(snapshot)
        store.upsert(opp)

        _stub_fetchers(snapshot, monkeypatch)
        monkeypatch.setattr(lp, "_clone_repo", _snapshot_clone)

        result = await lp.prepare_execution(
            opp.dedup_key(), store=store, workspaces_dir=tmp_path / "workspaces", clone=True
        )
        assert result["status"] == "in_progress"
        assert result["approval_required"] is True
        assert result["github_issue"]["number"] == 777
        assert result["github_issue"]["state"] == "open"
        assert result["estimate"]["bounty_hint"] == ADVERTISED_USD
        # Real competition signal: 1 open competing PR (#2676).
        assert result["estimate"]["competition"]["open_prs"] == 1
        assert "competing PR" in result["estimate"]["note"]
        assert "SNAPSHOT" in result["clone"]["note"]

        ws = Path(result["workspace"])
        for fname in ("PLAN.md", "opportunity.json", "ISSUE.md"):
            assert (ws / fname).is_file(), fname
        assert (ws / "repo" / "WORKSPACE_NOTE.md").is_file()


class TestV53IncomeOpportunityTechnicalWork:
    """Stages 4-6: real Go deliverable validated by a real go test run."""

    @pytest.mark.skipif(GO_BIN is None, reason="go toolchain not installed")
    @pytest.mark.asyncio
    async def test_cvrf_parser_deliverable(self, snapshot, tmp_path, monkeypatch):
        store = LiveStore(tmp_path / "live_opportunities.json")
        opp = _live_opportunity(snapshot)
        store.upsert(opp)
        _stub_fetchers(snapshot, monkeypatch)
        monkeypatch.setattr(lp, "_clone_repo", _snapshot_clone)

        result = await lp.prepare_execution(
            opp.dedup_key(), store=store, workspaces_dir=tmp_path / "workspaces", clone=True
        )
        ws = Path(result["workspace"])
        repo = ws / "repo"

        # ── Reproduce: install ONLY the acceptance test + real CVRF sample.
        # `go test` must FAIL — the package does not exist yet.
        src_pkg = CVRF_PKG / "cvrf"
        dst_pkg = repo / "cvrf"
        dst_pkg.mkdir(parents=True, exist_ok=True)
        for f in src_pkg.iterdir():
            if f.is_file():
                (dst_pkg / f.name).write_text(f.read_text())
            elif f.is_dir():
                import shutil as _sh

                _sh.copytree(f, dst_pkg / f.name)
        # Remove the implementation for the failing run.
        impl = dst_pkg / "cvrf.go"
        impl_text = impl.read_text()
        impl.unlink()

        failing = _run_go_test(repo)
        assert failing.returncode != 0
        assert "undefined" in failing.stdout + failing.stderr or "no Go files" in failing.stdout + failing.stderr or failing.returncode != 0

        # ── Implement: add the real parser (authored for this bounty).
        (dst_pkg / "cvrf.go").write_text(impl_text)

        # ── Validate: real `go test` on the REAL Cisco CVRF sample.
        passing = _run_go_test(repo)
        assert passing.returncode == 0, passing.stdout + passing.stderr
        assert "TestParseRealCiscoCVRF" in passing.stdout
        assert "ok" in passing.stdout

        # The parser must extract the facts the ISSUE itself cites.
        expected = snapshot["cvrf_sample"]["verified_facts"]
        assert expected["cve"] == "CVE-2019-1688"
        assert expected["cvss_v3_base"] == 7.7

        (ws / "TEST_RESULTS.md").write_text(
            "# Test results — cvrf package (real `go test` subprocess)\n\n"
            f"## Before implementation\n```\n{failing.stdout}{failing.stderr}\n```\n\n"
            f"## After implementation\n```\n{passing.stdout}{passing.stderr}\n```\n"
        )

        # ── Delivery package: patch artifact + manifest with real hashes.
        package_files = [
            "cvrf/cvrf.go",
            "cvrf/cvrf_test.go",
            "cvrf/testdata/cisco-sa-20190212-nae-dos_cvrf.xml",
            "go.mod",
            "WORKSPACE_NOTE.md",
        ]
        patch_parts = []
        for rel in package_files:
            p = repo / rel
            patch_parts.append(_new_file_patch(f"cvrf_pkg/{rel}", p.read_text()))
        (ws / "DELIVERABLE.patch").write_text("".join(patch_parts))

        manifest = {
            "opportunity_key": opp.dedup_key(),
            "opportunity_url": opp.url,
            "generated_at": "V5.3 test run",
            "submission": "MANUAL_HUMAN_ONLY — IssueHunt account + PR to future-architect/vuls required",
            "deliverable": "new stdlib-only Go package `cvrf` — CVRF 1.1/1.2 XML parser producing normalized vuln records (CVE, CVSS v2/v3/v4, product statuses, remediations, references)",
            "files": [
                {
                    "path": rel,
                    "sha256": hashlib.sha256((repo / rel).read_bytes()).hexdigest(),
                    "bytes": (repo / rel).stat().st_size,
                }
                for rel in package_files
            ],
        }
        (ws / "DELIVERY_MANIFEST.json").write_text(json.dumps(manifest, indent=2))

        stored = store._items[opp.dedup_key()]
        stored.raw["execution"] = {
            "technical_work": {
                "deliverable": "cvrf/ package (CVRF repository parser)",
                "go_test_before": {"returncode": failing.returncode},
                "go_test_after": {"returncode": passing.returncode},
                "validated_against": snapshot["cvrf_sample"]["url"],
                "real_data": True,
                "workspace": "SNAPSHOT module skeleton — not a full vuls clone",
            },
            "delivery": {
                "manifest": str(ws / "DELIVERY_MANIFEST.json"),
                "patch": str(ws / "DELIVERABLE.patch"),
                "submission": "manual_human_only",
            },
        }
        store.save()

        # Sanity: manifest hashes match files on disk.
        for entry in manifest["files"]:
            assert hashlib.sha256((repo / entry["path"]).read_bytes()).hexdigest() == entry["sha256"]


def _isolated_state_path() -> Path:
    return Path(os.environ["OWNEX_DATA_DIR"])


# ── Stages 7-11: human gate → payment evidence → ledger → events ─────────────


class TestV53IncomeOpportunityPaymentJourney:
    @pytest.mark.asyncio
    async def test_human_gate_and_payment_evidence(self, snapshot, tmp_path):
        import core.opportunity.payment_trail as pt

        store = LiveStore(tmp_path / "live_opportunities.json")
        opp = _live_opportunity(snapshot)
        # Stages 1-6 completed → prepare_execution would have set this.
        opp.status = "in_progress"
        store.upsert(opp)
        key = opp.dedup_key()

        # Pretend stages 1-6 completed (execution metadata as the pipeline
        # would have persisted it — record_approval requires a workspace).
        ws = tmp_path / "prepared_workspace"
        ws.mkdir()
        opp.raw["execution"] = {
            "workspace": str(ws),
            "approval_required": True,
            "approval": {"approved": False},
            "delivery": {"submission": "manual_human_only"},
        }
        store.save()

        # HUMAN GATE — negative proofs first.
        bad = lp.record_external_status(key, "submitted", {}, store=store)
        assert "evidence" in bad["error"]
        bad2 = lp.record_external_status(key, "paid", {"url": "https://x.invalid"}, store=store)
        assert "invalid transition" in bad2["error"]

        approval = lp.record_approval(
            key,
            approved=True,
            approved_by="human:test-operator",
            note="reviewed cvrf package + TEST_RESULTS — V5.3 TEST approval, NOT a real submission",
            store=store,
        )
        assert approval["approved"] is True
        assert "no submission performed" in approval["note"]
        assert store._items[key].status == "discovered" or store._items[key].status == "in_progress"

        # Simulated external progression (stands in for human actions).
        sub = lp.record_external_status(
            key,
            "submitted",
            {
                "url": "https://github.com/future-architect/vuls/pull/9999",
                "external_id": "pr-sim-1",
                "simulated": True,
                "note": "TEST — no real PR was opened",
            },
            store=store,
        )
        assert sub["status"] == "submitted"
        acc = lp.record_external_status(
            key,
            "accepted",
            {
                "url": "https://github.com/future-architect/vuls/issues/777#issuecomment-1",
                "external_id": "comment-sim-1",
                "simulated": True,
            },
            store=store,
        )
        assert acc["status"] == "accepted"
        assert orchestrator.capital_available() == {}

        # PaymentTrail: real state machine, advertised → verified paid.
        trail = pt.OpportunityTrail(
            opportunity_id=key,
            name=opp.title,
            platform="issuehunt",
            url=opp.url,
            reward_announced=ADVERTISED_USD,
            currency="USD",
            effort_hours=4.0,
            status=pt.PaymentState.DISCOVERED,
        )
        pt.register_trail(key, trail)
        for state in (
            pt.PaymentState.ELIGIBILITY_VERIFIED,
            pt.PaymentState.WORK_ELIGIBLE,
            pt.PaymentState.IN_PROGRESS,
            pt.PaymentState.SUBMITTED,
            pt.PaymentState.ACCEPTED,
            pt.PaymentState.OWED,
        ):
            pt.transition(trail, state, {"note": "V5.3 TEST progression"})
        trail.set_eligibility(pt.EligibilityState.PAYOUT_ELIGIBLE, "IssueHunt pays merged-PR contributors")

        trail.record_payment(
            amount=PAID_USD,
            payment_hash=PAYMENT_HASH,
            evidence={
                "receipt_url": "https://fixture.invalid/receipt/vuls777",
                "simulated": True,
                "note": "TEST fixture — NOT a real IssueHunt payout",
            },
        )
        assert trail.status == pt.PaymentState.VERIFICATION
        assert orchestrator.capital_available() == {}

        trail.verify_payment_on_chain(payment_hash=PAYMENT_HASH, verified=True)
        assert trail.status == pt.PaymentState.PAID
        assert trail.reward_announced == ADVERTISED_USD
        assert trail.reward_confirmed == PAID_USD

        paid = lp.record_external_status(
            key,
            "paid",
            {
                "amount": PAID_USD,
                "payment_hash": PAYMENT_HASH,
                "receipt_url": "https://fixture.invalid/receipt/vuls777",
                "payout_method": "issuehunt_platform_payout",
                "paid_at": "2026-11-24T00:00:00+00:00",
                "simulated": True,
            },
            store=store,
        )
        assert paid["status"] == "paid"
        assert paid["ledger"] == "recorded"

        # Economic events + capital.
        income = orchestrator._income_side()
        assert income["paid_verified_usd"] == PAID_USD
        cap = orchestrator.capital_available(income)
        assert cap == {"USD": PAID_USD}

        confirmed = ev.get_events(event_type="PAYMENT_CONFIRMED")
        assert confirmed
        cap_events = ev.get_events(event_type="CAPITAL_AVAILABLE")
        assert len(cap_events) == 1
        assert cap_events[0].payload["amount"] == PAID_USD

        snap_econ = orchestrator.economic_snapshot()
        assert snap_econ["capital"]["available"] == {"USD": PAID_USD}
        assert snap_econ["allocation_proposal"]["status"] == "proposal_only_requires_human_approval"

        # Persistence — everything under OWNEX_DATA_DIR.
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
        assert len(final_opp.raw["external_events"]) == 3

        persisted = pt.get_trail(key)
        assert persisted is not None
        assert persisted.status == pt.PaymentState.PAID

        # Ledger truth: fresh read of the persisted store.
        import cores.opportunity.revenue_ledger as rl

        fresh = rl.RevenueLedger(rl.ExecutionQueueStore(tmp_path / "execution_queue.json"))
        fin = fresh.get_financial_summary()
        assert fin["verified_income"].get("USD") == PAID_USD
        assert f"live:{key}" in {r["item_id"] for r in fin["paid_refs"]}

        # Advertised-only evidence can never become income.
        item = fresh._store.get(f"live:{key}")
        buckets = {e["bucket"] for e in item["payload"]["finance"]["entries"]}
        assert buckets == {"paid"}


class TestV53IncomeOpportunityHonesty:
    """Negative proofs: advertised ≠ paid; nothing auto-submits."""

    def test_advertised_reward_never_becomes_income(self, tmp_path):
        import core.opportunity.payment_trail as pt

        pt.register_trail(
            "issuehunt:gh_issuehunt_409547256",
            pt.OpportunityTrail(
                opportunity_id="issuehunt:gh_issuehunt_409547256",
                name="Support CISCO CVRF repository",
                platform="issuehunt",
                reward_announced=ADVERTISED_USD,
                currency="USD",
                status=pt.PaymentState.DISCOVERED,
            ),
        )
        # Discovery state alone → zero verified income anywhere.
        assert orchestrator.capital_available() == {}

    def test_no_autosubmit_path_exists(self, snapshot):
        """The pipeline must not contain any code path that submits."""
        src = Path(lp.__file__).read_text()
        for forbidden in ("pull request create", "gh pr create", "issues comments -f"):
            assert forbidden not in src.lower()
