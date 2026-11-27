#!/usr/bin/env python3
"""rebuild_trades_verified.py — OWNEX V5.2 verified trade-history rebuild.

Reads ``<data_dir>/investment/trades.jsonl`` READ-ONLY and writes a derived,
reversible reconstruction ``trades_verified.jsonl`` containing ONLY the
records the V5.1 forensics (``docs/v5.1/DATA_FORENSICS.md``) classified as
paper-confirmed, each annotated with ``_recovery`` provenance metadata.
A ``trades_verified.manifest.json`` is written alongside with per-class
counts, the ambiguous records (with reasons) and the sha256 of the source.

The source file is NEVER modified. Re-running is idempotent: output is a
deterministic function of the source bytes (``rebuilt_at`` is pinned to the
source file mtime, not wall-clock).

Classification (mirrors DATA_FORENSICS.md §8):

- ``PAPER_CONFIRMED`` — ``strategy_id == "global_arbitrage"`` with
  ``metadata.type == "paper"`` and ``buy_on``/``sell_on`` exchange legs, and
  economically sane payload (positive prices/quantity, |pnl| <= 100k).
  These are the 30 simulated paper trades written by ``scripts/paper_trade.py``.
- ``AMBIGUOUS`` — paper-shaped but corrupt (the 5 ``U/USD`` rows with
  pnl ≈ +1.48M each), paper metadata missing legs, unparseable lines, or
  non-paper records inside the forensic paper cluster (lines 1–35).
- ``TEST_CONFIRMED`` — non-paper records inside the forensic test cluster
  (lines 36–442) whose strategy_id is one observed in the forensic table.
- ``UNKNOWN`` — anything appended after the forensic snapshot (line > 442):
  cannot be vouched for, excluded from the verified file and reported.

Data-dir resolution follows ``core.investment._paths.data_dir()``:
``$OWNEX_DATA_DIR/investment`` when set, else the legacy
``~/.orion/investment``. The live app pins ``OWNEX_DATA_DIR=~/.ownex`` via
``api/main.py``, so run with ``OWNEX_DATA_DIR=$HOME/.ownex`` to rebuild the
production history.

Usage:
    OWNEX_DATA_DIR=$HOME/.ownex python scripts/rebuild_trades_verified.py
    python scripts/rebuild_trades_verified.py --dry-run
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
    TRADES_FILENAME,
    VERIFIED_MANIFEST_FILENAME,
    VERIFIED_TRADES_FILENAME,
    data_dir,
)

# Forensic snapshot bounds from docs/v5.1/DATA_FORENSICS.md (442 lines).
FORENSIC_LAST_LINE = 442
PAPER_CLUSTER_LAST_LINE = 35
TEST_CLUSTER_FIRST_LINE = 36

# strategy_ids observed in the forensic test clusters (§3). Non-paper records
# outside this set can never be TEST_CONFIRMED.
TEST_ONLY_STRATEGY_IDS = frozenset(
    {
        "s1",
        "ccxt_spot",
        "strategy_a",
        "strategy_b",
        "strategy_c",
        "strategy_d",
        "healthy",
        "s2",
        "polymarket",
        "global_arbitrage",
    }
)

# Corrupt paper rows reached pnl ≈ +1.48M; real paper trades are orders of
# magnitude smaller. Anything beyond this is treated as a parsing bug.
MAX_PLAUSIBLE_ABS_PNL = 100_000.0

CLASS_PAPER = "PAPER_CONFIRMED"
CLASS_TEST = "TEST_CONFIRMED"
CLASS_AMBIGUOUS = "AMBIGUOUS"
CLASS_UNKNOWN = "UNKNOWN"


def _is_paper_shaped(record: dict) -> bool:
    metadata = record.get("metadata") or {}
    return (
        record.get("strategy_id") == "global_arbitrage"
        and metadata.get("type") == "paper"
    )


def _paper_corruption_reasons(record: dict) -> list[str]:
    """Reasons a paper-shaped record cannot be trusted, empty if sane."""
    reasons: list[str] = []
    metadata = record.get("metadata") or {}
    if not metadata.get("buy_on") or not metadata.get("sell_on"):
        reasons.append("paper_missing_exchange_legs")
    for field in ("entry_price", "exit_price", "quantity"):
        value = record.get(field)
        if not isinstance(value, (int, float)) or value <= 0:
            reasons.append(f"nonpositive_{field}")
    pnl = record.get("pnl")
    if isinstance(pnl, (int, float)) and abs(pnl) > MAX_PLAUSIBLE_ABS_PNL:
        reasons.append("implausible_pnl_magnitude")
    pnl_pct = record.get("pnl_pct")
    if isinstance(pnl_pct, (int, float)) and abs(pnl_pct) > MAX_PLAUSIBLE_ABS_PNL:
        reasons.append("implausible_pnl_pct_magnitude")
    return reasons


def classify_record(record: dict, line_no: int) -> tuple[str, list[str]]:
    """Classify one parsed record. Returns (class, reasons)."""
    if _is_paper_shaped(record):
        reasons = _paper_corruption_reasons(record)
        if reasons:
            return CLASS_AMBIGUOUS, reasons
        return CLASS_PAPER, []
    if PAPER_CLUSTER_LAST_LINE < line_no <= FORENSIC_LAST_LINE:
        if record.get("strategy_id") in TEST_ONLY_STRATEGY_IDS:
            return CLASS_TEST, ["forensic_test_cluster_payload"]
        return CLASS_UNKNOWN, ["non_paper_unknown_strategy_in_test_cluster"]
    if line_no <= PAPER_CLUSTER_LAST_LINE:
        return CLASS_AMBIGUOUS, ["non_paper_record_in_paper_cluster"]
    return CLASS_UNKNOWN, ["appended_after_forensic_snapshot"]


def _atomic_write(path: Path, content: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(content)
    os.replace(tmp, path)


def rebuild(investment_dir: Path) -> dict:
    """Rebuild trades_verified.jsonl + manifest under ``investment_dir``.

    Returns the manifest dict. The source trades.jsonl is opened read-only.
    """
    source = investment_dir / TRADES_FILENAME
    verified_path = investment_dir / VERIFIED_TRADES_FILENAME
    manifest_path = investment_dir / VERIFIED_MANIFEST_FILENAME

    raw = source.read_bytes()
    source_sha256 = hashlib.sha256(raw).hexdigest()
    # Deterministic "rebuilt_at": pinned to source mtime so identical input
    # produces byte-identical output (idempotent re-runs).
    rebuilt_at = datetime.fromtimestamp(source.stat().st_mtime, UTC).isoformat()

    counts = {CLASS_PAPER: 0, CLASS_TEST: 0, CLASS_AMBIGUOUS: 0, CLASS_UNKNOWN: 0}
    ambiguous: list[dict] = []
    verified_lines: list[str] = []
    total = 0

    for line_no, raw_line in enumerate(raw.decode("utf-8").splitlines(), start=1):
        if not raw_line.strip():
            continue
        total += 1
        try:
            record = json.loads(raw_line)
        except json.JSONDecodeError as exc:
            record = None
            parse_error = str(exc)
        else:
            parse_error = ""

        if record is None or not isinstance(record, dict):
            counts[CLASS_AMBIGUOUS] += 1
            ambiguous.append(
                {
                    "line": line_no,
                    "classification": CLASS_AMBIGUOUS,
                    "reasons": [f"unparseable_json: {parse_error}"],
                    "strategy_id": "",
                    "symbol": "",
                    "pnl": None,
                }
            )
            continue

        classification, reasons = classify_record(record, line_no)
        counts[classification] += 1

        if classification == CLASS_PAPER:
            annotated = dict(record)
            annotated["_recovery"] = {
                "source_line": line_no,
                "classification": CLASS_PAPER,
                "original_file": TRADES_FILENAME,
                "rebuilt_at": rebuilt_at,
            }
            verified_lines.append(json.dumps(annotated, default=str))
        elif classification == CLASS_AMBIGUOUS:
            ambiguous.append(
                {
                    "line": line_no,
                    "classification": CLASS_AMBIGUOUS,
                    "reasons": reasons,
                    "strategy_id": record.get("strategy_id") or "",
                    "symbol": record.get("symbol") or "",
                    "pnl": record.get("pnl"),
                }
            )
        # TEST_CONFIRMED / UNKNOWN: counted in the manifest, never copied.

    verified_content = "".join(f"{line}\n" for line in verified_lines)
    _atomic_write(verified_path, verified_content)

    manifest = {
        "generated_by": "scripts/rebuild_trades_verified.py",
        "original_file": TRADES_FILENAME,
        "original_sha256": source_sha256,
        "original_records": total,
        "counts": counts,
        "ambiguous": ambiguous,
        "verified_file": VERIFIED_TRADES_FILENAME,
        "verified_records": counts[CLASS_PAPER],
        "note": (
            "Derived paper-only reconstruction. These are SIMULATED paper "
            "trades (scripts/paper_trade.py), NOT exchange-verified results. "
            "Rollback: delete trades_verified.jsonl and this manifest."
        ),
        "rebuilt_at": rebuilt_at,
    }
    _atomic_write(manifest_path, json.dumps(manifest, indent=2, default=str) + "\n")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="classify and print counts without writing any file",
    )
    args = parser.parse_args()

    investment_dir = data_dir()
    source = investment_dir / TRADES_FILENAME
    if not source.exists():
        print(f"error: source not found: {source}", file=sys.stderr)
        return 1

    if args.dry_run:
        # Reuse rebuild() logic in-memory by classifying directly.
        raw = source.read_bytes()
        counts = {CLASS_PAPER: 0, CLASS_TEST: 0, CLASS_AMBIGUOUS: 0, CLASS_UNKNOWN: 0}
        for line_no, raw_line in enumerate(raw.decode("utf-8").splitlines(), start=1):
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
            classification, _ = classify_record(record, line_no)
            counts[classification] += 1
        print(json.dumps({"source": str(source), "counts": counts}, indent=2))
        return 0

    manifest = rebuild(investment_dir)
    print(
        f"rebuilt {manifest['verified_records']} paper-confirmed records "
        f"from {manifest['original_records']} -> {investment_dir / VERIFIED_TRADES_FILENAME}"
    )
    print(f"counts: {manifest['counts']}")
    print(f"manifest: {investment_dir / VERIFIED_MANIFEST_FILENAME}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
