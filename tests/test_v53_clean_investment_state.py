"""OWNEX V5.3 — Clean-state validation of investment metrics/portfolio/allocation.

Goal: prove the investment engine reports HONEST provenance on a clean data
dir after the V5.2 trades recovery, and that contaminated residual stores
(``trades.jsonl``, ``daily_snapshots.jsonl``, ``manager_state.json``,
``allocation_state.json``) never leak as trusted/real figures.

Isolation: every test runs with ``OWNEX_DATA_DIR`` AND ``HOME`` pointed at
``tmp_path`` BEFORE any investment object is constructed, so
``core.investment._paths.data_dir()`` can never migrate a legacy
``~/.orion/investment`` directory into the fixture.

Label semantics asserted (current honest labels — if Agent A's data-layer
work lands mid-flight and renames them, adapt to the merged semantics):

- ``trades_verified.jsonl`` present  → ``data_trust == "PAPER_ONLY_RECOVERED"``
  (paper-confirmed reconstruction; NEVER real/exchange performance).
- only ``trades.jsonl`` present       → ``data_trust == "UNTRUSTED"``.
- per-record ``metadata.provenance_level`` → weakest-link
  ``data_provenance()["level"]`` (EXCHANGE > API > IMPORTED > MANUAL >
  DERIVED > UNKNOWN); paper fixtures declare DERIVED.
- ``cores.economy.orchestrator.propose_allocation`` →
  ``status == "proposal_only_requires_human_approval"`` — allocation output
  is a proposal, never real capital movement.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from core.investment import _paths
from core.investment.allocation import (
    AllocationConfig,
    RevenueAllocationController,
    reset_allocation_controller,
)
from core.investment.manager import (
    get_investment_manager,
    reset_investment_manager,
)
from core.investment.metrics import (
    InvestmentMetrics,
    get_investment_metrics,
    reset_investment_metrics,
)
from core.investment.risk_guardian import RiskGuardian
from cores.economy import orchestrator as economic_orchestrator

STRATEGY_ID = "global_arbitrage"  # MODERATE risk — deployable without API keys
PAIR = "SOL/USDC"
FIXTURE_SOURCE = "test_fixture_v53_clean_state"

TRUST_PAPER = "PAPER_ONLY_RECOVERED"
TRUST_UNTRUSTED = "UNTRUSTED"
PROV_PAPER = "paper_only_recovered"
PROV_UNTRUSTED = "untrusted_original"
SRC_VERIFIED = "trades_verified.jsonl"
SRC_RAW = "trades.jsonl"


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------


def reset_all() -> None:
    reset_investment_metrics()
    reset_allocation_controller()
    reset_investment_manager()


@pytest.fixture
def ownex_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Isolated OWNEX_DATA_DIR + HOME (blocks legacy ~/.orion migration)."""
    d = tmp_path / "ownex_data"
    monkeypatch.setenv("OWNEX_DATA_DIR", str(d))
    monkeypatch.setenv("HOME", str(tmp_path / "fake_home"))
    (tmp_path / "fake_home").mkdir(exist_ok=True)
    return d


def investment_dir(ownex_dir: Path) -> Path:
    return ownex_dir / "investment"


def _ts(hours_ago: float = 0.0) -> str:
    return (datetime.now(UTC) - timedelta(hours=hours_ago)).isoformat()


def make_trade_record(
    *,
    pnl: float,
    pnl_pct: float,
    strategy_id: str = STRATEGY_ID,
    provenance_level: str = "DERIVED",
    capital_class: str = "PAPER",
    completeness: str = "COMPLETE",
    hours_ago: float = 0.0,
    extra_metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Hand-written record in the exact ``InvestmentMetrics.record_trade``
    schema, plus the ``_recovery`` block the V5.2 rebuild script annotates."""
    metadata: dict[str, Any] = {
        "provenance_level": provenance_level,
        "capital_class": capital_class,
        "mode": "SIMULATED",
        "data_source": FIXTURE_SOURCE,
        "type": "paper",
    }
    if extra_metadata:
        metadata.update(extra_metadata)
    return {
        "strategy_id": strategy_id,
        "symbol": PAIR,
        "side": "round_trip",
        "entry_price": 100.0,
        "exit_price": 100.0 + pnl,
        "quantity": 1.0,
        "pnl": pnl,
        "pnl_pct": pnl_pct,
        "fee": 0.5,
        "duration_hours": 1.0,
        "won": pnl > 0,
        "timestamp": _ts(hours_ago),
        "metadata": metadata,
        "currency": "USDC",
        "net_pnl_completeness": completeness,
        "_recovery": {
            "source_line": 1,
            "classification": "PAPER_CONFIRMED",
            "original_file": SRC_RAW,
            "rebuilt_at": _ts(24.0),
        },
    }


def write_jsonl(path: Path, records: list[Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as f:
        for rec in records:
            f.write(rec if isinstance(rec, str) else json.dumps(rec, default=str))
            f.write("\n")


def seed_verified(inv_dir: Path, records: list[dict[str, Any]]) -> Path:
    """Write trades_verified.jsonl + a minimal honest manifest."""
    verified = inv_dir / SRC_VERIFIED
    write_jsonl(verified, records)
    (inv_dir / "trades_verified.manifest.json").write_text(
        json.dumps(
            {
                "generated_by": "scripts/rebuild_trades_verified.py",
                "original_file": SRC_RAW,
                "counts": {"PAPER_CONFIRMED": len(records)},
                "note": "test fixture manifest",
            },
            indent=2,
        )
    )
    return verified


def seed_contaminated_trades(inv_dir: Path, records: list[Any]) -> Path:
    """Write a raw trades.jsonl in the forensic UNTRUSTED shape: valid JSONL
    records (some claiming EXCHANGE provenance) plus a corrupt line."""
    raw = inv_dir / SRC_RAW
    write_jsonl(raw, records + ["{corrupt line not json"])
    return raw


def contaminated_records(n: int = 4, *, provenance: str = "EXCHANGE") -> list[dict[str, Any]]:
    """Records that CLAIM strong provenance — the exact leak V5.3 guards."""
    return [
        make_trade_record(
            pnl=1_000_000.0 + i,
            pnl_pct=50.0,
            provenance_level=provenance,
            capital_class="REAL",
            extra_metadata={"exchange": "binance", "account_id": "real-acct"},
            hours_ago=float(i + 1),
        )
        for i in range(n)
    ]


# ---------------------------------------------------------------------------
# 1. CLEAN state: verified paper history → honest PAPER_ONLY labels
# ---------------------------------------------------------------------------


class TestCleanVerifiedState:
    def test_trust_labels_and_verified_file_preferred(self, ownex_dir: Path) -> None:
        reset_all()
        inv_dir = investment_dir(ownex_dir)
        records = [
            make_trade_record(pnl=8.32, pnl_pct=8.9, hours_ago=3.0),
            make_trade_record(pnl=-3.00, pnl_pct=-2.7, hours_ago=2.0),
            make_trade_record(pnl=5.10, pnl_pct=4.8, hours_ago=1.0),
        ]
        seed_verified(inv_dir, records)
        # Contaminated residual ALSO present — must be ignored, never trusted.
        seed_contaminated_trades(inv_dir, contaminated_records(4))

        trust = _paths.trades_data_trust()
        assert trust == {
            "data_trust": TRUST_PAPER,
            "data_provenance": PROV_PAPER,
            "data_source": SRC_VERIFIED,
        }
        assert _paths.trades_path() == inv_dir / SRC_VERIFIED
        assert _paths.trades_path() != inv_dir / SRC_RAW

    def test_metrics_only_count_verified_records_with_paper_labels(self, ownex_dir: Path) -> None:
        reset_all()
        inv_dir = investment_dir(ownex_dir)
        records = [
            make_trade_record(pnl=8.32, pnl_pct=8.9, hours_ago=3.0),
            make_trade_record(pnl=-3.00, pnl_pct=-2.7, hours_ago=2.0),
            make_trade_record(pnl=5.10, pnl_pct=4.8, hours_ago=1.0),
        ]
        seed_verified(inv_dir, records)
        seed_contaminated_trades(inv_dir, contaminated_records(4))

        metrics = get_investment_metrics()
        rm = metrics.get_strategy_metrics(STRATEGY_ID)
        # Exactly the 3 verified paper records — the 4 EXCHANGE-claiming
        # contaminated rows in trades.jsonl are NOT read at all.
        assert rm.total_trades == 3
        assert rm.winning_trades == 2
        assert rm.losing_trades == 1
        assert rm.win_rate == pytest.approx(2 / 3, abs=1e-4)

        # Every in-memory record is paper-labeled; nothing claims REAL capital.
        for t in metrics._trade_history:  # noqa: SLF001
            assert t["metadata"]["capital_class"] == "PAPER"
            assert t["metadata"]["mode"] == "SIMULATED"
            assert "_recovery" in t

        # Per-record provenance: weakest declared level is DERIVED — paper
        # figures are never presented as exchange-verified.
        prov = metrics.data_provenance()
        assert prov == {"level": "DERIVED", "trades": 3}
        evidence = metrics.trade_evidence()
        assert len(evidence) == 3
        assert all(e.provenance_level.value == "DERIVED" for e in evidence)

        consolidated = metrics.consolidated_metrics()
        assert consolidated["total_trades"] == 3
        assert consolidated["data_trust"] == TRUST_PAPER
        assert consolidated["data_provenance"] == PROV_PAPER
        assert consolidated["data_source"] == SRC_VERIFIED
        # The fake +4M pnl from contaminated rows must not appear anywhere.
        assert consolidated["total_pnl"] == pytest.approx(8.32 - 3.00 + 5.10, abs=1e-6)

    def test_verified_state_survives_reload(self, ownex_dir: Path) -> None:
        reset_all()
        inv_dir = investment_dir(ownex_dir)
        seed_verified(
            inv_dir,
            [
                make_trade_record(pnl=8.32, pnl_pct=8.9, hours_ago=2.0),
                make_trade_record(pnl=-3.00, pnl_pct=-2.7, hours_ago=1.0),
            ],
        )
        first = InvestmentMetrics()
        assert first.get_strategy_metrics(STRATEGY_ID).total_trades == 2

        # Fresh instance re-reads files from disk — same honest labels.
        second = InvestmentMetrics()
        rm = second.get_strategy_metrics(STRATEGY_ID)
        assert rm.total_trades == 2
        assert rm.winning_trades == 1
        consolidated = second.consolidated_metrics()
        assert consolidated["data_trust"] == TRUST_PAPER
        assert consolidated["data_source"] == SRC_VERIFIED

    def test_residual_snapshots_and_manager_state_do_not_upgrade_trust(self, ownex_dir: Path) -> None:
        """daily_snapshots.jsonl / manager_state.json may still be
        contaminated residuals (Agent A audits them in parallel). Whatever
        they contain, trust labels must stay PAPER_ONLY — counts are
        reported, provenance is not inferred from them."""
        reset_all()
        inv_dir = investment_dir(ownex_dir)
        seed_verified(inv_dir, [make_trade_record(pnl=4.0, pnl_pct=4.0)])

        # Contaminated residuals: absurd snapshot PnL + forced global pause.
        write_jsonl(
            inv_dir / "daily_snapshots.jsonl",
            [
                {
                    "date": "2020-01-01",
                    "total_capital": 9_999_999.0,
                    "deployed": 9_999_999.0,
                    "available": 0.0,
                    "total_pnl": 9_999_999.0,
                    "total_pnl_pct": 99999.0,
                    "timestamp": _ts(100.0),
                }
            ],
        )
        (inv_dir / "manager_state.json").write_text(
            json.dumps({"global_paused": True, "paused_strategies": [], "active_strategies": {}})
        )

        metrics = get_investment_metrics()
        consolidated = metrics.consolidated_metrics()
        # Snapshot residual is counted (honest count) but does NOT change
        # the trust label — it is still PAPER_ONLY_RECOVERED.
        assert consolidated["snapshots_count"] == 1
        assert consolidated["data_trust"] == TRUST_PAPER
        assert consolidated["total_pnl"] == pytest.approx(4.0)

        manager = get_investment_manager()
        # Residual manager state DID load (global pause honored) — state
        # files are functional state, not performance claims.
        assert manager.is_paused is True
        status = manager.get_status()
        # …and the status surface still carries the honest trust label via
        # consolidated metrics.
        assert status["summary"]["data_trust"] == TRUST_PAPER


# ---------------------------------------------------------------------------
# 2. CONTAMINATED fallback: only trades.jsonl → UNTRUSTED everywhere
# ---------------------------------------------------------------------------


class TestContaminatedFallback:
    def test_raw_trades_jsonl_is_labeled_untrusted(self, ownex_dir: Path) -> None:
        reset_all()
        inv_dir = investment_dir(ownex_dir)
        # Forensic-shaped contamination: EXCHANGE-claiming records, a
        # MANUAL record, an undeclared-provenance record, plus a corrupt line.
        records = contaminated_records(3, provenance="EXCHANGE") + [
            make_trade_record(pnl=500.0, pnl_pct=10.0, provenance_level="MANUAL", hours_ago=0.5),
            {
                "strategy_id": STRATEGY_ID,
                "symbol": PAIR,
                "side": "buy",
                "entry_price": 1.0,
                "exit_price": 2.0,
                "quantity": 1.0,
                "pnl": 12345.67,
                "pnl_pct": 999.0,
                "fee": 0.0,
                "duration_hours": 0.0,
                "won": True,
                "timestamp": _ts(0.1),
                "metadata": {},  # no provenance_level declared → UNKNOWN
                "currency": "",
                "net_pnl_completeness": "COMPLETE",
            },
        ]
        seed_contaminated_trades(inv_dir, records)

        trust = _paths.trades_data_trust()
        assert trust == {
            "data_trust": TRUST_UNTRUSTED,
            "data_provenance": PROV_UNTRUSTED,
            "data_source": SRC_RAW,
        }
        assert _paths.trades_path() == inv_dir / SRC_RAW

        metrics = get_investment_metrics()
        consolidated = metrics.consolidated_metrics()
        assert consolidated["data_trust"] == TRUST_UNTRUSTED
        assert consolidated["data_provenance"] == PROV_UNTRUSTED
        assert consolidated["data_source"] == SRC_RAW

        # Figures are still computed (count is honest) but provenance is the
        # weakest declared link — UNKNOWN, never inflated to EXCHANGE even
        # though 3 records CLAIMED it.
        prov = metrics.data_provenance()
        assert prov["level"] == "UNKNOWN"
        assert prov["trades"] == 5  # corrupt line skipped, 5 parsed
        rm = metrics.get_strategy_metrics(STRATEGY_ID)
        assert rm.total_trades == 5

    def test_risk_guardian_acts_on_untrusted_data_without_upgrading_it(self, ownex_dir: Path) -> None:
        """5 consecutive losses in the contaminated file → guardian pauses
        the strategy, yet every surface still says UNTRUSTED."""
        reset_all()
        inv_dir = investment_dir(ownex_dir)
        losses = [
            make_trade_record(
                pnl=-10.0 - i,
                pnl_pct=-5.0,
                provenance_level="EXCHANGE",  # claims real — must not matter
                capital_class="REAL",
                hours_ago=float(6 - i),
            )
            for i in range(5)
        ]
        seed_contaminated_trades(inv_dir, losses)
        # Pre-activate the strategy via manager_state so pause_strategy is
        # not a no-op (it only pauses strategies in _active_strategies).
        (inv_dir / "manager_state.json").write_text(
            json.dumps(
                {
                    "active_strategies": {
                        STRATEGY_ID: {
                            "strategy_id": STRATEGY_ID,
                            "deployed_at": _ts(10.0),
                            "total_deployed": 100.0,
                            "total_withdrawn": 0.0,
                        }
                    },
                    "paused_strategies": [],
                    "global_paused": False,
                }
            )
        )

        guardian = RiskGuardian()
        check = guardian.check_all_strategies()
        paused_ids = {p["strategy_id"] for p in check["paused"]}
        assert STRATEGY_ID in paused_ids

        # The decision was driven by data the system itself labels UNTRUSTED.
        metrics = get_investment_metrics()
        assert metrics.consolidated_metrics()["data_trust"] == TRUST_UNTRUSTED
        report = guardian.get_risk_report()
        ours = next(s for s in report["strategies"] if s["id"] == STRATEGY_ID)
        assert ours["status"] == "paused"
        assert ours["total_trades"] == 5
        # No field in the risk report may claim verified/real provenance.
        blob = json.dumps(report).lower()
        assert "exchange_verified" not in blob
        assert "verified" not in blob or "untrusted" in blob

    def test_empty_state_is_honestly_untrusted_not_verified(self, ownex_dir: Path) -> None:
        """No trade files at all → UNTRUSTED label, zero trades, UNKNOWN
        provenance. Absence of data is never presented as verified."""
        reset_all()
        inv_dir = investment_dir(ownex_dir)
        inv_dir.mkdir(parents=True, exist_ok=True)

        trust = _paths.trades_data_trust()
        assert trust["data_trust"] == TRUST_UNTRUSTED
        assert trust["data_source"] == SRC_RAW

        metrics = get_investment_metrics()
        consolidated = metrics.consolidated_metrics()
        assert consolidated["total_trades"] == 0
        assert consolidated["data_trust"] == TRUST_UNTRUSTED
        assert metrics.data_provenance() == {"level": "UNKNOWN", "trades": 0}


# ---------------------------------------------------------------------------
# 3. Allocation: proposals are proposal_only, never real capital
# ---------------------------------------------------------------------------


class TestAllocationHonesty:
    def test_controller_allocation_is_bounded_and_source_labeled(self, ownex_dir: Path) -> None:
        reset_all()
        controller = RevenueAllocationController(AllocationConfig(total_capital_usd=1000.0))

        result = controller.allocate_payout(1000.0, source="TEST_PAPER_PAYOUT")
        assert result["total"] == pytest.approx(1000.0)
        assert result["reserve"] > 0  # emergency reserve carved out first
        # 25% high-risk cap enforced by construction.
        exposure = controller.get_high_risk_exposure()
        assert exposure["within_limit"] is True
        assert exposure["high_risk_deployed"] <= exposure["max_allowed_amount"] + 1e-6

        # Allocation events carry the caller-declared source — provenance
        # is never inferred or upgraded to "verified".
        events = controller.get_event_history()
        assert events and events[0]["type"] == "payout_allocated"
        assert events[0]["source"] == "TEST_PAPER_PAYOUT"

        # Persisted state contains allocation bookkeeping only — no field
        # claims exchange-verified or real-capital status.
        state = json.loads((investment_dir(ownex_dir) / "allocation_state.json").read_text())
        blob = json.dumps(state).lower()
        assert "exchange_verified" not in blob
        assert '"real_capital": true' not in blob
        assert '"verified": true' not in blob

        # Deploy is bounded by available allocation; unknown strategy denied.
        snap = controller.snapshot()
        assert snap.total_capital == pytest.approx(1000.0)
        assert snap.deployed == 0.0
        assert snap.available > 0
        assert controller.deploy_capital("nonexistent", 1.0) is False

    def test_economic_orchestrator_proposal_is_proposal_only(self, ownex_dir: Path) -> None:
        reset_all()
        # Deterministic income input: $1000 verified-paid USD.
        income = {
            "financial": {"verified_income": {"USD": 1000.0}, "paid_refs": []},
            "paid_trails": [],
            "withdrawn_confirmed_usd": 0.0,
        }
        proposal = economic_orchestrator.propose_allocation(income=income)
        assert proposal["status"] == "proposal_only_requires_human_approval"
        # Only evidence-backed paid income is deployable; reserve carved out.
        assert proposal["capital_available"] == {"USD": 1000.0}
        assert proposal["investable"]["USD"] == pytest.approx(800.0)
        assert proposal["allocation"]["USD"]["hold_cash"] == pytest.approx(800.0)

        # With zero verified income the proposal is empty — pending or
        # advertised rewards can never become deployable capital.
        empty = economic_orchestrator.propose_allocation(
            income={"financial": {"verified_income": {}, "paid_refs": []}, "paid_trails": []}
        )
        assert empty["status"] == "proposal_only_requires_human_approval"
        assert empty["capital_available"] == {}
        assert empty["allocation"] == {}

    def test_manager_surface_carries_trust_label_end_to_end(self, ownex_dir: Path) -> None:
        """manager.get_status()/risk_report() embed consolidated metrics —
        the trust label must propagate to every consumer surface."""
        reset_all()
        inv_dir = investment_dir(ownex_dir)
        seed_verified(inv_dir, [make_trade_record(pnl=4.0, pnl_pct=4.0)])

        manager = get_investment_manager()
        manager.update_total_capital(500.0)
        alloc = manager.allocate_payout(500.0, source="TEST_PAPER_PAYOUT")
        assert alloc["allocated"] == pytest.approx(500.0)

        status = manager.get_status()
        assert status["summary"]["data_trust"] == TRUST_PAPER
        risk = manager.risk_report()
        assert risk["consolidated_metrics"]["data_trust"] == TRUST_PAPER
        assert risk["consolidated_metrics"]["data_source"] == SRC_VERIFIED

        guardian = RiskGuardian()
        report = guardian.get_risk_report()
        assert report["summary"]["total"] > 0
        # Clean paper state → nothing paused, nothing in drawdown.
        assert report["summary"]["paused"] == 0


# ---------------------------------------------------------------------------
# 4. Paper executor → verified file round trip (executor-produced records)
# ---------------------------------------------------------------------------


class TestPaperExecutorFeedsVerifiedStore:
    def test_record_trade_result_writes_to_verified_file_when_present(self, ownex_dir: Path) -> None:
        """When trades_verified.jsonl exists it is the append target too —
        new paper results land in the trusted file, not the raw one."""
        reset_all()
        inv_dir = investment_dir(ownex_dir)
        seed_verified(inv_dir, [make_trade_record(pnl=1.0, pnl_pct=1.0)])
        seed_contaminated_trades(inv_dir, contaminated_records(2))

        manager = get_investment_manager()
        result = manager.record_trade_result(
            strategy_id=STRATEGY_ID,
            symbol=PAIR,
            side="round_trip",
            entry_price=100.0,
            exit_price=101.0,
            quantity=1.0,
            pnl=0.5,
            pnl_pct=0.5,
            fee=0.1,
            currency="USDC",
            net_pnl_completeness="COMPLETE",
            metadata={
                "provenance_level": "DERIVED",
                "capital_class": "PAPER",
                "mode": "SIMULATED",
                "data_source": FIXTURE_SOURCE,
            },
        )
        assert result["paused"] is False

        verified_lines = (inv_dir / SRC_VERIFIED).read_text().strip().splitlines()
        raw_lines = [line for line in (inv_dir / SRC_RAW).read_text().strip().splitlines() if line.strip()]
        # Verified file grew by exactly one record; raw file untouched
        # (2 contaminated records + 1 corrupt line, all pre-seeded).
        assert len(verified_lines) == 2
        assert len(raw_lines) == 3
        last = json.loads(verified_lines[-1])
        assert last["metadata"]["capital_class"] == "PAPER"
        assert last["pnl"] == pytest.approx(0.5)

        metrics = get_investment_metrics()
        # Singleton was created before the append? record_trade appends to
        # _trade_history in-memory too — count includes the new trade.
        assert metrics.get_strategy_metrics(STRATEGY_ID).total_trades == 2
        assert metrics.consolidated_metrics()["data_trust"] == TRUST_PAPER
