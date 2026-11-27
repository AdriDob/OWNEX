"""Canonical data-dir resolution for the investment engine.

Convention (V4 §13): ``$OWNEX_DATA_DIR/<module>`` when the env var is
set; otherwise the legacy ``~/.orion/investment`` location so existing
state is never orphaned. First use under ``OWNEX_DATA_DIR`` performs a
one-shot copy of the legacy directory — no state is lost or deleted.
"""

from __future__ import annotations

import logging
import os
import shutil
from pathlib import Path

logger = logging.getLogger("orion.investment.paths")

TRADES_FILENAME = "trades.jsonl"
VERIFIED_TRADES_FILENAME = "trades_verified.jsonl"
VERIFIED_MANIFEST_FILENAME = "trades_verified.manifest.json"

DAILY_SNAPSHOTS_FILENAME = "daily_snapshots.jsonl"
VERIFIED_SNAPSHOTS_FILENAME = "daily_snapshots_verified.jsonl"
ALLOCATION_STATE_FILENAME = "allocation_state.json"
VERIFIED_ALLOCATION_FILENAME = "allocation_state.verified.json"
MANAGER_STATE_FILENAME = "manager_state.json"
VERIFIED_MANAGER_FILENAME = "manager_state.verified.json"
RESIDUAL_MANIFEST_FILENAME = "residual_verified.manifest.json"


def trades_path() -> Path:
    """Effective trade-history file for reads AND appends.

    Prefers the verified paper-only reconstruction written by
    ``scripts/rebuild_trades_verified.py`` (OWNEX V5.2). When it does not
    exist, falls back to the original ``trades.jsonl`` — which V5.1 forensics
    classified as untrusted (407 test records, 5 corrupt, 0 real). Callers
    must surface :func:`trades_data_trust` alongside any figure derived
    from this file; recovered paper data is never real performance.
    """
    verified = data_dir() / VERIFIED_TRADES_FILENAME
    if verified.exists():
        return verified
    return data_dir() / TRADES_FILENAME


def trades_data_trust() -> dict[str, str]:
    """Honest provenance label for anything derived from the trade history.

    ``PAPER_ONLY_RECOVERED`` means the figures come from the verified
    reconstruction that contains ONLY paper-confirmed records — simulated
    paper trading, not exchange-verified results. ``UNTRUSTED`` means the
    raw forensic-flagged file is being read.
    """
    if (data_dir() / VERIFIED_TRADES_FILENAME).exists():
        return {
            "data_trust": "PAPER_ONLY_RECOVERED",
            "data_provenance": "paper_only_recovered",
            "data_source": VERIFIED_TRADES_FILENAME,
        }
    return {
        "data_trust": "UNTRUSTED",
        "data_provenance": "untrusted_original",
        "data_source": TRADES_FILENAME,
    }


def daily_snapshots_path() -> Path:
    """Effective daily-snapshot file for reads AND appends.

    Prefers the verified reconstruction written by
    ``scripts/rebuild_residual_verified.py`` (OWNEX V5.3). Falls back to the
    original ``daily_snapshots.jsonl``, which V5.1 forensics showed contains
    test-burst rows; callers must surface
    :func:`daily_snapshots_data_trust` alongside any figure derived from it.
    """
    verified = data_dir() / VERIFIED_SNAPSHOTS_FILENAME
    if verified.exists():
        return verified
    return data_dir() / DAILY_SNAPSHOTS_FILENAME


def daily_snapshots_data_trust() -> dict[str, str]:
    """Provenance label for figures derived from the snapshot history."""
    if (data_dir() / VERIFIED_SNAPSHOTS_FILENAME).exists():
        return {
            "data_trust": "REBUILT_FILTERED",
            "data_provenance": "rebuilt_test_filtered",
            "data_source": VERIFIED_SNAPSHOTS_FILENAME,
        }
    if (data_dir() / DAILY_SNAPSHOTS_FILENAME).exists():
        return {
            "data_trust": "UNTRUSTED",
            "data_provenance": "untrusted_original",
            "data_source": DAILY_SNAPSHOTS_FILENAME,
        }
    return {
        "data_trust": "NO_STATE",
        "data_provenance": "no_state_file",
        "data_source": "",
    }


def allocation_state_path() -> Path:
    """Effective allocation-state file for reads AND writes.

    Prefers ``allocation_state.verified.json`` (clean baseline written by
    ``scripts/rebuild_residual_verified.py``) so the forensic-contaminated
    original stays untouched. Falls back to ``allocation_state.json``.
    """
    verified = data_dir() / VERIFIED_ALLOCATION_FILENAME
    if verified.exists():
        return verified
    return data_dir() / ALLOCATION_STATE_FILENAME


def allocation_state_data_trust() -> dict[str, str]:
    """Provenance label for allocation/ capital figures."""
    if (data_dir() / VERIFIED_ALLOCATION_FILENAME).exists():
        return {
            "data_trust": "REBUILT_BASELINE",
            "data_provenance": "rebuilt_baseline",
            "data_source": VERIFIED_ALLOCATION_FILENAME,
        }
    if (data_dir() / ALLOCATION_STATE_FILENAME).exists():
        return {
            "data_trust": "UNTRUSTED",
            "data_provenance": "untrusted_original",
            "data_source": ALLOCATION_STATE_FILENAME,
        }
    return {
        "data_trust": "NO_STATE",
        "data_provenance": "no_state_file",
        "data_source": "",
    }


def manager_state_path() -> Path:
    """Effective manager-state file for reads AND writes (same pattern as
    :func:`allocation_state_path`)."""
    verified = data_dir() / VERIFIED_MANAGER_FILENAME
    if verified.exists():
        return verified
    return data_dir() / MANAGER_STATE_FILENAME


def manager_state_data_trust() -> dict[str, str]:
    """Provenance label for pause/deploy gating state."""
    if (data_dir() / VERIFIED_MANAGER_FILENAME).exists():
        return {
            "data_trust": "REBUILT_BASELINE",
            "data_provenance": "rebuilt_baseline",
            "data_source": VERIFIED_MANAGER_FILENAME,
        }
    if (data_dir() / MANAGER_STATE_FILENAME).exists():
        return {
            "data_trust": "UNTRUSTED",
            "data_provenance": "untrusted_original",
            "data_source": MANAGER_STATE_FILENAME,
        }
    return {
        "data_trust": "NO_STATE",
        "data_provenance": "no_state_file",
        "data_source": "",
    }


def stores_provenance() -> dict[str, dict[str, str]]:
    """Trust label for EVERY store the investment metrics consume.

    UNTRUSTED/NO_STATE must never be presented as real performance; verified
    rebuilds carry their own honest labels (PAPER_ONLY_RECOVERED,
    REBUILT_FILTERED, REBUILT_BASELINE).
    """
    return {
        "trades": trades_data_trust(),
        "daily_snapshots": daily_snapshots_data_trust(),
        "allocation_state": allocation_state_data_trust(),
        "manager_state": manager_state_data_trust(),
    }


def _legacy_dir() -> Path:
    """Legacy location, resolved per call so HOME patching (tests) works."""
    return Path.home() / ".orion" / "investment"


def data_dir() -> Path:
    """Resolve the investment data directory, migrating legacy state once."""
    env = os.environ.get("OWNEX_DATA_DIR")
    if not env:
        return _legacy_dir()
    legacy = _legacy_dir()
    new_dir = Path(env) / "investment"
    if not new_dir.exists() and legacy.exists():
        try:
            shutil.copytree(legacy, new_dir)
            logger.info("Migrated investment state %s -> %s", legacy, new_dir)
        except Exception as exc:
            logger.warning("Investment state migration failed: %s", exc)
    return new_dir


def adapter_dir(name: str) -> Path:
    """Resolve ``<data_dir>/<name>`` for investment adapters (freqtrade,
    hummingbot, ...).

    Replaces the old CWD-relative defaults: state now lives under the
    canonical investment data dir. A legacy CWD-relative ``<name>``
    directory is copied once so existing config/state is not orphaned.
    """
    target = data_dir() / name
    legacy = Path(name)
    if not target.exists() and legacy.is_dir() and legacy.resolve() != target.resolve():
        try:
            shutil.copytree(legacy, target)
            logger.info("Migrated adapter state %s -> %s", legacy, target)
        except Exception as exc:
            logger.warning("Adapter state migration %s failed: %s", name, exc)
    return target
