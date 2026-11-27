# AUDIT — Financial Provenance (OWNEX V6.1 Phase-1)

**Auditor:** FINANCIAL-PROVENANCE (read-only)
**Date:** 2026-11-26
**Scope:** `/api/financial/capital/snapshot` → `api/routers/financial_truth.py:284-390` → `cores/financial/dashboard.py::get_dashboard()` (:166-237) → `cores/financial/truth_layer.py::TruthLayer.get_state()` (:329-422) → `cores/ledger/__init__.py::_all_entries()` (:187-196) → SQLite `ledger_entries` table.

**Verdict up front: NO figure in this endpoint can be shown as real today.**
100% of the 97 ledger entries are test fixtures, synthetic seeds, manual test
writes, or orphaned writes from removed code. Zero entries originate from a
real platform API sync (`external_api`/`synced_cache` sources: **0 rows**).

---

## 1. Data lineage

```
api/routers/financial_truth.py:284 capital_snapshot()
  └─ cores/financial/dashboard.py:166 get_dashboard()
       ├─ truth_layer.get_state()          → verified/pending/estimated/manual per platform
       ├─ compute_wallet()                 → available/pending/locked (cores/ledger/__init__.py:199-228)
       ├─ crypto_mgr.get_summary()         → total_usd (in-memory _SYNC_HISTORY only)
       ├─ takenos connector get_summary()  → in-memory balance (manual/CSV/Solana)
       └─ apps.atlas PortfolioEngine       → exchange connectors, no creds → 0
```

Ledger storage: single SQLite table `ledger_entries`
(`database/models.py:899`, `database/catseye.db`, 97 rows).
`_all_entries()` reads **all rows, no filter** (`cores/ledger/__init__.py:193`).

DB resolution (`database/db.py:74-89`): dev mode → `./database/catseye.db`
relative to process cwd. Live server (PID 70644, `uvicorn api.main:app`, cwd
`/home/adriel/projects/Rastro`) uses `database/catseye.db`.
`~/.ownex/database/catseye.db` holds an **identical copy** (same 97 entry_ids,
0 diff) — the `~/.ownex` copy is a migration artifact, not a second source.

`data/financial_ledger.json` (2 entries: income 1000 hackerone `verified:false`,
expense 200 manual) is a **legacy orphan** — no code reads it (grep: zero
consumers outside `core/` legacy tree).

## 2. Exact arithmetic reconciliation

Truth-layer classification (`truth_layer.py:67-92`): `payout_received`,
`fee_deducted`, crypto events → VERIFIED_REAL; `bounty_approved`,
`bounty_pending`, withdrawal states → PENDING; `bounty_created` → ESTIMATED.
`amount = abs(e.amount)` (:343) — **sign is discarded**.

| Component | Reported | Formula | Recomputed |
|---|---|---|---|
| `patrimonio_total` | 15,441.98 | crypto(0) + `real_balance` + takenos(0) + atlas(0) | **15,441.98** ✓ |
| `real_balance` (=verified) | — | payout_received 15,336.98 + fee_deducted 105.00 | 15,441.98 ✓ |
| `plataformas_bounty.detalle` Σ | 55,611.86 | per-platform `verified + pending` | 55,611.86 ✓ |
| ├ bug_bounty | 1,750.00 | 1,750 verified + 0 pending | ✓ |
| ├ hackerone | 47,951.86 | 10,541.98 verified + 37,409.89 pending | ✓ |
| └ test_platform | 5,910.00 | 3,150 verified + 2,760 pending | ✓ |
| `liquidez.pendiente` | 80,339.77 | `wallet.pending` + `state.pending` | **double-count** see §4 |
| `liquidez.disponible` | 15,231.98 | `wallet.available` + crypto×0.9 + takenos×0.95 | ✓ |

### Entry-level breakdown (97 rows, `database/catseye.db`)

| source | platform | event | rows | Σ abs(amount) | TruthLayer class | Provenance verdict |
|---|---|---|---|---|---|---|
| execution_queue | bug_bounty | payout_received | 3 | 1,750.00 | VERIFIED_REAL | **TEST** — ids `test_item_3`, `integration_test_1`, `test-evidence-integration` |
| hackerone | hackerone | payout_received | 11 | 2,836.98 | VERIFIED_REAL | **TEST/SYNTHETIC** — `synth_1..10` (`case_number:"synthetic_N"`), duplicated ×2 |
| hackerone | hackerone | bounty_approved | 11 | 10,114.82 | PENDING | **TEST** — `h3_1..h5` `case_number:"approved_N"`, duplicated ×2 |
| hackerone | hackerone | bounty_pending | 11 | 4,495.07 | PENDING | **TEST** — `h2_*` + `synth_4`, duplicated ×2 |
| hackerone | hackerone | bounty_created | 12 | 8,197.06 | ESTIMATED | **TEST** — `h1_*` + `synth_3/5`, duplicated ×2 |
| hackerone | hackerone | fee_deducted | 3 | 105.00 | VERIFIED_REAL | **TEST** — `fee_1..3`, and **added as income** (abs bug) |
| revenue_ledger | hackerone | bounty_approved | 12 | 22,800.00 | PENDING | **TEST** — `final_test_1` (4,600×3), `final_verify*` (1,000×3 each ×3 runs) |
| revenue_ledger | hackerone | payout_received | 4 | 7,600.00 | VERIFIED_REAL | **TEST** — same items' "paid" state (4,600 + 1,000×3) |
| revenue_ledger | hackerone | bounty_created/pending | 16 | 0.00 | ESTIMATED/PENDING | TEST — zero-amount state echoes |
| revenue_ledger | test_platform | bounty_approved | 3 | 2,760.00 | PENDING | **TEST** — `unification_test_8` 920×3 |
| revenue_ledger | test_platform | payout_received | 7 | 3,150.00 | VERIFIED_REAL | **TEST** — `test_entry_123`, `direct_test_1`, `bridge_test_3`, `test_bridge_direct`, `unification_test_4/7/8` (metadata `{"test": true}` on several) |
| revenue_ledger | test_platform | bounty_created/pending | 4 | 0.00 | ESTIMATED/PENDING | TEST |

**Duplicates:** 25 source_ids appear exactly twice (`h1_*`, `h2_*`, `h3_*`,
`synth_1..5`, `fee_*` — same amounts re-inserted 12 s apart on 2026-10-14,
a seed script run twice). The `*_test_*`/`final_verify*` ids each appear 8× —
one item emits one ledger row **per revenue-state transition**
(committed→created, in_progress/delivered/submitted→pending,
accepted/awarded/pending_payout→approved, paid→payout_received), so a single
fixture is counted up to **3× as approved** plus once as paid.

### Timestamps — no real activity

- 2026-08-27/28: 3 `execution_queue` payouts (test items)
- 2026-10-14 21:43:07 & 21:43:19: hackerone fixture batch ×2 (43 rows)
- 2026-10-14 21:45:30: "Synthetic entry #N" batch (5 rows, `"generated": <epoch>`)
- 2026-10-20 11:19–11:50: revenue_ledger test runs (44 rows)
- 2026-10-20 22:06: `test-evidence-integration` (1 row)

**Latest entry: 2026-10-20.** Nothing has been written in over a month; no
sync has ever produced a ledger row.

## 3. Where the ≈46k hackerone pending comes from

`detalle.hackerone = verified 10,541.98 + pending 37,409.89`:

- pending 37,409.89 = `bounty_approved` 32,914.82 (hackerone-source fixtures
  10,114.82 + **revenue_ledger test items 22,800.00**) + `bounty_pending`
  4,495.07 (h2_*/synth fixtures).
- The revenue_ledger 22,800 is the single biggest block: four test items
  (`final_test_1`, `final_verify`, `final_verify_4403607a`,
  `final_verify_2b2b7f7b`) each wrote the **same amount three times** as
  `bounty_approved` (accepted + awarded + pending_payout transitions all map
  to approved with full amount).

**None of it is a real HackerOne sync.** No module in the current tree writes
`source="hackerone"` or `source="revenue_ledger"` ledger rows (grep across
`cores/ api/ core/ scripts/ tests/`); the writers were removed code or
ad-hoc test runs. `revenue_ledger.py` itself only mutates
`execution_queue.json` payloads — it never calls `record_event`
(`cores/opportunity/revenue_ledger.py:194-275`). The "Revenue state: X
(entry: Y)" description pattern has **no producer in the current tree** —
orphaned writes.

## 4. Formula defects found (beyond contamination)

1. **`detalle` mixes scopes** (`dashboard.py:186`): `verified + pending`
   per platform vs `total = verified only`. Can never reconcile — already
   documented in `docs/v6.1/CAPITAL_ANOMALY_FORENSICS.md`.
2. **`abs(amount)`** (`truth_layer.py:343`) discards sign: `fee_deducted`
   rows *add* +105 to verified income instead of subtracting.
3. **Pending double-count** (`dashboard.py:204`):
   `liquidez.pendiente = wallet.pending_balance + state.pending_balance`.
   `compute_wallet` pending = BOUNTY_APPROVED+BOUNTY_PENDING events
   (`cores/ledger/__init__.py:211-212`) — the **same rows** truth_layer
   classifies as PENDING. 40,169.89 + 40,169.89 = 80,339.77 reported.
4. **`real_balance` label lie** (`financial_truth.py:375`):
   `"real_balance": dash["patrimonio_total"]` — the mixed
   crypto+platform+takenos+atlas total is exposed under the name
   `real_balance`.
5. **Event→category map over-trusts `payout_received`**: any writer can mint
   VERIFIED_REAL money with one `record_event` call; there is no evidence
   gate on the ledger path (unlike `revenue_ledger.record_amount`, which
   does gate `paid` — `revenue_ledger.py:225-241`,
   `payment_evidence.py`).
6. **compute_wallet ignores currency** and treats `CRYPTO_SWAP` amount as a
   USD fee (`cores/ledger/__init__.py:221-227`).

## 5. Crypto / Takenos / Atlas components

| Component | Code | Status |
|---|---|---|
| Crypto (`total_crypto_usd`) | `cores/crypto/sync_manager.py:132-148` | **Real connectors** (EVM/BTC/Solana/Tron/exchange via `identity_vault`), CoinGecko-priced — **not simulated**. BUT snapshots live in module-global `_SYNC_HISTORY` (:29) — **in-memory only, lost on restart**, and only populated by an in-process `sync_wallet()`. Currently 0. |
| Takenos | `cores/financial/takenos/connector.py:182-191` | **Manual/CSV/Solana only**, in-memory (`self._balance`, `self._transactions` — no persistence). `set_balance_manual()` is a user override with no provenance label. Currently 0. |
| Atlas | `apps/atlas/engines/portfolio.py:92-110` | Real exchange connectors (Binance/Coinbase/Kraken/Yahoo/CSV); no credentials configured → `aggregate()` returns `total_value=0`. Currently 0. |
| Firefly | `dashboard.py:37-43` | Hardcoded `{}` — safe. |

Arithmetic proof they are 0: verified ledger total is exactly 15,441.98 =
reported `patrimonio_total`, leaving 0.00 for all three.

## 6. Currency consistency

All 97 rows are `currency="USD"` (verified: `SELECT DISTINCT currency`).
**No mixed-currency summation today.** However nothing enforces it:
`compute_wallet`, `get_state`, and `detalle` all sum `abs(amount)` ignoring
`e.currency` (`truth_layer.py:343`, `ledger/__init__.py:201-227`). A single
ARS or crypto-denominated row would silently inflate USD totals. Takenos
internally tracks `ars_balance` separately but only `usd_balance` is exported
(`connector.py:182-191`) — currently safe, fragile by design.

## 7. Verdict per bucket

| Bucket | Amount | Class | Count | Evidence |
|---|---|---|---|---|
| bug_bounty verified | 1,750.00 | **TEST-CONTAMINATED** | 3 | `test_item_3`, `integration_test_1`, `test-evidence-integration` |
| hackerone verified | 10,541.98 | **TEST/SYNTHETIC** | 14 | `synth_*` payouts + `fee_*` (fees mis-signed) |
| hackerone pending | 37,409.89 | **TEST-CONTAMINATED** | 34 | h1/h2/h3 + revenue_ledger test items, all fixtures |
| hackerone estimated | 8,197.06 | **TEST** | 12 | `case_N`, `synthetic_N` metadata |
| test_platform verified+pending | 5,910.00 | **TEST-CONTAMINATED** | 10 | `test_*`, `*_test_*`, `{"test": true}` |
| Real platform syncs | 0.00 | — | **0** | no `external_api`/`synced_cache`/`manual_input` rows |
| Manual inputs | 0.00 | — | 0 | — |
| Disputed | 0.00 | — | 0 | `_disputed_entries` is in-memory, always empty after restart |

## 8. Can figures be shown as real today? — **NO**

Until ALL of the following:

1. Every existing `ledger_entries` row is reclassified or excluded from
   "real" aggregates (they are 100% non-real today).
2. A provenance gate exists on the ledger write path (today any caller can
   mint VERIFIED_REAL via `record_event(event=PAYOUT_RECEIVED)`).
3. `detalle`/`total`/`pendiente` formulas stop mixing scopes and stop
   double-counting.
4. At least one entry exists with verifiable external evidence
   (`external_api` source or `tx_hash`/proof metadata) — currently zero.

## 9. Reversible remediation proposal (labels/filters — NO deletion)

1. **Quarantine by provenance flag, not deletion.** Add a read-side filter in
   `_all_entries()` consumers (or a `provenance` column with backfill): mark
   rows whose `source_id`/`metadata`/`description` match test patterns
   (`test`, `synthetic`, `synth_`, `final_test`, `final_verify`,
   `unification_test`, `bridge_test`, `direct_test`, `case_`, `h[123]_`,
   `fee_`, `exec_test`) **or** whose `source` ∈ {`revenue_ledger`,
   `execution_queue`} AND platform = `test_platform` as `quarantine=test`.
   Keep rows; exclude from `get_state()` sums; surface count separately as
   `quarantined_entries`.
2. **Emit full breakdown per platform** (`dashboard.py:186`):
   `{verified, pending, estimated, manual, disputed, quarantined}` — the
   fields already exist on `PlatformFinancialState`/`FinancialState`.
3. **Fix `liquidez.pendiente`**: use `state.pending_balance` only (drop the
   `wallet.pending_balance` term — same rows counted twice).
4. **Fix `abs()`**: preserve sign for `fee_deducted`/`crypto_gas_fee`/
   `exchange_fee`/`crypto_swap`/`withdrawal_*` events.
5. **Gate VERIFIED_REAL writes**: require `source` prefix in
   {`external_api`, `bank_payout:`, `sync`} OR metadata with
   `tx_hash`/`confirmation ∈ _WITHDRAWAL_VERIFIED_CONFIRMATIONS` for
   `payout_received`; route everything else to PENDING/ESTIMATED.
6. **Rename `real_balance`** in `capital_snapshot` response to
   `patrimonio_total` composition or split into
   `{verified, pending, estimated, manual}`.
7. **Persist or drop crypto snapshots**: `_SYNC_HISTORY` is memory-only —
   either persist snapshots to DB with timestamps or document that
   `total_usd` is per-process ephemeral.
8. **Currency guard**: assert single-currency per aggregate or convert via
   CoinGecko before summing.

## Evidence index

- Ledger rows: `database/catseye.db` table `ledger_entries` (97 rows, dumped
  to `/tmp/ledger_dump.txt` during audit).
- Classification: `cores/financial/truth_layer.py:55-103, 329-422`
- Aggregation: `cores/financial/dashboard.py:166-237`
- Endpoint: `api/routers/financial_truth.py:284-390`
- Wallet: `cores/ledger/__init__.py:199-228`
- Revenue evidence gate (the correct pattern the ledger path lacks):
  `cores/opportunity/revenue_ledger.py:194-275`,
  `cores/opportunity/payment_evidence.py`
- Prior framing: `docs/v6.1/CAPITAL_ANOMALY_FORENSICS.md`
