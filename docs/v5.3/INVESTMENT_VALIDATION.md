# OWNEX V5.3 — Investment Clean-State Validation (Agent C)

Scope: prove `core/investment` metrics / portfolio / allocation / risk surfaces
report **honest provenance** on a clean `OWNEX_DATA_DIR` after the V5.2
`trades_verified.jsonl` recovery, and that contaminated residuals never leak
as trusted figures. Test suite:
`tests/test_v53_clean_investment_state.py` (11 tests, all green).

Run: `pytest tests/test_v53_clean_investment_state.py tests/test_e2e_investment_paper.py -x -q`
→ **23 passed**. `ruff check` clean.

## Isolation model

Every test points `OWNEX_DATA_DIR` **and** `HOME` at `tmp_path` before any
investment object is constructed. The `HOME` override additionally blocks
`_paths.data_dir()`'s one-shot legacy migration (`~/.orion/investment`), so no
real user state can leak into a fixture. Singleton reset order:
`reset_investment_metrics()` → `reset_allocation_controller()` →
`reset_investment_manager()`.

## What was verified

### 1. Clean verified state (`trades_verified.jsonl` present)

Fixtures seed paper-format records (the exact `record_trade` schema plus the
`_recovery` block written by `scripts/rebuild_trades_verified.py`) **and** a
contaminated `trades.jsonl` claiming `EXCHANGE` provenance with absurd PnL.

Guarantees that now hold:

| Surface | Output | Verified |
|---|---|---|
| `_paths.trades_path()` | prefers `trades_verified.jsonl` over raw | ✅ |
| `_paths.trades_data_trust()` | `PAPER_ONLY_RECOVERED` / `paper_only_recovered` / `trades_verified.jsonl` | ✅ |
| `InvestmentMetrics.consolidated_metrics()` | `total_trades` counts ONLY verified records; `data_trust`, `data_provenance`, `data_source` keys present | ✅ |
| `data_provenance()` | weakest-link `DERIVED` (never inflated to `EXCHANGE` even when raw file claims it) | ✅ |
| `trade_evidence()` | every record `provenance_level == DERIVED`; `_recovery` metadata preserved | ✅ |
| Reload (`InvestmentMetrics()` fresh) | identical counts + identical trust labels from disk | ✅ |
| Appends (`record_trade_result`) | new paper trades append to `trades_verified.jsonl`; raw file untouched | ✅ |

The 4 contaminated `EXCHANGE`-claiming rows (+$4M fake PnL) contribute **zero**
records, **zero** PnL, and **zero** provenance weight — the verified file is
the single read source when present.

### 2. Contaminated fallback (only `trades.jsonl`)

Forensic-shaped input: `EXCHANGE`/`MANUAL`/undeclared-provenance records plus a
corrupt line.

| Surface | Output | Verified |
|---|---|---|
| `trades_data_trust()` | `UNTRUSTED` / `untrusted_original` / `trades.jsonl` | ✅ |
| `consolidated_metrics()` | `data_trust == "UNTRUSTED"`, `data_source == "trades.jsonl"` | ✅ |
| `data_provenance()` | `UNKNOWN` weakest link — claimed `EXCHANGE` never wins | ✅ |
| Corrupt line | skipped after prior records load (loader warns, doesn't crash) | ✅ |
| Empty state (no files) | `UNTRUSTED`, `total_trades == 0`, provenance `UNKNOWN` | ✅ |

### 3. RiskGuardian honesty

- Clean paper state → `get_risk_report()` shows strategies active/healthy,
  `paused == 0`, per-strategy `total_trades` matching verified records only.
- Contaminated state with 5 consecutive losses → guardian pauses the strategy
  (`check_all_strategies()["paused"]`, report `status == "paused"`) **while**
  `consolidated_metrics()["data_trust"]` stays `UNTRUSTED`. The guardian acts
  on the data but never upgrades its label.
- Caveat discovered: `InvestmentManager.pause_strategy()` is a no-op for
  strategies not in `_active_strategies`; `check_all_strategies` still reports
  them in `paused[]`. Tests pre-activate via `manager_state.json`.

### 4. Allocation / proposals — never real capital

- `RevenueAllocationController.allocate_payout()` → bounded breakdown,
  25% high-risk cap enforced (`get_high_risk_exposure()["within_limit"]`),
  emergency reserve carved out, events carry caller-declared `source`
  (e.g. `TEST_PAPER_PAYOUT`) — provenance is never inferred.
- `allocation_state.json` contains bookkeeping only; no `verified`/`real_capital`
  claims (asserted by blob scan).
- `cores.economy.orchestrator.propose_allocation()` →
  `status == "proposal_only_requires_human_approval"` for both funded and
  empty income; only evidence-backed `verified_income` becomes `investable`.
- `manager.get_status()` / `risk_report()` / `get_metrics()` all propagate the
  `data_trust`/`data_source` labels via `consolidated_metrics()`.

## Provenance label vocabulary (current, post-V5.2)

| Label | Meaning |
|---|---|
| `data_trust` | `PAPER_ONLY_RECOVERED` (verified paper reconstruction) or `UNTRUSTED` (raw forensic-flagged file / absent) |
| `data_provenance` | `paper_only_recovered` or `untrusted_original` |
| `data_source` | filename actually read (`trades_verified.jsonl` / `trades.jsonl`) |
| `data_provenance()["level"]` | weakest `ProvenanceLevel` across records: `EXCHANGE > API > IMPORTED > MANUAL > DERIVED > UNKNOWN` |
| `metadata.provenance_level` | per-record declaration; undeclared → `UNKNOWN` |
| `metadata.capital_class` | `PAPER` / `SIMULATED` on paper records |
| `propose_allocation.status` | `proposal_only_requires_human_approval` |

## Residual UNTRUSTED surfaces (honest gaps)

1. **`daily_snapshots.jsonl`** — loaded and counted (`snapshots_count`) with
   no provenance label of its own; a contaminated snapshot file inflates the
   count but cannot change `data_trust`. Agent A is auditing this file.
2. **`manager_state.json` / `allocation_state.json`** — functional state
   (paused flags, active strategies, capital bookkeeping) loads verbatim with
   no integrity check; a hand-edited file is honored. Not a performance-claims
   surface, but worth a signature/integrity check before real-money use.
3. **`trades.jsonl` remains on disk** when verified exists — ignored by all
   readers via `trades_path()`, but any consumer bypassing `_paths` (direct
   file reads) would see contaminated data. Grep-level guard recommended.
4. **`_load_history` aborts on first corrupt line** — records *after* a
   corrupt line are silently dropped (warning only). Fail-safe direction
   (undercount), but lossy.
5. **`RiskGuardian.get_risk_report()` has no `data_trust` field** — trust is
   only visible via `consolidated_metrics()`. Consumers reading the guardian
   report alone see metrics without the label. Recommend Agent A add
   `**_trades_data_trust()` to the report.
6. **`InvestmentMetrics` singleton caches history at construction** — files
   changed on disk after first access are not re-read (by design; tests reset).

## Blockers for real-market use

- `trades_verified.jsonl` is a **paper-only** reconstruction: `PAPER_ONLY_RECOVERED`
  is not exchange-verified performance. Real-market trust requires a new label
  tier fed by exchange/API-confirmed fills (`ProvenanceLevel.EXCHANGE`/`API`
  with `exchange` + `account_id` populated — currently always empty on paper).
- `LIVE_ORDER` capability is absent below `LIVE_TRADING_AUTHORIZED` (V5.2
  proof in `test_e2e_investment_paper.py`); allocation proposals remain
  `proposal_only` — human approval gate is the only path to real capital.
- Residual stores (snapshots, manager/allocation state) need integrity
  verification before they can back financial decisions.
- `trades.jsonl` should be quarantined/archived once the verified file is
  accepted, to remove the bypass-read risk entirely.

## Files

- Created: `tests/test_v53_clean_investment_state.py` (11 tests)
- Created: `docs/v5.3/INVESTMENT_VALIDATION.md` (this file)
- No source files modified. No commits.
