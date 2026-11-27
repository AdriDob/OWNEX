"""Tests for OWNEX V5.3 residual-store reconciliation.

Covers ``scripts/rebuild_residual_verified.py`` and the verified-store
pattern extended to ``daily_snapshots.jsonl``, ``allocation_state.json``
and ``manager_state.json``:

  - contaminated residual stores never leak into metrics/allocation/manager
    outputs as trusted (UNTRUSTED fallback, honest labels)
  - derived verified files carry provenance and are preferred by consumers
  - rebuild is idempotent and post-rebuild appends are preserved
  - originals are never modified (sha256 before/after)
  - everything resolves under OWNEX_DATA_DIR (tmp isolation)
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "scripts" / "rebuild_residual_verified.py"

APP_TS = "2026-10-20T21:00:00+00:00"
TEST_TS = "2026-11-24T04:17:35+00:00"


def _snapshot(ts: str, **overrides) -> dict:
    record = {
        "date": ts[:10],
        "total_capital": 10000.0,
        "deployed": 500.0,
        "available": 9500.0,
        "total_pnl": 3.0,
        "total_pnl_pct": 0.03,
        "timestamp": ts,
    }
    record.update(overrides)
    return record


def _write_snapshots(investment_dir: Path, rows: list[dict | str]) -> Path:
    investment_dir.mkdir(parents=True, exist_ok=True)
    path = investment_dir / "daily_snapshots.jsonl"
    lines = [r if isinstance(r, str) else json.dumps(r) for r in rows]
    path.write_text("".join(f"{line}\n" for line in lines))
    return path


def _write_allocation(investment_dir: Path) -> Path:
    path = investment_dir / "allocation_state.json"
    path.write_text(
        json.dumps(
            {
                "total_capital_usd": 10000.0,
                "strategies": {
                    "global_arbitrage": {
                        "strategy_id": "global_arbitrage",
                        "allocated_usd": 600.0,
                        "deployed_usd": 500.0,
                        "available_usd": 100.0,
                        "pnl_usd": 3.0,
                        "pnl_pct": 0.5,
                        "roi_pct": 0.5,
                        "last_rebalanced": TEST_TS,
                    }
                },
                "events": [
                    {
                        "type": "payout_allocated",
                        "amount": 1000.0,
                        "source": "test",
                        "timestamp": TEST_TS,
                    }
                ],
                "updated_at": TEST_TS,
            },
            indent=2,
        )
    )
    return path


def _write_manager(investment_dir: Path) -> Path:
    path = investment_dir / "manager_state.json"
    path.write_text(
        json.dumps(
            {
                "active_strategies": {
                    "global_arbitrage": {
                        "strategy_id": "global_arbitrage",
                        "deployed_at": APP_TS,
                        "total_deployed": 29678.94,
                        "total_withdrawn": 0.0,
                    }
                },
                "paused_strategies": [],
                "global_paused": True,
                "drawdown_protection": False,
                "max_consecutive_losses": 10,
                "pause_on_drawdown_pct": 15.0,
                "updated_at": TEST_TS,
            },
            indent=2,
        )
    )
    return path


def _write_all_sources(investment_dir: Path) -> dict[str, Path]:
    return {
        "snapshots": _write_snapshots(
            investment_dir,
            [
                _snapshot(APP_TS),
                _snapshot(TEST_TS),  # test burst -> excluded
                _snapshot("2026-11-24T04:28:25+00:00"),  # test burst -> excluded
                _snapshot("2026-09-18T02:00:00+00:00"),
                "{not json",  # corrupt line last: metrics aborts the load on it
            ],
        ),
        "allocation": _write_allocation(investment_dir),
        "manager": _write_manager(investment_dir),
    }


def _run_script(data_dir: Path, *extra: str) -> subprocess.CompletedProcess:
    import os

    env = os.environ.copy()
    env["OWNEX_DATA_DIR"] = str(data_dir)
    return subprocess.run(
        [sys.executable, str(SCRIPT), *extra],
        env=env,
        capture_output=True,
        text=True,
        cwd=str(REPO_ROOT),
    )


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def isolated_dir(tmp_path, monkeypatch):
    """OWNEX_DATA_DIR -> tmp_path/ownex; returns the investment dir."""
    data_dir = tmp_path / "ownex"
    monkeypatch.setenv("OWNEX_DATA_DIR", str(data_dir))
    return data_dir / "investment"


class TestRebuildResidual:
    def test_snapshots_verified_excludes_test_window(self, isolated_dir):
        sources = _write_all_sources(isolated_dir)
        result = _run_script(isolated_dir.parent)
        assert result.returncode == 0, result.stderr

        verified = isolated_dir / "daily_snapshots_verified.jsonl"
        manifest = json.loads((isolated_dir / "residual_verified.manifest.json").read_text())

        records = [json.loads(line) for line in verified.read_text().splitlines() if line.strip()]
        # 2 APP_OBSERVED kept (APP_TS + 2026-09-18), 2 TEST_CONFIRMED + 1 corrupt excluded.
        assert len(records) == 2
        assert manifest["stores"]["daily_snapshots"]["counts"] == {
            "TEST_CONFIRMED": 2,
            "APP_OBSERVED": 2,
            "AMBIGUOUS": 1,
        }
        ambiguous = manifest["stores"]["daily_snapshots"]["ambiguous"]
        assert len(ambiguous) == 1 and "unparseable" in ambiguous[0]["reasons"][0]

        for record in records:
            recovery = record["_recovery"]
            assert recovery["classification"] == "APP_OBSERVED"
            assert recovery["original_file"] == "daily_snapshots.jsonl"
            assert isinstance(recovery["source_line"], int)
        timestamps = {r["timestamp"] for r in records}
        assert TEST_TS not in timestamps
        assert sources["snapshots"].exists()

    def test_state_baselines_written_once_and_kept(self, isolated_dir):
        _write_all_sources(isolated_dir)
        assert _run_script(isolated_dir.parent).returncode == 0

        alloc = json.loads((isolated_dir / "allocation_state.verified.json").read_text())
        assert alloc["total_capital_usd"] == 0.0
        assert alloc["strategies"] == {}
        assert alloc["events"] == []
        assert alloc["provenance"]["classification"] == "REBUILT_BASELINE"

        mgr = json.loads((isolated_dir / "manager_state.verified.json").read_text())
        assert mgr["global_paused"] is False
        assert mgr["drawdown_protection"] is True
        assert mgr["max_consecutive_losses"] == 5
        assert mgr["active_strategies"] == {}

        # Second run: verified files are kept, never clobbered.
        alloc_bytes = (isolated_dir / "allocation_state.verified.json").read_bytes()
        mgr_bytes = (isolated_dir / "manager_state.verified.json").read_bytes()
        result = _run_script(isolated_dir.parent)
        assert result.returncode == 0
        manifest = json.loads((isolated_dir / "residual_verified.manifest.json").read_text())
        assert manifest["stores"]["allocation_state"]["status"] == "verified_exists_kept"
        assert manifest["stores"]["manager_state"]["status"] == "verified_exists_kept"
        # Forensic summary still reports the contaminated original.
        assert manifest["stores"]["allocation_state"]["forensic"]["events_test_confirmed"] == 1
        assert (isolated_dir / "allocation_state.verified.json").read_bytes() == alloc_bytes
        assert (isolated_dir / "manager_state.verified.json").read_bytes() == mgr_bytes

    def test_idempotent_byte_identical(self, isolated_dir):
        _write_all_sources(isolated_dir)
        assert _run_script(isolated_dir.parent).returncode == 0
        # The derived DATA files must be byte-identical across re-runs. The
        # manifest intentionally differs: it records per-run status
        # (rebuilt_baseline -> verified_exists_kept) and is a report, not data.
        outputs = {
            name: (isolated_dir / name).read_bytes()
            for name in (
                "daily_snapshots_verified.jsonl",
                "allocation_state.verified.json",
                "manager_state.verified.json",
            )
        }
        first_manifest = json.loads((isolated_dir / "residual_verified.manifest.json").read_text())
        assert _run_script(isolated_dir.parent).returncode == 0
        for name, content in outputs.items():
            assert (isolated_dir / name).read_bytes() == content, name
        second_manifest = json.loads((isolated_dir / "residual_verified.manifest.json").read_text())
        # Snapshots report counts; state files report forensic summaries.
        assert first_manifest["stores"]["daily_snapshots"]["counts"] == second_manifest["stores"]["daily_snapshots"][
            "counts"
        ]
        for label in ("allocation_state", "manager_state"):
            assert first_manifest["stores"][label]["forensic"] == second_manifest["stores"][label]["forensic"]

    def test_originals_untouched(self, isolated_dir):
        sources = _write_all_sources(isolated_dir)
        before = {k: _sha256(p) for k, p in sources.items()}
        assert _run_script(isolated_dir.parent).returncode == 0
        for k, p in sources.items():
            assert _sha256(p) == before[k], k
        manifest = json.loads((isolated_dir / "residual_verified.manifest.json").read_text())
        assert manifest["stores"]["daily_snapshots"]["original_sha256"] == before["snapshots"]

    def test_preserves_post_rebuild_appends(self, isolated_dir):
        _write_all_sources(isolated_dir)
        assert _run_script(isolated_dir.parent).returncode == 0

        verified = isolated_dir / "daily_snapshots_verified.jsonl"
        appended = json.dumps(_snapshot("2026-11-24T06:00:00+00:00", total_pnl=42.0))
        with verified.open("a") as f:
            f.write(appended + "\n")

        assert _run_script(isolated_dir.parent).returncode == 0
        records = [json.loads(line) for line in verified.read_text().splitlines() if line.strip()]
        assert any(r.get("total_pnl") == 42.0 and "_recovery" not in r for r in records)
        # Still exactly the 2 rebuilt + 1 appended rows.
        assert len(records) == 3

    def test_dry_run_writes_nothing(self, isolated_dir):
        _write_all_sources(isolated_dir)
        result = _run_script(isolated_dir.parent, "--dry-run")
        assert result.returncode == 0
        assert "TEST_CONFIRMED" in result.stdout
        assert not (isolated_dir / "daily_snapshots_verified.jsonl").exists()
        assert not (isolated_dir / "residual_verified.manifest.json").exists()


class TestTrustLabels:
    def test_untrusted_fallback_without_verified(self, isolated_dir):
        _write_all_sources(isolated_dir)
        from core.investment import _paths

        for fn in (
            _paths.trades_data_trust,
            _paths.daily_snapshots_data_trust,
            _paths.allocation_state_data_trust,
            _paths.manager_state_data_trust,
        ):
            label = fn()
            assert label["data_trust"] == "UNTRUSTED", label
            assert label["data_provenance"] == "untrusted_original"

        provenance = _paths.stores_provenance()
        assert set(provenance) == {"trades", "daily_snapshots", "allocation_state", "manager_state"}

    def test_no_state_label_when_files_absent(self, isolated_dir):
        isolated_dir.mkdir(parents=True, exist_ok=True)
        from core.investment import _paths

        assert _paths.daily_snapshots_data_trust()["data_trust"] == "NO_STATE"
        assert _paths.allocation_state_data_trust()["data_trust"] == "NO_STATE"
        assert _paths.manager_state_data_trust()["data_trust"] == "NO_STATE"

    def test_verified_labels_after_rebuild(self, isolated_dir):
        _write_all_sources(isolated_dir)
        assert _run_script(isolated_dir.parent).returncode == 0
        from core.investment import _paths

        assert _paths.daily_snapshots_data_trust()["data_trust"] == "REBUILT_FILTERED"
        assert _paths.daily_snapshots_data_trust()["data_source"] == "daily_snapshots_verified.jsonl"
        assert _paths.allocation_state_data_trust()["data_trust"] == "REBUILT_BASELINE"
        assert _paths.manager_state_data_trust()["data_trust"] == "REBUILT_BASELINE"
        # trades has no verified file here -> still honestly UNTRUSTED.
        assert _paths.trades_data_trust()["data_trust"] == "UNTRUSTED"


class TestConsumerIntegration:
    def test_metrics_untrusted_reads_contaminated_snapshots(self, isolated_dir):
        _write_all_sources(isolated_dir)
        from core.investment.metrics import InvestmentMetrics

        metrics = InvestmentMetrics()
        consolidated = metrics.consolidated_metrics()
        stores = consolidated["stores_provenance"]
        assert stores["daily_snapshots"]["data_trust"] == "UNTRUSTED"
        assert stores["allocation_state"]["data_trust"] == "UNTRUSTED"
        assert stores["manager_state"]["data_trust"] == "UNTRUSTED"
        # 4 parseable rows incl. the test-window ones leak in unfiltered.
        assert consolidated["snapshots_count"] == 4

    def test_metrics_verified_excludes_test_rows(self, isolated_dir):
        _write_all_sources(isolated_dir)
        assert _run_script(isolated_dir.parent).returncode == 0
        from core.investment.metrics import InvestmentMetrics

        metrics = InvestmentMetrics()
        consolidated = metrics.consolidated_metrics()
        stores = consolidated["stores_provenance"]
        assert stores["daily_snapshots"]["data_trust"] == "REBUILT_FILTERED"
        assert stores["daily_snapshots"]["data_source"] == "daily_snapshots_verified.jsonl"
        assert consolidated["snapshots_count"] == 2

        # New snapshots append to the verified file, never the original.
        from core.investment.models import InvestmentSnapshot

        metrics.record_daily_snapshot(
            InvestmentSnapshot(total_capital=1.0, deployed=0.0, available=1.0, timestamp="2026-11-24T07:00:00+00:00")
        )
        original_lines = (isolated_dir / "daily_snapshots.jsonl").read_text().splitlines()
        verified_lines = (isolated_dir / "daily_snapshots_verified.jsonl").read_text().splitlines()
        assert len(original_lines) == 5  # unchanged
        assert len(verified_lines) == 3  # 2 rebuilt + 1 appended
        last = json.loads(verified_lines[-1])
        assert "_recovery" not in last

    def test_allocation_controller_uses_verified_baseline(self, isolated_dir):
        _write_all_sources(isolated_dir)
        # Before rebuild: contaminated original is read AND labeled UNTRUSTED.
        from core.investment.allocation import RevenueAllocationController

        dirty = RevenueAllocationController()
        assert dirty._strategies["global_arbitrage"].deployed_usd == 500.0

        assert _run_script(isolated_dir.parent).returncode == 0
        clean = RevenueAllocationController()
        assert clean._strategies == {}
        assert clean.config.total_capital_usd == 0.0

        # Writes go to the verified file; the original sha stays fixed.
        original_sha = _sha256(isolated_dir / "allocation_state.json")
        clean.update_capital(2500.0)
        assert _sha256(isolated_dir / "allocation_state.json") == original_sha
        verified = json.loads((isolated_dir / "allocation_state.verified.json").read_text())
        assert verified["total_capital_usd"] == 2500.0

    def test_manager_uses_verified_baseline_and_labels_status(self, isolated_dir):
        _write_all_sources(isolated_dir)
        assert _run_script(isolated_dir.parent).returncode == 0
        from core.investment.manager import InvestmentManager

        manager = InvestmentManager()
        # Contaminated flags (global_paused, drawdown_protection=false,
        # deployed=29678.94) are gone — clean baseline restored.
        assert manager.is_paused is False
        assert manager.drawdown_protection is True
        assert manager._active_strategies == {}

        status = manager.get_status()
        stores = status["stores_provenance"]
        assert stores["manager_state"]["data_trust"] == "REBUILT_BASELINE"
        assert stores["allocation_state"]["data_trust"] == "REBUILT_BASELINE"
        assert stores["daily_snapshots"]["data_trust"] == "REBUILT_FILTERED"
        # summary (consolidated_metrics) carries the same labels.
        assert status["summary"]["stores_provenance"] == stores
