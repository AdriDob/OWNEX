# FINANCIAL REMEDIATION REPORT — OWNEX V6.1 Phase-2 (LANE C)

**Date:** 2026-11-26 · **Lane:** C — Financial Remediation · **Basis:** `AUDIT_FINANCE_PROVENANCE.md`, `CAPITAL_ANOMALY_FORENSICS.md`, `COORDINATOR_SYNTHESIS.md`
**Principle:** reversible remediation — quarantine = flag/mark, **zero deletions**.

---

## 1. What was done

| # | Task | Status |
|---|------|--------|
| 1 | Classify all ledger entries + manifest + reversible quarantine | ✅ Done — 97/97 flagged |
| 2 | Fix `fee_deducted` counted as income (`abs()` bug) | ✅ Fixed in `truth_layer.py` |
| 3 | Pending double-count (`dashboard.py:204`) | ⚠️ Documented for dashboard owner — see §5 |
| 4 | `FINANCIAL_DATA_UNTRUSTED` gate | ✅ `data_trust` field on state + API responses |
| 5 | Tests | ✅ 18 tests, all passing |
| 6 | This report | ✅ |

## 2. Classification results (real DB: `database/catseye.db`, 97 rows)

Script: `scripts/reconcile_financial_fixtures.py` → manifest:
`docs/v6.1/PHASE_2/financial_fixture_manifest.json` (per-entry: entry_id, source,
source_id, event, platform, amount, bucket, provenance, reason).

| Lifecycle bucket | Rows | | Provenance | Rows |
|---|---|---|---|---|
| PAID_VERIFIED (payout_received) | 25 | | fixture | 97 |
| AWARDED (bounty_approved) | 26 | | seed | 0 |
| PENDING (bounty_pending + withdrawal req/proc) | 26 | | paper | 0 |
| ADVERTISED (bounty_created) | 17 | | simulated | 0 |
| FEE (fee_deducted) | 3 | | verified | 0 |
| | | | unverified | 0 |

- **Quarantined: 97/97 entries, abs Σ = $63,808.92** (all platforms: hackerone 80, test_platform 14, bug_bounty 3).
- Detection signals used (see `classify_provenance`, `cores/financial/truth_layer.py:366`):
  `metadata.test=true`, `platform=test_platform`, test/fixture tokens in
  source_id/description/metadata (`test_*`, `*_test_*`, `h\d+_\d+`, `synth_*`,
  `fee_\d+`, `final_test|final_verify*`), fixture `case_number` patterns
  (`case_N`, `pending_N`, `approved_N`, `synthetic_N`), `revenue_state` echoes,
  `generated` epoch markers, `source=seed_data`, paper/simulated markers.
- Verified-provenance requires `external_api*` source or tx_hash/proof/confirmation
  evidence — **zero rows qualify** (matches audit).

## 3. What changed in code

### `cores/financial/truth_layer.py`
- **Provenance engine** (new): `ProvenanceVerdict`, `classify_provenance()`,
  `is_quarantined()`, `quarantine_metadata()`, `unquarantine_metadata()`,
  `EVENT_BUCKET_MAP`, `OUTFLOW_EVENTS`, `_compute_data_trust()`.
- **Quarantine exclusion**: `get_state()` skips quarantined entries from ALL
  aggregates (verified/pending/withdrawn/estimated/manual/disputed, per-platform,
  per-category) and reports them via `quarantined_entries` / `quarantined_amount`.
- **Fee sign fix**: `amount = -abs(e.amount)` for `OUTFLOW_EVENTS`
  (fee_deducted, crypto_gas_fee, exchange_fee, crypto_swap, crypto_withdrawal,
  exchange_trade). Fees now *reduce* verified balance instead of inflating it.
  Verified: payout 1000 + fee 25 → `verified_balance = 975.00` (was 1025.00).
- **Trust gate**: `FinancialState.data_trust` ∈ {`FINANCIAL_DATA_TRUSTED`,
  `FINANCIAL_DATA_UNTRUSTED`} + `trust_reasons`. TRUSTED only when every
  contributing (non-quarantined) entry has verified external provenance.
  Empty/quarantined-only ledgers → UNTRUSTED. Exposed in `to_dict()`.
- `get_state(entries=None)` accepts injected entries for tests (wallet stays
  live-ledger-only).

### `scripts/reconcile_financial_fixtures.py` (new)
- Dry-run default: classifies, prints report, writes manifest JSON.
- `--apply`: merges `metadata["quarantine"] = {provenance, bucket, reason,
  classified_at, script}` into `ledger_entries.metadata_json` (UPDATE, no
  deletes, other metadata keys preserved). **Applied: 97/97 flagged.**
- `--unquarantine`: removes the flag → row returns to aggregates.
  Verified live: restore → re-apply round-trip works.

### `api/routers/financial_truth.py` (additive only)
- `/api/financial/state` → `to_dict()` now includes `data_trust`,
  `trust_reasons`, `quarantined_entries`, `quarantined_amount`.
- `/state/summary` → same four fields added.
- `/dashboard` → adds `data_trust` block.
- `/capital/snapshot` → adds `data_trust` block + `canonical_pending_usd`
  (truth-layer pending only; see §5).

### `cores/financial/reconciliation.py`
- `check_platform()` now skips quarantined ledger entries → fixture rows no
  longer generate false ORPHAN_ENTRY/MISSING_PAYOUT discrepancies.

### `tests/test_v61_financial_remediation.py` (new, 18 tests)
Classification units, fee-exclusion (both +25 and −10 stored signs), quarantine
exclusion, unquarantine restore, metadata round-trip, UNTRUSTED/TRUSTED gating,
`to_dict` fields, **real-97-rows read-only classification** (direct sqlite
`mode=ro` — pytest conftest redirects DATABASE_URL to a temp DB), manifest shape.

## 4. Current state of the metrics (post-remediation, dev DB)

```
verified_balance = 0.00   pending_balance = 0.00   estimated = 0.00
quarantined_entries = 97  quarantined_amount = $63,808.92
data_trust = FINANCIAL_DATA_UNTRUSTED
reason = "no unquarantined ledger entries — all figures derive from
          fixtures/quarantined rows or an empty ledger"
```

All headline figures are now **zero + explicitly UNTRUSTED** instead of
fixture-inflated. `patrimonio_total` via `get_dashboard()` will still show
non-zero **wallet-side** numbers — see residual risks.

## 5. Pending double-count — precise handoff to dashboard owner

**Location:** `cores/financial/dashboard.py:204`
```python
pendiente = round(wallet.pending_balance + state.pending_balance, 2)
```
`compute_wallet().pending_balance` (`cores/ledger/__init__.py:211-212`) sums
`BOUNTY_APPROVED + BOUNTY_PENDING` events; `state.pending_balance` sums the
**same rows** re-classified as PENDING by the truth layer. The addition is a
structural double-count for ANY data, not just fixtures (pre-fix it reported
80,339.77 = 2 × 40,169.89).

**Recommended fix (dashboard lane):** `pendiente = round(state.pending_balance, 2)`
— or expose both scopes separately. `canonical_pending_usd` in
`/capital/snapshot` already provides the correct value additively.

**Related residual (ledger owner):** `compute_wallet()` (`cores/ledger/__init__.py:199-228`)
does not know about quarantine — `wallet.available_balance` still sums the 97
fixture payouts/fees, so `liquidez.disponible`/`congelado` in `get_dashboard()`
remain contaminated until `_all_entries()` consumers filter quarantined rows or
`compute_wallet` adopts `is_quarantined()`. truth_layer exposes the canonical
aggregates; dashboard composition is owned by the opencode lane.

## 6. What's still UNTRUSTED and why

1. **All current figures** — zero verified-provenance entries exist; trust flips
   to `FINANCIAL_DATA_TRUSTED` only when real `external_api`/evidence-backed rows
   are the sole contributors.
2. **UNVERIFIED provenance is NOT quarantined** — manual_input/system/unknown
   rows still count toward balances but keep `data_trust=UNTRUSTED`. Ambiguous
   records were preserved per mandate (no deletion).
3. **Write-path gate missing** — any caller can still `record_event(PAYOUT_RECEIVED)`
   and mint VERIFIED_REAL *if* it also uses an `external_api*` source or attaches
   tx_hash/proof. Recommend (separate lane): require evidence metadata for
   VERIFIED classification on the write path, per audit §9.5.
4. **`detalle` scope-mix** (`dashboard.py:186` verified+pending vs verified-only
   total) — unchanged, owned by dashboard lane (audit §9.2).
5. **Currency not enforced** in aggregates — all rows USD today; a single
   non-USD row would silently inflate totals (audit §6).

## 7. Verification

- `pytest tests/test_v61_financial_remediation.py -x -q` → **18 passed**
- `pytest tests -k "financ or ledger or truth or reconcil or wallet"` → **259 passed** (no regressions)
- `ruff check` on all touched files → **clean**
- Live DB: `--apply` flagged 97/97; `--unquarantine` restored; re-`--apply` re-flagged.
  Note: for these rows the *classifier itself* already marks them fixture, so
  unquarantine alone does not re-admit them — correct, since they are provably
  non-real. The flag mechanism matters for ambiguous rows the classifier cannot
  convict (those restore fully — covered by `test_unquarantine_restores_entry`).
