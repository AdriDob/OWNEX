"""V6.1 Phase-2 — financial remediation tests (LANE C).

Covers:
  - provenance classification correctness on the REAL ledger rows (read-only)
  - fee_deducted must never count as income (abs() sign fix)
  - quarantine exclusion + reversibility (flag on/off restores aggregates)
  - FINANCIAL_DATA_UNTRUSTED gating on truth-layer state
"""

from __future__ import annotations

import importlib.util
import json
import sys
import uuid
from pathlib import Path

import pytest

from cores.financial.truth_layer import (
    DATA_TRUST_TRUSTED,
    DATA_TRUST_UNTRUSTED,
    QUARANTINE_PROVENANCE,
    TruthLayer,
    classify_provenance,
    is_quarantined,
    quarantine_metadata,
    unquarantine_metadata,
)
from cores.ledger import LedgerEntryData, LedgerEvent

REPO_ROOT = Path(__file__).resolve().parents[1]
DEV_DB = REPO_ROOT / "database" / "catseye.db"


def _entry(
    event: LedgerEvent,
    amount: float,
    *,
    source: str = "system",
    source_id: str = "",
    platform: str = "hackerone",
    description: str = "",
    metadata: dict | None = None,
) -> LedgerEntryData:
    return LedgerEntryData(
        event=event,
        amount=amount,
        currency="USD",
        description=description,
        source=source,
        source_id=source_id,
        platform=platform,
        timestamp="2026-01-01T00:00:00+00:00",
        entry_id=str(uuid.uuid4()),
        metadata=metadata or {},
    )


# ── Classification unit tests ────────────────────────────────────────


def test_classify_seed_data() -> None:
    v = classify_provenance(_entry(LedgerEvent.BOUNTY_CREATED, 100, source="seed_data", source_id="seed_1"))
    assert v.provenance == "seed"
    assert v.quarantined
    assert v.bucket == "ADVERTISED"


def test_classify_paper() -> None:
    v = classify_provenance(_entry(LedgerEvent.PAYOUT_RECEIVED, 50, source="paper_trading", source_id="paper_1"))
    assert v.provenance == "paper"
    assert v.quarantined


def test_classify_verified_external_api() -> None:
    v = classify_provenance(_entry(LedgerEvent.PAYOUT_RECEIVED, 500, source="external_api:hackerone", source_id="report_1"))
    assert v.provenance == "verified"
    assert not v.quarantined
    assert v.bucket == "PAID_VERIFIED"


def test_classify_verified_tx_hash_evidence() -> None:
    v = classify_provenance(
        _entry(
            LedgerEvent.WITHDRAWAL_COMPLETED,
            200,
            source="bank_payout:wise",
            source_id="wd_1",
            metadata={"tx_hash": "0xabc", "confirmation": "api_verified"},
        )
    )
    assert v.provenance == "verified"
    assert v.bucket == "WITHDRAWN_VERIFIED"


def test_classify_fixture_markers() -> None:
    for kwargs in (
        {"source_id": "test_item_3", "platform": "bug_bounty"},
        {"source_id": "h1_1", "metadata": {"case_number": "case_1"}},
        {"source_id": "synth_1", "metadata": {"case_number": "synthetic_1"}},
        {"source_id": "unification_test_8", "platform": "test_platform"},
        {"source_id": "x", "metadata": {"test": True}},
        {"source_id": "x", "metadata": {"revenue_state": "paid"}},
        {"source_id": "x", "metadata": {"generated": 1792014330.5}},
        {"source_id": "x", "description": "Synthetic entry #1"},
    ):
        e = _entry(LedgerEvent.PAYOUT_RECEIVED, 10, **kwargs)  # type: ignore[arg-type]
        v = classify_provenance(e)
        assert v.provenance in QUARANTINE_PROVENANCE, (kwargs, v)
        assert v.quarantined


def test_classify_unverified_manual() -> None:
    v = classify_provenance(_entry(LedgerEvent.ADJUSTMENT_MANUAL, 25, source="manual_input", source_id="adj_1", platform="manual"))
    assert v.provenance == "unverified"
    assert not v.quarantined
    assert v.bucket == "REFUND"


# ── Fee sign fix ─────────────────────────────────────────────────────


def test_fee_deducted_is_not_income() -> None:
    """fee_deducted must subtract from verified, never add (abs() bug fix)."""
    entries = [
        _entry(LedgerEvent.PAYOUT_RECEIVED, 1000.0, source="external_api:hackerone", source_id="r1"),
        _entry(LedgerEvent.FEE_DEDUCTED, 25.0, source="external_api:hackerone", source_id="f1"),
    ]
    state = TruthLayer().get_state(entries=entries)
    assert state.verified_balance == pytest.approx(975.0)
    # Fee still shows up in the verified_real category breakdown, signed.
    assert state.by_category["verified_real"].amount == pytest.approx(975.0)


def test_fee_deducted_negative_stored_amount() -> None:
    entries = [
        _entry(LedgerEvent.PAYOUT_RECEIVED, 100.0, source="external_api:x", source_id="r1"),
        _entry(LedgerEvent.FEE_DEDUCTED, -10.0, source="external_api:x", source_id="f1"),
    ]
    state = TruthLayer().get_state(entries=entries)
    assert state.verified_balance == pytest.approx(90.0)


# ── Quarantine exclusion + reversibility ─────────────────────────────


def test_quarantined_entry_excluded_from_state() -> None:
    fixture = _entry(
        LedgerEvent.PAYOUT_RECEIVED,
        500.0,
        source="hackerone",
        source_id="test_item_9",
        platform="bug_bounty",
    )
    real = _entry(LedgerEvent.PAYOUT_RECEIVED, 300.0, source="external_api:hackerone", source_id="r2")
    state = TruthLayer().get_state(entries=[fixture, real])
    assert state.quarantined_entries == 1
    assert state.quarantined_amount == pytest.approx(500.0)
    assert state.verified_balance == pytest.approx(300.0)
    # Quarantined platform contributes nothing — it may not even appear.
    assert state.by_platform.get("bug_bounty") is None or state.by_platform["bug_bounty"].verified_balance == 0.0


def test_unquarantine_restores_entry() -> None:
    """metadata['quarantine'] flag is reversible: removing it restores aggregates."""
    entry = _entry(
        LedgerEvent.ADJUSTMENT_MANUAL,
        40.0,
        source="manual_input",
        source_id="adj_flagged",
        platform="manual",
    )
    flagged_meta = quarantine_metadata(entry.metadata, classify_provenance(entry), "2026-01-01T00:00:00+00:00")
    flagged = LedgerEntryData(**{**entry.__dict__, "metadata": flagged_meta})
    assert is_quarantined(flagged)

    state_quarantined = TruthLayer().get_state(entries=[flagged])
    assert state_quarantined.manual_balance == 0.0
    assert state_quarantined.quarantined_entries == 1

    restored_meta = unquarantine_metadata(flagged_meta)
    restored = LedgerEntryData(**{**entry.__dict__, "metadata": restored_meta})
    assert not is_quarantined(restored)
    assert "quarantine" not in restored.metadata

    state_restored = TruthLayer().get_state(entries=[restored])
    assert state_restored.manual_balance == pytest.approx(40.0)
    assert state_restored.quarantined_entries == 0


def test_metadata_roundtrip_preserves_other_keys() -> None:
    meta = {"foo": "bar", "nested": {"a": 1}}
    v = classify_provenance(_entry(LedgerEvent.BOUNTY_CREATED, 1, source="seed_data"))
    flagged = quarantine_metadata(meta, v, "ts")
    assert flagged["foo"] == "bar" and flagged["nested"] == {"a": 1}
    assert "quarantine" in flagged
    restored = unquarantine_metadata(flagged)
    assert restored == meta


# ── Trust gating ─────────────────────────────────────────────────────


def test_untrusted_when_only_fixtures() -> None:
    entries = [
        _entry(LedgerEvent.PAYOUT_RECEIVED, 100.0, source="hackerone", source_id="test_x", platform="test_platform"),
        _entry(
            LedgerEvent.BOUNTY_APPROVED, 200.0, source="revenue_ledger", source_id="final_test_1", platform="hackerone", metadata={"revenue_state": "awarded"}
        ),
    ]
    state = TruthLayer().get_state(entries=entries)
    assert state.data_trust == DATA_TRUST_UNTRUSTED
    assert state.verified_balance == 0.0
    assert state.pending_balance == 0.0
    assert state.quarantined_entries == 2
    assert state.trust_reasons


def test_untrusted_when_empty() -> None:
    state = TruthLayer().get_state(entries=[])
    assert state.data_trust == DATA_TRUST_UNTRUSTED


def test_untrusted_with_unverified_contributor() -> None:
    entries = [
        _entry(LedgerEvent.PAYOUT_RECEIVED, 100.0, source="external_api:x", source_id="r1"),
        _entry(LedgerEvent.ADJUSTMENT_MANUAL, 5.0, source="manual_input", source_id="a1", platform="manual"),
    ]
    state = TruthLayer().get_state(entries=entries)
    assert state.data_trust == DATA_TRUST_UNTRUSTED
    assert any("unverified" in r for r in state.trust_reasons)


def test_trusted_when_all_verified() -> None:
    entries = [
        _entry(LedgerEvent.PAYOUT_RECEIVED, 100.0, source="external_api:x", source_id="r1"),
        _entry(LedgerEvent.PAYOUT_RECEIVED, 50.0, source="external_api:y", source_id="r2", platform="bugcrowd"),
    ]
    state = TruthLayer().get_state(entries=entries)
    assert state.data_trust == DATA_TRUST_TRUSTED
    assert state.verified_balance == pytest.approx(150.0)


def test_to_dict_exposes_trust_fields() -> None:
    state = TruthLayer().get_state(entries=[])
    d = state.to_dict()
    assert d["data_trust"] == DATA_TRUST_UNTRUSTED
    assert "quarantined_entries" in d and "trust_reasons" in d


# ── Real ledger rows (read-only) ─────────────────────────────────────


@pytest.mark.skipif(not DEV_DB.exists(), reason="dev database not present")
def test_real_ledger_rows_all_quarantined() -> None:
    """All 97 rows in database/catseye.db are fixtures — classifier must catch 100%.

    Reads the dev DB file directly (read-only): the pytest conftest redirects
    DATABASE_URL to a temp DB, so ``_all_entries()`` would see an empty ledger.
    """
    import sqlite3

    con = sqlite3.connect(f"file:{DEV_DB}?mode=ro", uri=True)
    try:
        rows = con.execute(
            "SELECT entry_id, event, amount, currency, description, source, source_id, platform, timestamp, metadata_json FROM ledger_entries ORDER BY id"
        ).fetchall()
    finally:
        con.close()
    if not rows:
        pytest.skip("ledger_entries table is empty")
    assert len(rows) >= 97, f"expected at least the audited 97 fixture rows, found {len(rows)}"

    entries = [
        LedgerEntryData(
            event=LedgerEvent(r[1]),
            amount=r[2],
            currency=r[3] or "USD",
            description=r[4] or "",
            source=r[5] or "system",
            source_id=r[6] or "",
            platform=r[7] or "internal",
            timestamp=r[8],
            entry_id=r[0],
            metadata=json.loads(r[9] or "{}"),
        )
        for r in rows
    ]

    by_provenance: dict[str, int] = {}
    for e in entries:
        v = classify_provenance(e)
        by_provenance[v.provenance] = by_provenance.get(v.provenance, 0) + 1
        # Every row must be non-monetary: either quarantined (fixture/seed/
        # paper/simulated) or explicitly unverified (claim with no external
        # evidence — demo payouts). Neither may ever move a balance.
        assert v.quarantined or v.provenance == "unverified", f"entry {e.entry_id} ({e.source_id}) escaped the evidence gate: {v}"
        assert is_quarantined(e) or v.provenance == "unverified"

    assert set(by_provenance) <= QUARANTINE_PROVENANCE | {"unverified"}

    state = TruthLayer().get_state(entries=entries)
    assert state.quarantined_entries >= 97
    assert state.verified_balance == 0.0
    assert state.pending_balance == 0.0
    assert state.estimated_balance == 0.0
    assert state.data_trust == DATA_TRUST_UNTRUSTED


# ── Manifest builder ─────────────────────────────────────────────────


def _load_script():
    spec = importlib.util.spec_from_file_location("reconcile_financial_fixtures", REPO_ROOT / "scripts" / "reconcile_financial_fixtures.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_manifest_builder_shape() -> None:
    mod = _load_script()
    entries = [
        _entry(LedgerEvent.PAYOUT_RECEIVED, 100.0, source="external_api:x", source_id="r1"),
        _entry(LedgerEvent.BOUNTY_CREATED, 50.0, source="hackerone", source_id="h1_1", metadata={"case_number": "case_1"}),
    ]
    manifest = mod.build_manifest(entries)
    assert manifest["total_entries"] == 2
    assert manifest["quarantined_entries"] == 1
    row = next(r for r in manifest["entries"] if r["source_id"] == "h1_1")
    assert row["bucket"] == "ADVERTISED"
    assert row["provenance"] in QUARANTINE_PROVENANCE
    assert row["reason"]
    json.dumps(manifest)  # must be JSON-serializable
