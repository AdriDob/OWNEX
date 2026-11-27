#!/usr/bin/env python3
"""rebuild_residual_verified.py — OWNEX V5.3 residual-store reconciliation.

V5.1 forensics (``docs/v5.1/DATA_FORENSICS.md``) proved the pytest bursts of
2026-11-23/24 contaminated every file under ``<data_dir>/investment/``. V5.2
rebuilt ``trades_verified.jsonl``; this script does the same for the three
residual stores that still feed metrics/allocation/risk decisions:

- ``daily_snapshots.jsonl`` → ``daily_snapshots_verified.jsonl``
  Test-burst rows (timestamps inside the forensic pytest window) are
  excluded; every kept row is annotated with ``_recovery`` provenance.
  Rows appended to the verified file AFTER a previous rebuild (real app
  writes, which never carry ``_recovery``) are preserved verbatim, so
  re-running never loses post-rebuild state.

- ``allocation_state.json`` → ``allocation_state.verified.json``
  The original mixes test-written ``payout_allocated`` events
  (``source == "test"``) with fixture capital/deployed figures and has NO
  production writer that could vouch for any of it. The verified file is a
  clean baseline (empty strategies/events, default config); the operator
  re-enters real capital via ``update_total_capital``. Once the verified
  file exists the controller reads AND writes it, so the original stays
  frozen. Re-running is a no-op while the verified file exists (delete it
  to re-baseline — that is the documented rollback).

- ``manager_state.json`` → ``manager_state.verified.json``
  Same rationale: ``total_deployed: 29678.94``, ``drawdown_protection:
  false`` and ``max_consecutive_losses: 10`` are test mutations. Verified
  file restores the code defaults.

A ``residual_verified.manifest.json`` is written with per-store source
sha256, classification counts and notes. Sources are opened READ-ONLY and
never modified. ``rebuilt_at`` is pinned to the newest source mtime so
identical input produces byte-identical output.

Data-dir resolution follows ``core.investment._paths.data_dir()``:
``$OWNEX_DATA_DIR/investment`` when set, else legacy ``~/.orion/investment``.
The live app pins ``OWNEX_DATA_DIR=~/.ownex`` — run with
``OWNEX_DATA_DIR=$HOME/.ownex`` to reconcile production state.

Usage:
    OWNEX_DATA_DIR=$HOME/.ownex python scripts/rebuild_residual_verified.py
    python scripts/rebuild_residual_verified.py --dry-run
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.investment._paths import (  # noqa: E402
    ALLOCATION_STATE_FILENAME,
    DAILY_SNAPSHOTS_FILENAME,
    MANAGER_STATE_FILENAME,
    RESIDUAL_MANIFEST_FILENAME,
    VERIFIED_ALLOCATION_FILENAME,
    VERIFIED_MANAGER_FILENAME,
    VERIFIED_SNAPSHOTS_FILENAME,
    data_dir,
)

# Forensic pytest window from docs/v5.1/DATA_FORENSICS.md §2 (clusters B+C:
# integrity runs from 2026-11-23 21:27 through the last pytest burst at
# 2026-11-24 04:28 UTC). Snapshot rows timestamped inside it are test writes.
TEST_WINDOW_START = "2026-11-23T21:00:00+00:00"
TEST_WINDOW_END = "2026-11-24T05:00:00+00:00"

CLASS_TEST = "TEST_CONFIRMED"
CLASS_APP = "APP_OBSERVED"
CLASS_AMBIGUOUS = "AMBIGUOUS"


def _in_test_window(timestamp: str) -> bool:
    """Lexicographic ISO-8601 comparison; all store timestamps are UTC."""
    return TEST_WINDOW_START <= timestamp < TEST_WINDOW_END


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _atomic_write(path: Path, content: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(content)
    os.replace(tmp, path)


def _iso_mtime(path: Path) -> str:
    return datetime.fromtimestamp(path.stat().st_mtime, UTC).isoformat()


def _classify_allocation_state(data: dict) -> dict:
    """Forensic counts for the manifest; the verified file is a baseline."""
    events = data.get("events") or []
    test_events = 0
    for event in events:
        ts = str(event.get("timestamp") or "")
        if event.get("source") == "test" or _in_test_window(ts):
            test_events += 1
    strategies = data.get("strategies") or {}
    nonzero = {
        sid: {
            "deployed_usd": s.get("deployed_usd"),
            "pnl_usd": s.get("pnl_usd"),
        }
        for sid, s in strategies.items()
        if isinstance(s, dict) and (s.get("deployed_usd") or s.get("pnl_usd"))
    }
    return {
        "events_total": len(events),
        "events_test_confirmed": test_events,
        "strategies_with_positions": nonzero,
        "total_capital_usd": data.get("total_capital_usd"),
    }


def _baseline_allocation(rebuilt_at: str) -> dict:
    return {
        "total_capital_usd": 0.0,
        "strategies": {},
        "events": [],
        "provenance": {
            "rebuilt_by": "scripts/rebuild_residual_verified.py",
            "classification": "REBUILT_BASELINE",
            "note": (
                "Clean baseline: the forensic original contained only "
                "test-written events and fixture positions (no production "
                "writer exists). Re-enter real capital via "
                "update_total_capital. Rollback: delete this file."
            ),
        },
        "updated_at": rebuilt_at,
    }


def _baseline_manager(rebuilt_at: str) -> dict:
    return {
        "active_strategies": {},
        "paused_strategies": [],
        "global_paused": False,
        "drawdown_protection": True,
        "max_consecutive_losses": 5,
        "pause_on_drawdown_pct": 15.0,
        "provenance": {
            "rebuilt_by": "scripts/rebuild_residual_verified.py",
            "classification": "REBUILT_BASELINE",
            "note": (
                "Clean baseline: the forensic original carried test-mutated "
                "flags (drawdown_protection=false, deployed=29678.94). "
                "Rollback: delete this file."
            ),
        },
        "updated_at": rebuilt_at,
    }


def rebuild(investment_dir: Path) -> dict:
    """Rebuild the verified residual stores under ``investment_dir``.

    Returns the manifest dict. All sources are opened read-only.
    """
    manifest: dict = {
        "generated_by": "scripts/rebuild_residual_verified.py",
        "stores": {},
        "rebuilt_at": "",
    }
    newest_mtime = 0.0

    def _note_mtime(path: Path) -> None:
        nonlocal newest_mtime
        newest_mtime = max(newest_mtime, path.stat().st_mtime)

    # ── 1. daily_snapshots.jsonl → daily_snapshots_verified.jsonl ──
    snap_source = investment_dir / DAILY_SNAPSHOTS_FILENAME
    snap_verified = investment_dir / VERIFIED_SNAPSHOTS_FILENAME
    if snap_source.exists():
        _note_mtime(snap_source)
        raw = snap_source.read_bytes()
        source_sha = _sha256(snap_source)
        counts = {CLASS_TEST: 0, CLASS_APP: 0, CLASS_AMBIGUOUS: 0}
        ambiguous: list[dict] = []
        verified_lines: list[str] = []

        # Preserve rows appended to a previous verified file by the live app
        # (they carry no _recovery block); regenerated rows replace the rest.
        preserved: list[str] = []
        if snap_verified.exists():
            for line in snap_verified.read_text().splitlines():
                if not line.strip():
                    continue
                try:
                    prev = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(prev, dict) and "_recovery" not in prev:
                    preserved.append(line)

        rebuilt_at = _iso_mtime(snap_source)
        for line_no, raw_line in enumerate(raw.decode("utf-8").splitlines(), start=1):
            if not raw_line.strip():
                continue
            try:
                record = json.loads(raw_line)
            except json.JSONDecodeError as exc:
                record = None
                parse_error = str(exc)
            else:
                parse_error = ""

            if not isinstance(record, dict):
                counts[CLASS_AMBIGUOUS] += 1
                ambiguous.append(
                    {"line": line_no, "classification": CLASS_AMBIGUOUS, "reasons": [f"unparseable_json: {parse_error}"]}
                )
                continue

            timestamp = str(record.get("timestamp") or "")
            if _in_test_window(timestamp):
                counts[CLASS_TEST] += 1
                continue
            if not timestamp:
                counts[CLASS_AMBIGUOUS] += 1
                ambiguous.append(
                    {"line": line_no, "classification": CLASS_AMBIGUOUS, "reasons": ["missing_timestamp"], "timestamp": timestamp}
                )
                continue

            counts[CLASS_APP] += 1
            annotated = dict(record)
            annotated["_recovery"] = {
                "source_line": line_no,
                "classification": CLASS_APP,
                "original_file": DAILY_SNAPSHOTS_FILENAME,
                "rebuilt_at": rebuilt_at,
            }
            verified_lines.append(json.dumps(annotated, default=str))

        verified_lines.extend(preserved)
        _atomic_write(snap_verified, "".join(f"{line}\n" for line in verified_lines))
        manifest["stores"]["daily_snapshots"] = {
            "original_file": DAILY_SNAPSHOTS_FILENAME,
            "original_sha256": source_sha,
            "verified_file": VERIFIED_SNAPSHOTS_FILENAME,
            "counts": counts,
            "ambiguous": ambiguous,
            "preserved_app_appends": len(preserved),
            "note": (
                "APP_OBSERVED rows derive from the same contaminated "
                "allocation state — observational only, never performance."
            ),
        }

    # ── 2./3. JSON state files → clean baselines ──
    for source_name, verified_name, baseline_fn, label in (
        (ALLOCATION_STATE_FILENAME, VERIFIED_ALLOCATION_FILENAME, _baseline_allocation, "allocation_state"),
        (MANAGER_STATE_FILENAME, VERIFIED_MANAGER_FILENAME, _baseline_manager, "manager_state"),
    ):
        source = investment_dir / source_name
        verified = investment_dir / verified_name
        if not source.exists():
            manifest["stores"][label] = {"status": "source_missing", "original_file": source_name}
            continue
        _note_mtime(source)
        raw_text = source.read_text()
        source_sha = _sha256(source)
        try:
            data = json.loads(raw_text)
        except json.JSONDecodeError:
            data = {}
        forensic = (
            _classify_allocation_state(data) if label == "allocation_state" else {"raw_keys": sorted(data) if isinstance(data, dict) else []}
        )
        if verified.exists():
            # Already baselined (and possibly holding live post-rebuild
            # state): never clobber it. Delete the verified file to re-baseline.
            manifest["stores"][label] = {
                "status": "verified_exists_kept",
                "original_file": source_name,
                "original_sha256": source_sha,
                "verified_file": verified_name,
                "forensic": forensic,
            }
            continue
        rebuilt_at = _iso_mtime(source)
        _atomic_write(verified, json.dumps(baseline_fn(rebuilt_at), indent=2, default=str) + "\n")
        manifest["stores"][label] = {
            "status": "rebuilt_baseline",
            "original_file": source_name,
            "original_sha256": source_sha,
            "verified_file": verified_name,
            "forensic": forensic,
            "note": "Verified file is a clean baseline; original left untouched (read-only).",
        }

    manifest["rebuilt_at"] = (
        datetime.fromtimestamp(newest_mtime, UTC).isoformat() if newest_mtime else datetime.now(UTC).isoformat()
    )
    manifest["note"] = (
        "Derived verified stores for OWNEX V5.3 residual reconciliation. "
        "Rollback: delete the verified files listed under stores.*.verified_file "
        "and this manifest; consumers then fall back to the originals."
    )
    _atomic_write(investment_dir / RESIDUAL_MANIFEST_FILENAME, json.dumps(manifest, indent=2, default=str) + "\n")
    return manifest


def _dry_run(investment_dir: Path) -> int:
    snap_source = investment_dir / DAILY_SNAPSHOTS_FILENAME
    counts = {CLASS_TEST: 0, CLASS_APP: 0, CLASS_AMBIGUOUS: 0}
    if snap_source.exists():
        for raw_line in snap_source.read_text().splitlines():
            if not raw_line.strip():
                continue
            try:
                record = json.loads(raw_line)
            except json.JSONDecodeError:
                counts[CLASS_AMBIGUOUS] += 1
                continue
            if not isinstance(record, dict):
                counts[CLASS_AMBIGUOUS] += 1
                continue
            ts = str(record.get("timestamp") or "")
            if _in_test_window(ts):
                counts[CLASS_TEST] += 1
            elif not ts:
                counts[CLASS_AMBIGUOUS] += 1
            else:
                counts[CLASS_APP] += 1
    print(json.dumps({"source": str(snap_source), "daily_snapshots_counts": counts}, indent=2))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="classify and print counts without writing any file")
    args = parser.parse_args()

    investment_dir = data_dir()
    if args.dry_run:
        return _dry_run(investment_dir)

    if not investment_dir.exists():
        print(f"error: investment dir not found: {investment_dir}", file=sys.stderr)
        return 1

    manifest = rebuild(investment_dir)
    for label, store in manifest["stores"].items():
        print(f"{label}: {store.get('status', 'rebuilt')} -> {store.get('verified_file', '-')}")
    print(f"manifest: {investment_dir / RESIDUAL_MANIFEST_FILENAME}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
