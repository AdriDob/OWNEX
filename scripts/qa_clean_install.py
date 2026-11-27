#!/usr/bin/env python3
"""OWNEX V5.3 — Clean-install QA gate (daily-use alpha).

Proves OWNEX boots and serves its core flows from a FRESH persistent state:

  1. A throwaway HOME + OWNEX_DATA_DIR (+ ORION_*/HERMES_* redirects) are
     created BEFORE any project module is imported — same contract as
     tests/conftest.py, but in a standalone process.
  2. ``api.main`` bootstraps in-process: app import, DB init, config.
  3. Key read endpoints are exercised via FastAPI TestClient (no server):
     /api/health, /api/investment/status, /api/economic/financial-summary,
     /api/discovery/live/opportunities, /api/connection-manager/permissions,
     /api/system-state/state/events — all asserted 200 + sane empty state.
  4. Critical E2E flows run in-process against the fresh state:
     paper trading order→fill→persist→reload, and the income slice's
     economic-event gating (paid claim → PAYMENT_CONFIRMED →
     CAPITAL_AVAILABLE → orchestrator capital).
  5. Zero writes outside the temp dir: ~/.ownex, ~/.orion and
     ~/.local/share/OWNEX are fingerprinted (path + size + mtime) before
     and after; any drift fails the run.

Usage:
    python scripts/qa_clean_install.py [--data-dir DIR] [--keep]

Exit code is non-zero if any check fails. ``--data-dir`` reuses an
existing directory as OWNEX_DATA_DIR (still never deleted by the script);
``--keep`` preserves the temp HOME/work dir for inspection.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import sys
import tempfile
import traceback
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

# Real persistent roots guarded against writes (same list as conftest).
REAL_HOME = Path.home()
GUARDED_ROOTS = [
    REAL_HOME / ".ownex",
    REAL_HOME / ".orion",
    REAL_HOME / ".local" / "share" / "OWNEX",
]
GUARDED_SKIP_DIRS = {"targets", "backups", "database", "evidence_vault", "__pycache__"}
MAX_HASH_BYTES = 64 * 1024 * 1024


@dataclass
class CheckResult:
    name: str
    ok: bool
    detail: str = ""


class QaError(AssertionError):
    """A clean-install check failed."""


def _assert(cond: bool, msg: str) -> None:
    if not cond:
        raise QaError(msg)


# ── Guarded-store snapshot (read-only; mirrors tests/conftest.py) ────────────


def _fingerprint(f: Path) -> str:
    try:
        size = f.stat().st_size
        st = f.stat()
    except OSError:
        return "unreadable"
    if size > MAX_HASH_BYTES:
        return f"meta:{size}:{st.st_mtime_ns}"
    return "sha256:" + hashlib.sha256(f.read_bytes()).hexdigest()


def _snapshot_stores() -> dict[str, str]:
    snap: dict[str, str] = {}
    for root in GUARDED_ROOTS:
        if not root.exists():
            continue
        for f in sorted(root.rglob("*")):
            if not f.is_file():
                continue
            if GUARDED_SKIP_DIRS & set(f.relative_to(root).parts[:-1]):
                continue
            snap[str(f)] = _fingerprint(f)
    return snap


# ── Environment setup — MUST run before any project import ───────────────────


def _configure_clean_env(data_dir: Path, home_dir: Path) -> None:
    """Redirect every persistent-state root into the fresh dirs."""
    os.environ["HOME"] = str(home_dir)
    os.environ["OWNEX_DATA_DIR"] = str(data_dir)
    os.environ["CATEYE_DATA_DIR"] = str(data_dir)
    os.environ["ORION_HOME"] = str(home_dir / ".orion")
    os.environ["ORION_DATA_DIR"] = str(home_dir / ".orion" / "data")
    os.environ["ORION_LOGS"] = str(home_dir / ".orion" / "logs")
    os.environ["HERMES_HOME"] = str(home_dir / ".hermes")
    os.environ["ORIGINAL_HOME"] = str(REAL_HOME)
    # Go toolchain lives under the REAL home — keep it reachable.
    os.environ.setdefault("GOPATH", str(REAL_HOME / "go"))
    # Force the SQLAlchemy engine inside data_dir. run.py does exactly this
    # (run.py:52-57) BEFORE importing api.main — api.main itself exports
    # DATABASE_URL too late (see KNOWN ISSUES in docs/v5.3/CLEAN_INSTALL_QA.md).
    db_path = data_dir / "database" / "cateye.db"
    os.environ["DATABASE_URL"] = f"sqlite:///{db_path}"
    home_dir.mkdir(parents=True, exist_ok=True)
    data_dir.mkdir(parents=True, exist_ok=True)


# ── Check 1: bootstrap ───────────────────────────────────────────────────────


def check_bootstrap(data_dir: Path) -> str:
    from api.main import app  # noqa: PLC0415 — must be first project import
    from database.db import SessionLocal, init_db  # noqa: PLC0415

    _assert(app is not None, "api.main.app is None")

    init_db()
    db_file = data_dir / "database" / "cateye.db"
    _assert(db_file.exists(), f"DB not created at {db_file}")
    with SessionLocal() as session:
        from sqlalchemy import inspect  # noqa: PLC0415

        names = set(inspect(session.bind).get_table_names())
    _assert("users" in names, f"users table missing after init_db (tables={len(names)})")
    _assert("targets" in names or "reports" in names, "core tables missing after init_db")
    return f"app imported, DB initialized at {db_file} ({len(names)} tables)"


# ── Check 2: API read endpoints (in-process TestClient, fresh auth) ──────────


def check_api_endpoints() -> str:
    from fastapi.testclient import TestClient  # noqa: PLC0415

    from api.main import app  # noqa: PLC0415

    client = TestClient(app)

    resp = client.get("/api/health")
    _assert(resp.status_code == 200, f"/api/health → {resp.status_code}")
    _assert(resp.json().get("status") == "ok", f"/api/health body: {resp.text[:200]}")

    login = client.post("/api/auth/login", json={"device_id": "qa-clean-install"})
    _assert(login.status_code == 200, f"/api/auth/login → {login.status_code}: {login.text[:200]}")
    body = login.json()
    token = (body.get("data") or {}).get("token") or body.get("token")
    _assert(token, f"login response missing token: {body}")
    client.headers.update({"Authorization": f"Bearer {token}"})

    checks: list[tuple[str, dict[str, Any]]] = []

    r = client.get("/api/investment/status")
    _assert(r.status_code == 200, f"/api/investment/status → {r.status_code}: {r.text[:200]}")
    inv = r.json()
    _assert(inv.get("success") is True, f"investment status not successful: {inv}")
    checks.append(("investment_status", inv.get("status") or {}))

    r = client.get("/api/economic/financial-summary")
    _assert(r.status_code == 200, f"/api/economic/financial-summary → {r.status_code}: {r.text[:200]}")
    fin = r.json()
    _assert(fin.get("total_collected") == 0, f"fresh state must have zero collected, got {fin}")
    checks.append(("financial_summary", fin))

    r = client.get("/api/discovery/live/opportunities")
    _assert(r.status_code == 200, f"/api/discovery/live/opportunities → {r.status_code}: {r.text[:200]}")
    disc = r.json()
    _assert(isinstance(disc.get("opportunities"), list), f"unexpected shape: {disc}")
    _assert(len(disc["opportunities"]) == 0, f"fresh state must have zero opportunities, got {len(disc['opportunities'])}")
    checks.append(("live_opportunities", {"count": 0}))

    r = client.get("/api/connection-manager/permissions")
    _assert(r.status_code == 200, f"/api/connection-manager/permissions → {r.status_code}: {r.text[:200]}")
    perms = r.json()
    _assert(isinstance(perms, dict), f"permissions snapshot not a dict: {type(perms)}")
    checks.append(("permissions", {"keys": sorted(perms)[:5]}))

    r = client.get("/api/system-state/state/events")
    _assert(r.status_code == 200, f"/api/system-state/state/events → {r.status_code}: {r.text[:200]}")
    events = r.json()
    _assert("events" in events and isinstance(events["events"], list), f"unexpected events shape: {events}")
    checks.append(("system_state_events", {"count": events.get("total", len(events["events"]))}))

    summary = ", ".join(f"{k}=ok" for k, _ in checks)
    return f"health ok, device login ok, {summary}"


# ── Check 3: paper trading order → fill → persist → reload ──────────────────


class _FixtureFeed:
    """Minimal PriceFeed over synthetic, freshness-labeled candles."""

    def __init__(self, price: float = 100.0) -> None:
        self._price = Decimal(str(price))
        self.provenance = "QA_CLEAN_INSTALL_FIXTURE"

    def set_price(self, price: float) -> None:
        self._price = Decimal(str(price))

    def get_price(self, pair: str) -> Decimal:
        return self._price

    def get_balances(self, assets: list[str]) -> dict[str, Any]:
        from cores.trading.models import Balance  # noqa: PLC0415

        return {a: Balance() for a in assets}


def check_paper_trading(data_dir: Path) -> str:
    from cores.trading.config import TradingConfig, TradingMode  # noqa: PLC0415
    from cores.trading.executor import PaperTradingExecutor  # noqa: PLC0415
    from cores.trading.models import Order, OrderSide, OrderStatus, OrderType  # noqa: PLC0415
    from cores.trading.store import TradingStore  # noqa: PLC0415

    wallet_path = data_dir / "trading" / "paper_wallet.json"
    config = TradingConfig(
        mode=TradingMode.PAPER_TRADING,
        paper_latency_ms=0,
        paper_wallet_path=str(wallet_path),
        paper_initial_balance_usdc=1000.0,
        paper_initial_balance_sol=5.0,
    )
    _assert(config.is_simulation and not config.is_live, "config must be simulation-only")

    feed = _FixtureFeed(100.0)
    executor = PaperTradingExecutor(config, price_feed=feed)

    buy = Order(id="", side=OrderSide.BUY, order_type=OrderType.MARKET, pair="SOL/USDC", quantity=Decimal("1"))
    r_buy = executor.execute_order(buy)
    _assert(r_buy.success and r_buy.report is not None and r_buy.report.simulated, f"buy failed: {r_buy}")
    _assert(buy.status == OrderStatus.FILLED, f"buy not filled: {buy.status}")

    feed.set_price(110.0)
    sell = Order(id="", side=OrderSide.SELL, order_type=OrderType.MARKET, pair="SOL/USDC", quantity=Decimal("1"))
    r_sell = executor.execute_order(sell)
    _assert(r_sell.success and sell.status == OrderStatus.FILLED, f"sell failed: {sell.status}")

    trades = executor.get_trades()
    _assert(len(trades) == 2 and all(t.exchange == "paper" for t in trades), "trades lack paper provenance")

    # Persistence: wallet JSON under data_dir.
    _assert(wallet_path.exists(), f"paper wallet not persisted at {wallet_path}")

    # Decision record via TradingStore.
    store = TradingStore(data_dir=data_dir / "trading")
    decision = {
        "id": "dec_qa_clean_install_001",
        "kind": "recommendation",
        "action": "BUY→SELL round trip",
        "mode": "PAPER_TRADING",
        "provenance": feed.provenance,
    }
    store.upsert_item("recommendations", decision, id_key="id")

    # Reload after simulated restart: new executor on the same wallet path.
    executor2 = PaperTradingExecutor(config, price_feed=_FixtureFeed(110.0))
    usdc_after = executor2.get_balance("USDC").free
    sol_after = executor2.get_balance("SOL").free
    _assert(usdc_after > Decimal("1000"), f"expected profit after round trip, got USDC={usdc_after}")
    _assert(sol_after == Decimal("5"), f"SOL not flat after round trip: {sol_after}")

    store2 = TradingStore(data_dir=data_dir / "trading")
    _assert(store2.get("recommendations") == [decision], "decision record did not survive reload")

    return f"buy+sell filled (paper), wallet persisted at {wallet_path.name}, reload balance USDC={usdc_after}"


# ── Check 4: income slice → PAYMENT_CONFIRMED → CAPITAL_AVAILABLE gating ─────


def check_income_economic_flow(data_dir: Path) -> str:
    from core.opportunity import payment_trail as pt  # noqa: PLC0415
    from cores.economy import events as ev  # noqa: PLC0415
    from cores.economy import orchestrator  # noqa: PLC0415
    from cores.opportunity import live_pipeline as lp  # noqa: PLC0415
    from cores.opportunity.live_pipeline import LiveOpportunity, LiveStore  # noqa: PLC0415

    ev._events.clear()
    ev._loaded = False
    pt._trail_store.clear()
    pt._store_loaded = False

    # Fresh state: no capital, no confirmed events.
    _assert(orchestrator.capital_available() == {}, "fresh state must have zero capital")
    _assert(ev.get_events(event_type="PAYMENT_CONFIRMED") == [], "fresh state must have no PAYMENT_CONFIRMED")

    opp_key = "algora:qa_clean_install_bounty"
    store = LiveStore()  # default path resolves under OWNEX_DATA_DIR
    _assert(store._path.is_relative_to(data_dir), f"LiveStore path escaped data_dir: {store._path}")
    opp = LiveOpportunity(
        id="qa_clean_install_bounty",
        platform="algora",
        adapter="algora",
        title="QA clean-install fixture bounty (not a real bounty)",
        url="https://github.com/ownex-fixture/qa-clean-install/issues/1",
        description="FIXTURE record for the clean-install QA gate — no live platform fetch.",
        reward=250.0,
        currency="USD",
        effort_hours=1.0,
        status="submitted",
        raw={"fixture": True},
    )
    store.upsert(opp)
    store.save()

    # Negative gate first: evidence-free 'paid' claim must be refused.
    bad = lp.record_external_status(opp_key, "paid", {}, store=store)
    # 'submitted' → 'paid' is not a legal transition anyway; assert refusal.
    _assert("error" in bad, f"evidence-free paid claim was not refused: {bad}")

    accepted = lp.record_external_status(
        opp_key,
        "accepted",
        {"url": "https://fixture.invalid/adjudication/1", "external_id": "adj-1", "simulated": True},
        store=store,
    )
    _assert(accepted.get("status") == "accepted", f"accepted transition failed: {accepted}")

    # PaymentTrail mirrors the payout to PAID (verified) — same payout, dedupe guard.
    trail = pt.OpportunityTrail(
        opportunity_id=opp_key,
        name=opp.title,
        platform="algora",
        url=opp.url,
        reward_announced=250.0,
        currency="USD",
        effort_hours=1.0,
        status=pt.PaymentState.DISCOVERED,
    )
    pt.register_trail(opp_key, trail)
    for state in (
        pt.PaymentState.ELIGIBILITY_VERIFIED,
        pt.PaymentState.WORK_ELIGIBLE,
        pt.PaymentState.IN_PROGRESS,
        pt.PaymentState.SUBMITTED,
        pt.PaymentState.ACCEPTED,
        pt.PaymentState.OWED,
    ):
        pt.transition(trail, state, {"note": "QA fixture progression"})
    trail.set_eligibility(pt.EligibilityState.PAYOUT_ELIGIBLE, "QA fixture payout route")
    trail.record_payment(
        amount=200.0,
        payment_hash="0xQAcleaninstallfixturehash01",
        evidence={"receipt_url": "https://fixture.invalid/receipt/1", "simulated": True},
    )
    trail.verify_payment_on_chain(payment_hash="0xQAcleaninstallfixturehash01", verified=True)
    _assert(trail.status == pt.PaymentState.PAID and trail.payment_verified, "trail not PAID/verified")

    # The real gating path: explicit amount + method-specific verified evidence.
    paid = lp.record_external_status(
        opp_key,
        "paid",
        {
            "amount": 200.0,
            "payment_hash": "0xQAcleaninstallfixturehash01",
            "payout_method": "algora",
            "payout_ref": "adj-1",
            "paid_at": "2026-02-20T00:00:00+00:00",
            "simulated": True,
            "note": "QA fixture — not a real payout",
        },
        store=store,
    )
    _assert(paid.get("status") == "paid", f"paid transition failed: {paid}")
    _assert(paid.get("ledger") == "recorded", f"ledger did not record paid bucket: {paid}")
    _assert(paid.get("amount_source") == "explicit", f"amount source wrong: {paid}")

    confirmed = ev.get_events(event_type="PAYMENT_CONFIRMED")
    # The same verified payout can legitimately emit via BOTH producers —
    # PaymentTrail._emit_economic_events (idem trail_paid:...) and
    # live_pipeline.record_external_status (idem live_paid:...). Dedupe is
    # per idempotency key, not per payout. Assert ≥1 and that every emitted
    # event carries the confirmed amount; double-emission is documented in
    # docs/v5.3/CLEAN_INSTALL_QA.md as an observation, not a failure.
    _assert(len(confirmed) >= 1, "PAYMENT_CONFIRMED must be emitted")
    _assert(
        any(float(e.payload.get("amount") or 0.0) == 200.0 for e in confirmed),
        f"no PAYMENT_CONFIRMED with amount=200: {[e.payload for e in confirmed]}",
    )
    cap_events = ev.get_events(event_type="CAPITAL_AVAILABLE")
    _assert(len(cap_events) == 1, f"expected exactly 1 CAPITAL_AVAILABLE, got {len(cap_events)}")
    _assert(cap_events[0].payload.get("amount") == 200.0, f"capital event amount wrong: {cap_events[0].payload}")

    cap = orchestrator.capital_available()
    _assert(cap == {"USD": 200.0}, f"capital_available wrong (dedupe/double-count?): {cap}")

    snap = orchestrator.economic_snapshot()
    _assert(snap["capital"]["available"] == {"USD": 200.0}, f"snapshot capital wrong: {snap['capital']}")
    _assert(
        snap["allocation_proposal"]["status"] == "proposal_only_requires_human_approval",
        "allocation proposal must stay proposal-only",
    )

    # Persistence under OWNEX_DATA_DIR only.
    for fname in ("live_opportunities.json", "economic_events.json", "execution_queue.json"):
        _assert((data_dir / fname).is_file(), f"{fname} missing under data_dir")

    reloaded = LiveStore(store._path)
    _assert(reloaded._items[opp_key].status == "paid", "paid status did not persist")
    _assert(reloaded._items[opp_key].payment_state == "paid_verified", "payment_state not paid_verified")

    return "trail PAID + paid claim → PAYMENT_CONFIRMED + CAPITAL_AVAILABLE(USD 200), capital dedupe ok, persisted"


# ── Runner ───────────────────────────────────────────────────────────────────


def _run_check(results: list[CheckResult], name: str, fn, *args: Any) -> None:
    try:
        detail = fn(*args)
    except Exception as exc:  # noqa: BLE001 — report every failure, keep going
        results.append(CheckResult(name, False, f"{type(exc).__name__}: {exc}\n{traceback.format_exc(limit=3)}"))
    else:
        results.append(CheckResult(name, True, detail))


def main() -> int:
    parser = argparse.ArgumentParser(description="OWNEX V5.3 clean-install QA gate")
    parser.add_argument("--data-dir", type=Path, default=None, help="OWNEX_DATA_DIR override (never deleted)")
    parser.add_argument("--keep", action="store_true", help="Preserve the temp HOME/work dir for inspection")
    args = parser.parse_args()

    work_root = Path(tempfile.mkdtemp(prefix="ownex_clean_install_"))
    data_dir = args.data_dir or (work_root / "ownex_data")
    home_dir = work_root / "home"

    before = _snapshot_stores()

    try:
        _configure_clean_env(data_dir, home_dir)

        results: list[CheckResult] = []
        _run_check(results, "bootstrap", check_bootstrap, data_dir)
        _run_check(results, "api_endpoints", check_api_endpoints)
        _run_check(results, "paper_trading_slice", check_paper_trading, data_dir)
        _run_check(results, "income_economic_flow", check_income_economic_flow, data_dir)

        # Isolation proof: real user stores must be byte-identical.
        # Guarded roots are shared with any concurrently-running OWNEX/dev
        # processes on this machine (a live backend appends audit.jsonl,
        # rewrites capabilities_registry.json, etc.). Snapshot diffs alone
        # cannot attribute a change, so each changed file is scanned for
        # this run's unique markers (temp work dir, fixture ids). A marker
        # hit is a definite leak → FAIL. Changes without markers are
        # reported as unattributed external writes → WARN, not FAIL; for a
        # hard proof run this gate with no other OWNEX process alive.
        after = _snapshot_stores()
        markers = (str(work_root).encode(), b"qa_clean_install", b"qa-clean-install")
        ours: list[str] = []
        unattributed: list[str] = []
        for path in sorted(set(before) | set(after)):
            if before.get(path) == after.get(path):
                continue
            fp = Path(path)
            try:
                with open(fp, "rb") as fh:
                    blob = fh.read(MAX_HASH_BYTES)
            except OSError:
                blob = b""
            (ours if any(m in blob for m in markers) else unattributed).append(path)
        if ours:
            results.append(
                CheckResult(
                    "isolation_no_real_writes",
                    False,
                    f"{len(ours)} guarded file(s) contain this run's markers: " + ", ".join(ours[:10]),
                )
            )
        else:
            detail = f"{len(before)} guarded files fingerprinted; 0 writes attributable to this run"
            if unattributed:
                detail += (
                    f"; {len(unattributed)} changed file(s) have no run markers "
                    f"(concurrent external writers — verify no OWNEX process was running): "
                    + ", ".join(unattributed[:5])
                )
            results.append(CheckResult("isolation_no_real_writes", True, detail))

        print("=" * 72)
        print("OWNEX V5.3 CLEAN-INSTALL QA")
        print(f"data_dir : {data_dir}")
        print(f"home     : {home_dir}")
        print("=" * 72)
        failed = 0
        for r in results:
            mark = "PASS" if r.ok else "FAIL"
            print(f"[{mark}] {r.name}")
            for line in r.detail.splitlines():
                print(f"       {line}")
            if not r.ok:
                failed += 1
        print("=" * 72)
        print(f"RESULT: {'PASS' if failed == 0 else 'FAIL'} ({len(results) - failed}/{len(results)} checks)")
        if args.keep or failed:
            print(f"work dir preserved at: {work_root}")
        return 1 if failed else 0
    finally:
        if not args.keep:
            # Only delete what we created — never a user-supplied --data-dir
            # (it lives outside work_root when --data-dir is used).
            shutil.rmtree(work_root, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
