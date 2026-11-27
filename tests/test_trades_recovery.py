"""Tests for OWNEX V5.2 trades recovery (scripts/rebuild_trades_verified.py).

Covers:
  - derived trades_verified.jsonl contains ONLY paper-confirmed records,
    each annotated with _recovery provenance
  - ambiguous records are excluded and listed in the manifest with reasons
  - idempotent re-runs (byte-identical output)
  - the original trades.jsonl is never modified (sha256 before/after)
  - InvestmentMetrics reads the verified file when present and labels
    outputs honestly (PAPER_ONLY_RECOVERED), UNTRUSTED otherwise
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
SCRIPT = REPO_ROOT / "scripts" / "rebuild_trades_verified.py"

PAPER_GOOD = 30
PAPER_CORRUPT = 5
TEST_RECORDS = 5


def _paper_record(i: int, corrupt: bool = False) -> dict:
    if corrupt:
        return {
            "strategy_id": "global_arbitrage",
            "symbol": "U/USD",
            "side": "arb",
            "entry_price": 0.000337,
            "exit_price": 0.99901,
            "quantity": 1483679.5,
            "pnl": 1481710.2,
            "pnl_pct": 296342.04,
            "fee": 0.5,
            "duration_hours": 0.1,
            "won": True,
            "timestamp": "2026-08-04T20:08:16+00:00",
            "metadata": {"type": "paper", "buy_on": "kraken", "sell_on": "binance"},
        }
    return {
        "strategy_id": "global_arbitrage",
        "symbol": "BTC/USDT",
        "side": "arb",
        "entry_price": 100.0 + i,
        "exit_price": 101.0 + i,
        "quantity": 1.0,
        "pnl": 1.8,
        "pnl_pct": 1.7,
        "fee": 0.1,
        "duration_hours": 0.1,
        "won": True,
        "timestamp": "2026-08-04T19:00:00+00:00",
        "metadata": {
            "type": "paper",
            "buy_on": ["kraken", "binance", "coinbase", "mexc"][i % 4],
            "sell_on": ["coinbase", "kraken", "binance", "mexc"][(i + 1) % 4],
        },
    }


def _test_record(i: int) -> dict:
    return {
        "strategy_id": "s1",
        "symbol": "BTC/USDT",
        "side": "buy",
        "entry_price": 100.0,
        "exit_price": 110.0,
        "quantity": 1.0,
        "pnl": 10.0,
        "pnl_pct": 10.0,
        "fee": 0.0,
        "duration_hours": 1.0,
        "won": True,
        "timestamp": "2026-11-24T03:20:00+00:00",
        "metadata": {},
    }


def _write_source(investment_dir: Path) -> Path:
    """Synthetic file mirroring the real forensic layout:

    lines 1-15 good paper, 16-20 corrupt paper (ambiguous), 21-35 good paper,
    36+ test records (TEST_CONFIRMED)."""
    investment_dir.mkdir(parents=True, exist_ok=True)
    lines = []
    for i in range(15):
        lines.append(_paper_record(i))
    for _ in range(PAPER_CORRUPT):
        lines.append(_paper_record(0, corrupt=True))
    for i in range(15, 30):
        lines.append(_paper_record(i))
    for i in range(TEST_RECORDS):
        lines.append(_test_record(i))
    source = investment_dir / "trades.jsonl"
    source.write_text("".join(json.dumps(r) + "\n" for r in lines))
    return source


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


class TestRebuildScript:
    def test_verified_contains_only_paper_confirmed(self, isolated_dir):
        _write_source(isolated_dir)
        result = _run_script(isolated_dir.parent)
        assert result.returncode == 0, result.stderr

        verified = isolated_dir / "trades_verified.jsonl"
        manifest = json.loads((isolated_dir / "trades_verified.manifest.json").read_text())

        records = [json.loads(line) for line in verified.read_text().splitlines() if line.strip()]
        assert len(records) == PAPER_GOOD
        assert manifest["verified_records"] == PAPER_GOOD
        assert manifest["counts"] == {
            "PAPER_CONFIRMED": PAPER_GOOD,
            "TEST_CONFIRMED": TEST_RECORDS,
            "AMBIGUOUS": PAPER_CORRUPT,
            "UNKNOWN": 0,
        }

        for record in records:
            assert record["strategy_id"] == "global_arbitrage"
            assert record["metadata"]["type"] == "paper"
            recovery = record["_recovery"]
            assert recovery["classification"] == "PAPER_CONFIRMED"
            assert recovery["original_file"] == "trades.jsonl"
            assert isinstance(recovery["source_line"], int)
            assert recovery["rebuilt_at"]

        # Source line numbers preserved: good paper at 1-15 and 21-35.
        source_lines = sorted(r["_recovery"]["source_line"] for r in records)
        assert source_lines == list(range(1, 16)) + list(range(21, 36))

    def test_ambiguous_excluded_and_listed(self, isolated_dir):
        _write_source(isolated_dir)
        _run_script(isolated_dir.parent)
        manifest = json.loads((isolated_dir / "trades_verified.manifest.json").read_text())

        ambiguous = manifest["ambiguous"]
        assert len(ambiguous) == PAPER_CORRUPT
        assert [a["line"] for a in ambiguous] == [16, 17, 18, 19, 20]
        for entry in ambiguous:
            assert entry["classification"] == "AMBIGUOUS"
            assert entry["reasons"]
            assert entry["symbol"] == "U/USD"

        verified_symbols = {
            json.loads(line)["symbol"]
            for line in (isolated_dir / "trades_verified.jsonl").read_text().splitlines()
        }
        assert "U/USD" not in verified_symbols

    def test_idempotent_byte_identical(self, isolated_dir):
        _write_source(isolated_dir)
        assert _run_script(isolated_dir.parent).returncode == 0
        first_verified = (isolated_dir / "trades_verified.jsonl").read_bytes()
        first_manifest = (isolated_dir / "trades_verified.manifest.json").read_bytes()

        assert _run_script(isolated_dir.parent).returncode == 0
        assert (isolated_dir / "trades_verified.jsonl").read_bytes() == first_verified
        assert (isolated_dir / "trades_verified.manifest.json").read_bytes() == first_manifest

    def test_original_untouched(self, isolated_dir):
        source = _write_source(isolated_dir)
        before = _sha256(source)
        _run_script(isolated_dir.parent)
        assert _sha256(source) == before
        manifest = json.loads((isolated_dir / "trades_verified.manifest.json").read_text())
        assert manifest["original_sha256"] == before

    def test_dry_run_writes_nothing(self, isolated_dir):
        _write_source(isolated_dir)
        result = _run_script(isolated_dir.parent, "--dry-run")
        assert result.returncode == 0
        assert not (isolated_dir / "trades_verified.jsonl").exists()
        assert "PAPER_CONFIRMED" in result.stdout


class TestMetricsIntegration:
    def test_untrusted_without_verified_file(self, isolated_dir, monkeypatch):
        _write_source(isolated_dir)
        monkeypatch.setenv("OWNEX_DATA_DIR", str(isolated_dir.parent))
        from core.investment.metrics import InvestmentMetrics

        metrics = InvestmentMetrics()
        consolidated = metrics.consolidated_metrics()
        assert consolidated["data_trust"] == "UNTRUSTED"
        assert consolidated["data_provenance"] == "untrusted_original"
        assert consolidated["data_source"] == "trades.jsonl"
        # Reads the raw file: test + ambiguous + paper all present.
        assert consolidated["total_trades"] == PAPER_GOOD + PAPER_CORRUPT + TEST_RECORDS

    def test_paper_only_recovered_with_verified_file(self, isolated_dir, monkeypatch):
        _write_source(isolated_dir)
        assert _run_script(isolated_dir.parent).returncode == 0
        monkeypatch.setenv("OWNEX_DATA_DIR", str(isolated_dir.parent))

        from core.investment.metrics import InvestmentMetrics, reset_investment_metrics

        reset_investment_metrics()
        metrics = InvestmentMetrics()
        consolidated = metrics.consolidated_metrics()

        assert consolidated["data_trust"] == "PAPER_ONLY_RECOVERED"
        assert consolidated["data_provenance"] == "paper_only_recovered"
        assert consolidated["data_source"] == "trades_verified.jsonl"
        assert consolidated["total_trades"] == PAPER_GOOD
        assert consolidated["total_pnl"] == pytest.approx(PAPER_GOOD * 1.8, abs=0.01)

    def test_appends_go_to_verified_file(self, isolated_dir, monkeypatch):
        _write_source(isolated_dir)
        assert _run_script(isolated_dir.parent).returncode == 0
        monkeypatch.setenv("OWNEX_DATA_DIR", str(isolated_dir.parent))

        from core.investment.metrics import InvestmentMetrics

        metrics = InvestmentMetrics()
        metrics.record_trade("live_strat", "BTC/USDT", "buy", 1, 2, 1, 5.0, 5.0)

        verified_lines = (isolated_dir / "trades_verified.jsonl").read_text().splitlines()
        assert len(verified_lines) == PAPER_GOOD + 1
        last = json.loads(verified_lines[-1])
        assert last["strategy_id"] == "live_strat"
        # The original file gained nothing.
        assert len((isolated_dir / "trades.jsonl").read_text().splitlines()) == (
            PAPER_GOOD + PAPER_CORRUPT + TEST_RECORDS
        )
