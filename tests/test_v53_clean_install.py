"""OWNEX V5.3 — clean-install QA gate (subprocess wrapper).

Runs ``scripts/qa_clean_install.py`` in a subprocess so its HOME /
OWNEX_DATA_DIR / ORION_* env redirects cannot leak into the pytest
process. The script builds a fresh temp HOME + data dir, boots
``api.main`` in-process, exercises health/read endpoints via TestClient,
runs the paper-trading and income/economic E2E slices, and fingerprints
~/.ownex / ~/.orion / ~/.local/share/OWNEX before+after.

NOTE: the script takes ~30-60s (api.main import is heavy). It is the
daily-use alpha gate — run it before tagging a build.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "scripts" / "qa_clean_install.py"


def _run(*extra: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *extra],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=560,
    )


def test_clean_install_gate_passes() -> None:
    proc = _run()
    assert proc.returncode == 0, f"clean-install QA failed:\n{proc.stdout}\n{proc.stderr}"
    assert "RESULT: PASS" in proc.stdout
    for check in (
        "bootstrap",
        "api_endpoints",
        "paper_trading_slice",
        "income_economic_flow",
        "isolation_no_real_writes",
    ):
        assert f"[PASS] {check}" in proc.stdout


def test_clean_install_keep_preserves_data_dir(tmp_path: Path) -> None:
    data_dir = tmp_path / "ownex_data"
    proc = _run("--data-dir", str(data_dir), "--keep")
    assert proc.returncode == 0, f"clean-install QA failed:\n{proc.stdout}\n{proc.stderr}"
    # --keep + --data-dir: the user-supplied dir must survive (never deleted).
    assert (data_dir / "database" / "cateye.db").is_file()
    assert (data_dir / "live_opportunities.json").is_file()
