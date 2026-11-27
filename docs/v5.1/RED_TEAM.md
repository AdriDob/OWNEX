# OWNEX V5.1 — Independent Red Team / QA Report (Agent F)

Scope: uncommitted V5.1 changes — test isolation (conftest), economic circuit
(revenue_ledger / orchestrator / payment_trail / live_pipeline), LIVE_ORDER
gating (executor + adapters + permissions), paper executor fix, frontend
contracts. Method: isolated env (`OWNEX_DATA_DIR`→tmp), offline, mocked feeds,
hash-snapshot forensics of real stores before/after runs.

**Important context:** fixes for the findings below were applied to the
working tree *during* this review (by the fixer agent). Each finding was
VERIFIED against the pre-fix code, then re-verified post-fix. Current state
is summarized per finding; residual risks are listed at the end.
Repro/regression tests: `tests/test_redteam_v51.py` — **15/15 pass** against
the fixed tree (they now assert the hardened behavior).

---

## Findings (all VERIFIED against pre-fix code; status = post-fix)

| # | Severity | Finding | Pre-fix evidence | Post-fix status |
|---|----------|---------|------------------|-----------------|
| F1 | CRITICAL | **Test isolation leak via `get_config()` singleton.** `get_config()` (cores/env/config.py:178) is created during collection, BEFORE `_isolated_ownex_data_dir` runs → `data_dir` froze to `~/.local/share/OWNEX`. All `cores.connections.*` stores + `job_tracker`/`user_profile` resolved to REAL user state; the guard never watched that root. | Probe: `get_config().data_dir` = `/home/adriel/.local/share/OWNEX` while `OWNEX_DATA_DIR=/tmp/pytest-…`. **Live proof:** `permissions.reset_state_for_tests()` inside pytest DELETED the real `~/.local/share/OWNEX/connections/permissions_log.jsonl` (audit log lost — disclosed). | **FIXED** — conftest `_isolated_ownex_data_dir` now resets `_env_config._CONFIG_INSTANCE = None` after setting env. Verified: `permissions._state_path()` now resolves under session tmp. |
| F2 | CRITICAL | **Guard blind spots.** `_guard_real_stores_untouched` watched only `~/.ownex`+`~/.orion` subdirs `{investment,trading,connections,economy}` — missed `~/.local/share/OWNEX`, `~/.ownex` ROOT files (`execution_queue.json`, `payment_trails.json`, `live_opportunities.json`), `~/.ownex/database/`, repo `data/`; detection-only at teardown; missed create-then-delete and collection-time writes. | conftest.py:106 (old); store paths resolve to root files (models.py:98-100). | **FIXED (mostly)** — guard now roots `~/.ownex`, `~/.orion`, `~/.local/share/OWNEX`, `<repo>/data`, all files recursively (skip: targets/backups/database/evidence_vault/__pycache__), sha256 or size+mtime fingerprint. Residuals below. |
| F3 | HIGH | **Evidence bypass → verified income.** `record_amount("paid")` accepted ANY truthy evidence (`"trust me"`); `update_payload` injection with `evidence:"yes"` counted; `POST /live/{key}/status {"status":"paid","evidence":{"x":1}}` promoted the ADVERTISED reward into `paid` → `verified_income` → `capital_available` → CAPITAL_AVAILABLE event. | revenue_ledger.py:181; live_pipeline.py:1974-86 (advertised fallback into paid bucket). Repro passed pre-fix. | **FIXED** — `VERIFIED_EVIDENCE_KEYS` + `has_verified_evidence()` (revenue_ledger.py:65-92): paid requires a dict with a recognized key (tx/hash/receipt/url/payout_id/…); summary re-checks at read time; `record_external_status` advertised fallback now goes to `pending`, never `paid`. Residual: fabricated-but-shaped evidence (`{"receipt":"fake"}`) still counts — no oracle fetch (see Residuals). |
| F4 | HIGH | **Trail↔ledger dedupe defeated by id conventions.** Dedupe keyed on `(item_id, currency)`; live_pipeline writes `live:{key}` while trails use bare ids → same payout double-counted (180 vs 90). | orchestrator.py:109-122; live_pipeline.py:1981. Repro: `TestCrossSystemDedupeGap` → USD 180 pre-fix. | **FIXED** — `_norm_payout_id()` strips `live:` prefix on both sides (orchestrator.py:87-94, 126-131). Repro now asserts 90. |
| F5 | MEDIUM | **Paper executor minted money on bad prices.** `fill_price`/`quantity` sign never validated: price=0 → free base; price<0 → `debit(negative)` increased balances; qty<0 same; feed exceptions silently fell back to $100; `_wallet.save()` failure left order FILLED in memory + raised. | executor.py:443-483, 514-520; virtual_wallet.py:128-135. Repro passed pre-fix. | **FIXED** — `quantity <= 0` and `fill_price <= 0` rejected before mutation (executor.py:458-459, 475-479); feed errors propagate (no silent $100); save failure deep-copies wallet snapshot, restores, marks REJECTED (executor.py:425-441). |
| F6 | MEDIUM | *(folded into F5)* wallet-save inconsistency. | executor.py:430-433. | FIXED — see F5. |
| F7 | MEDIUM | **permissions.json tampering.** Hand-edited `{"mode":"LIVE_TRADING_AUTHORIZED"}` granted LIVE_ORDER with zero audit; `acknowledged` never re-checked; no expiry. | permissions.py:209-218, 305-323 (old). Repro with pinned paths. | **PARTIALLY FIXED** — `get_mode` now degrades unacknowledged LIVE → CONFIRMATION_REQUIRED (permissions.py:210-235). Residual: `acknowledged:true` forgery still grants (asserted in test as documented residual); no integrity signature/TTL — inherent to file-based state. |
| F8 | MEDIUM | **`revenue_ledger` singleton froze store path at import** → writes via `record_amount()`/discovery API/`_income_side` could land on `~/.ownex/execution_queue.json` (root, unwatched) or repo `data/` depending on collection order. | Subprocess probe: `import api.main` then `revenue_ledger` → `_store._path` = `/home/adriel/.ownex/execution_queue.json`. | **FIXED** — `_LazyRevenueLedger` proxy defers construction to first use (revenue_ledger.py:283-303). |
| F9 | LOW | **`RevenueLedger.add` clobbered existing items** — replayed add wiped `finance` history. | models.py:122-129. Repro: paid $100 → re-add → verified {}. | **FIXED** — `add()` returns existing item unchanged (revenue_ledger.py:122-131). |
| F10 | LOW | **`get_financial_summary` reads only `latest` per bucket** — historical paid entries invisible; second paid on same item overwrites (cumulative payouts undercount). | revenue_ledger.py:266 (unchanged). | **OPEN** — documented "latest wins" semantics; acceptable if intended, but `finance.entries` history is write-only. |
| F11 | LOW | **`trail.mark()` bypasses `PaymentTransitionRule.enforce`** — `mark()` checks only paid/withdrawn requirements; e.g. `mark(VERIFICATION)` skips the ALLOWED matrix (blast radius limited: `record_payment` still requires OWED). | payment_trail.py:160-163, 329-339 (unchanged). | **OPEN** — low risk. |
| F12 | LOW | **`publish_capital_event` idempotency key embedded amount** → capital decrease emitted CAPITAL_AVAILABLE for smaller figure; A→B→A suppressed. | orchestrator.py (old ~190). | **FIXED** — dedupe now compares latest CAPITAL_AVAILABLE per currency (orchestrator.py:190-215). |

## What I could NOT break (verified, pre- and post-fix)

- **Evidence-free `paid` via `record_amount`** — refused; invalid buckets /
  negative amounts rejected.
- **PaymentTrail replay** — `record_payment` only from OWED, verify requires
  VERIFICATION + exact hash, PAID requires verified+hash+timestamp; event
  store failure cannot roll back a persisted transition
  (`_apply_with_persist` snapshot+revert).
- **LIVE_ORDER gate coverage** — RealExecutor.execute_order,
  freqtrade(dry_run=False), hummingbot, sports_betting, ccxt/forex/futures/
  global_arbitrage/polymarket adapters, crypto_trader._live_execute — all
  fail-closed. TRADING_MODE=real + copy trading still hits the jupiter gate
  inside execute_order; direct RealExecutor construction is gated too.
- **Permission ladder via API** — non-contiguous jumps rejected,
  LIVE requires acknowledge_risk, corrupt modes → DISCONNECTED,
  FUNDS_TRANSFER/WITHDRAW never grantable.
- **Capital double-publish** — deduped; unchanged amount does not re-emit.
- **BUG-1 fee-in-affordability** — buy checks notional+fee upfront; sell
  math verified for fee_pct ≤ 1 (validator caps at 1).
- **Frontend contracts** — every DecisionsCenter/Capital.vue call maps to a
  real endpoint (verified against api/routers/*); ROOT_MOUNTED_PREFIXES,
  vite `/decision/` proxy, spa_fallback guard consistent.
- **Suite honesty** — hash-snapshot before/after combined run (watched dirs
  + all of `~/.local/share/OWNEX`) showed **zero writes** post-fix.

## Residual risks (post-fix, honest list)

1. **Evidence is shaped, not verified.** `{"receipt": "fake", "url": "x"}`
   still mints verified income — there is no oracle that fetches/validates
   the receipt or tx. Closing this needs an evidence-verification layer
   (on-chain lookup, platform API check) — out of scope for a truthy fix.
   (`record_amount` accepts it; verified empirically post-fix.)
2. **Guard residuals:** collection-time writes happen BEFORE the session
   snapshot (baked into baseline); files created+deleted within the session
   are invisible; directory-only changes untracked; snapshot/teardown still
   detects-but-doesn't-prevent.
3. **`acknowledged:true` file forgery** still grants LIVE_ORDER (F7) —
   requires deliberate local tampering; no signature/TTL exists.
4. **`latest`-only financial summary** (F10) and **`mark()` transition
   bypass** (F11) remain open LOW items.
5. **`_LazyRevenueLedger` proxy** — works, but `isinstance`/`vars()`-style
   introspection on the singleton now hits the proxy; monkeypatching
   `_store` still delegates correctly (verified by suite).

## Verdict

**Pre-fix: V5.1 criteria were NOT honestly met** — isolation was leaky
(F1/F2/F8), the core economic invariant was bypassable (F3/F4), and the paper
executor had money-minting edge cases (F5).

**Post-fix (current tree): substantially met.** All CRITICAL/HIGH findings
are closed with regression tests; the LIVE_ORDER gating was already strong
and remains so. Remaining items are honest residuals (self-asserted evidence
shape, guard timing edge cases, file-tamper acknowledged forgery) that should
be tracked as known limitations rather than blockers — with the caveat that
"verified income" currently means "caller supplied a recognized evidence
key", not "evidence was validated".
