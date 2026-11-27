# TRADES RECOVERY — OWNEX V5.2

Derived, reversible reconstruction of the polluted trade history audited in
`docs/v5.1/DATA_FORENSICS.md`. The original `trades.jsonl` is **never
modified** — it stays byte-identical as the forensic archive.

## What was built

| Piece | Path |
|---|---|
| Rebuild script | `scripts/rebuild_trades_verified.py` |
| Path/provenance accessor | `core/investment/_paths.py` (`trades_path()`, `trades_data_trust()` — pre-existing V5.2 plumbing) |
| Consumer wiring | `core/investment/metrics.py` (`_load_history`, `_persist_trade`, `consolidated_metrics`) |
| Tests | `tests/test_trades_recovery.py` (8 tests) |
| Derived output (live) | `~/.ownex/investment/trades_verified.jsonl` + `trades_verified.manifest.json` |
| Derived output (legacy) | `~/.orion/investment/trades_verified.jsonl` + `trades_verified.manifest.json` |

## Classification results (real run, 2026-11-24)

Source: `~/.ownex/investment/trades.jsonl` — 442 records,
sha256 `2df76d3ac5c65a26544819db22304b786f95c4882e21c9f71ba57266be5000e7`
(unchanged before/after; verified byte-identical).

| Class | Count | Lines | Fate |
|---|---|---|---|
| PAPER_CONFIRMED | **30** | 1–15, 21–35 | copied to `trades_verified.jsonl` with `_recovery` annotation |
| TEST_CONFIRMED | 407 | 36–442 | excluded; counted in manifest only |
| AMBIGUOUS | 5 | 16–20 | excluded; listed in manifest with reasons |
| UNKNOWN | 0 | — | none appended after the forensic snapshot |

Legacy `~/.orion/investment/trades.jsonl` (226 records, the pre-migration
copy): same 30 paper + 5 ambiguous; 191 test records → TEST_CONFIRMED.
Both derived files were generated; originals untouched
(sha256 `228e6918…` before/after).

### The 5 AMBIGUOUS records

All `global_arbitrage` paper-shaped rows with corrupt payloads — symbol
`U/USD`, entry `0.000337` → exit `0.99901`, pnl ≈ **+1,481,710 each**
(lines 16–20). Manifest reasons: `implausible_pnl_magnitude`,
`implausible_pnl_pct_magnitude`. Almost certainly a `paper_trade.py`
parsing bug; the intended records cannot be reconstructed. Excluded from
all metrics.

## Provenance labels (honest reporting)

`core/investment/_paths.py` resolves the effective trade file:

- `trades_verified.jsonl` **exists** → reads/writes go there;
  `consolidated_metrics()` (and therefore `manager.get_metrics()`,
  `manager.get_status()["summary"]`, `/api/investment/metrics`) reports:
  - `data_trust: "PAPER_ONLY_RECOVERED"`
  - `data_provenance: "paper_only_recovered"`
  - `data_source: "trades_verified.jsonl"`
- `trades_verified.jsonl` **absent** → falls back to raw `trades.jsonl`;
  labels become `data_trust: "UNTRUSTED"`, `data_provenance:
  "untrusted_original"`, `data_source: "trades.jsonl"`.

Verified live: `total_trades=30`, `total_pnl=+195.10` (simulated paper
only) instead of the polluted ~6.8M. **These are simulated paper trades —
never exchange-verified, never "real performance".**

New `record_trade` writes append to whichever file `trades_path()`
returns, so post-rebuild trades land in `trades_verified.jsonl` and stay
visible to metrics.

## Reversibility / rollback

1. **Full rollback**: delete `trades_verified.jsonl` and
   `trades_verified.manifest.json` in the affected data dir(s). Consumers
   instantly fall back to the untouched original and report `UNTRUSTED`.
2. The original `trades.jsonl` was only ever opened read-only; its sha256
   is recorded in each manifest (`original_sha256`).
3. Re-run anytime: `OWNEX_DATA_DIR=$HOME/.ownex python
   scripts/rebuild_trades_verified.py` (idempotent — byte-identical output
   for identical input; `--dry-run` classifies without writing).

## Residual risks

- **`daily_snapshots.jsonl` is still polluted** — it mirrors the old
  corrupted state (e.g. `total_pnl` spikes, `deployed` anomalies). Out of
  scope for V5.2 trades recovery; needs its own rebuild/quarantine pass.
- **`allocation_state.json` / `manager_state.json`** still carry test-
  written P&L (`global_arbitrage.pnl_usd`, `payout_allocated` events with
  `source: "test"`). Not touched here.
- The verified file contains **paper-simulated** results; presenting them
  as real performance would be dishonest — the `PAPER_ONLY_RECOVERED`
  label exists precisely to prevent that.
- Records appended to `trades.jsonl` **after** line 442 classify as
  `UNKNOWN` and are excluded — conservative by design. If genuine live
  trades ever appear, they need an explicit provenance path, not this
  forensic rebuild.
- The rebuild is line-number aware for the TEST cluster (36–442 per the
  forensic snapshot); a rewritten/reordered source file would need a fresh
  forensic pass before rebuilding.
