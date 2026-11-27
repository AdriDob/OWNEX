#!/usr/bin/env python3
"""V6.1 Phase-2 — Financial fixtures reconciliation (reversible quarantine).

Classifies every row in ``ledger_entries`` into a lifecycle bucket
(ADVERTISED / PENDING / AWARDED / PAID_VERIFIED / WITHDRAWN_VERIFIED / FEE /
REFUND / OTHER) plus a provenance verdict (verified / fixture / seed / paper /
simulated / unverified), emits a JSON manifest + console report, and — only
with ``--apply`` — writes a reversible ``metadata["quarantine"]`` flag.

QUARANTINE NEVER DELETES. ``--unquarantine`` removes the flag and restores the
row to the truth-layer aggregates. Classification logic lives in
``cores/financial/truth_layer.py`` (single source of truth).

Usage:
    python scripts/reconcile_financial_fixtures.py                 # dry-run report + manifest
    python scripts/reconcile_financial_fixtures.py --apply         # write quarantine flags
    python scripts/reconcile_financial_fixtures.py --unquarantine  # remove all flags (restore)
    python scripts/reconcile_financial_fixtures.py --manifest out.json
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cores.financial.truth_layer import (  # noqa: E402
    ProvenanceVerdict,
    classify_provenance,
    is_quarantined,
    quarantine_metadata,
    unquarantine_metadata,
)
from cores.ledger import _all_entries  # noqa: E402

DEFAULT_MANIFEST = Path("docs/v6.1/PHASE_2/financial_fixture_manifest.json")


def build_manifest(entries: list[Any]) -> dict[str, Any]:
    """Classify every entry; return manifest dict (no DB writes)."""
    rows: list[dict[str, Any]] = []
    by_provenance: Counter[str] = Counter()
    by_bucket: Counter[str] = Counter()
    by_platform_prov: Counter[str] = Counter()
    quarantined = 0
    quarantined_amount = 0.0

    for e in entries:
        verdict: ProvenanceVerdict = classify_provenance(e)
        flagged = is_quarantined(e)
        amount = abs(float(e.amount or 0.0))
        if flagged:
            quarantined += 1
            quarantined_amount += amount
        by_provenance[verdict.provenance] += 1
        by_bucket[verdict.bucket] += 1
        by_platform_prov[f"{e.platform}:{verdict.provenance}"] += 1
        rows.append(
            {
                "entry_id": e.entry_id,
                "event": e.event.value if hasattr(e.event, "value") else str(e.event),
                "amount": round(float(e.amount or 0.0), 2),
                "currency": e.currency,
                "source": e.source,
                "source_id": e.source_id,
                "platform": e.platform,
                "timestamp": e.timestamp,
                "bucket": verdict.bucket,
                "provenance": verdict.provenance,
                "quarantined": flagged,
                "reason": verdict.reason,
            }
        )

    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "script": "scripts/reconcile_financial_fixtures.py",
        "total_entries": len(entries),
        "quarantined_entries": quarantined,
        "quarantined_amount_usd": round(quarantined_amount, 2),
        "by_provenance": dict(by_provenance.most_common()),
        "by_bucket": dict(by_bucket.most_common()),
        "by_platform_provenance": dict(by_platform_prov.most_common()),
        "entries": rows,
    }


def _set_flags(entries: list[Any], mark: bool) -> tuple[int, int]:
    """Write or remove metadata['quarantine'] on ledger rows. Returns (changed, scanned)."""
    from database.db import SessionLocal
    from database.models import LedgerEntry as LedgerEntryModel

    classified_at = datetime.now(UTC).isoformat()
    changed = 0
    session = SessionLocal()
    try:
        rows = {r.entry_id: r for r in session.query(LedgerEntryModel).all()}
        for e in entries:
            row = rows.get(e.entry_id)
            if row is None:
                continue
            meta = json.loads(row.metadata_json or "{}")
            has_flag = "quarantine" in meta
            if mark:
                if not has_flag and classify_provenance(e).quarantined:
                    meta = quarantine_metadata(meta, classify_provenance(e), classified_at)
                elif has_flag:
                    continue  # already flagged — leave untouched
                else:
                    continue  # not classed as non-real — do not flag
            else:
                if not has_flag:
                    continue
                meta = unquarantine_metadata(meta)
            row.metadata_json = json.dumps(meta)
            changed += 1
        session.commit()
    finally:
        session.close()
    return changed, len(entries)


def _print_report(manifest: dict[str, Any]) -> None:
    print(f"Ledger entries scanned : {manifest['total_entries']}")
    print(f"Quarantined            : {manifest['quarantined_entries']} "
          f"(abs ${manifest['quarantined_amount_usd']:,.2f})")
    print("\nBy provenance:")
    for prov, n in manifest["by_provenance"].items():
        print(f"  {prov:<12} {n}")
    print("\nBy lifecycle bucket:")
    for bucket, n in manifest["by_bucket"].items():
        print(f"  {bucket:<18} {n}")
    print("\nBy platform:provenance:")
    for key, n in manifest["by_platform_provenance"].items():
        print(f"  {key:<28} {n}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="write quarantine flags to ledger_entries.metadata_json")
    parser.add_argument("--unquarantine", action="store_true", help="remove quarantine flags (restore entries)")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST, help="manifest JSON output path")
    parser.add_argument("--no-manifest", action="store_true", help="skip writing the manifest file")
    args = parser.parse_args()

    if args.apply and args.unquarantine:
        parser.error("--apply and --unquarantine are mutually exclusive")

    entries = _all_entries()
    manifest = build_manifest(entries)
    _print_report(manifest)

    if args.apply:
        changed, scanned = _set_flags(entries, mark=True)
        print(f"\nAPPLIED: flagged {changed}/{scanned} entries (quarantine=metadata flag, reversible)")
    elif args.unquarantine:
        changed, scanned = _set_flags(entries, mark=False)
        print(f"\nRESTORED: unflagged {changed}/{scanned} entries")
    else:
        print("\nDRY-RUN: no DB writes. Re-run with --apply to quarantine, --unquarantine to restore.")

    if not args.no_manifest:
        args.manifest.parent.mkdir(parents=True, exist_ok=True)
        args.manifest.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
        print(f"Manifest written: {args.manifest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
