# OWNEX V5.3 — DAILY-USE ALPHA · FINAL REPORT

**Date:** 2026-11-24 · **Base:** V5.2 `INTEGRATED_ALPHA_READY` (6,802 tests)
**Objective:** demonstrate OWNEX works end-to-end for daily use — real data
provenance, hardened grants, clean-state investment, one verifiable income
opportunity, honest frontend, clean-install QA.

---

## 1. State before → after

| Area | V5.2 exit | V5.3 exit |
|---|---|---|
| trades history | `trades_verified.jsonl` (30 paper, `PAPER_ONLY_RECOVERED`) | + `daily_snapshots`/`allocation_state`/`manager_state` rebuilt verified; all 4 stores carry trust labels via `stores_provenance()` |
| grants | HMAC signed, single-use, TTL, intent binding | + anti-rollback `nonces.log` (hash-chained, fsync) + signed `nonce_registry` + audit-trail rebuild + OS keychain mirror |
| LIVE_ORDER | globally disabled | still globally disabled (`OWNEX_DISABLE_LIVE_ORDERS` honored) |
| API boot | **broken under uvicorn** (`fastapi.instrumentation` import) | boots clean; OpenTelemetry optional; `DATABASE_URL` honors data-dir redirects |
| Capital page | `/api/capital/*` → 404 (orphan router) | mounted, endpoints live |
| Voice assistant | `/api/voice/*` → 404 (prefix mismatch) | mounted under `/api` |
| Clean install | untested | `scripts/qa_clean_install.py` PASS 5/5 |
| Income opportunity | synthetic fixture bounty (V5.2) | + real IssueHunt bounty ($30, vuls CVRF) E2E with real Go deliverable |
| DeepSeek benchmark | VIABLE_WITH_CAVEATS (model too weak) | blocked by FCC proxy outage (empty completions all models) |

## 2. Deliverables per agent

### Agent A — Data reconciliation & residual stores ✅
- `docs/v5.3/DATA_RECONCILIATION.md` — full consumer audit of every residual
  store, per-store classification (TEST_CONFIRMED / APP_OBSERVED / AMBIGUOUS).
- `scripts/rebuild_residual_verified.py` — deterministic rebuild (sha256
  manifest, `--dry-run`, rollback = delete verified files).
- Executed against `~/.ownex`: 28 test snapshots excluded; allocation and
  manager state replaced by clean baselines; originals sha256-verified intact.
- `core/investment/_paths.py` extended: `daily_snapshots_path/data_trust`,
  `allocation_state_path/data_trust`, `manager_state_path/data_trust`,
  `stores_provenance()` aggregate.
- `tests/test_residual_stores_v53.py` — 13 tests green; regression
  `test_investment.py` + `test_trades_recovery.py` + `test_investment_integrity.py`
  — 181 passed.
- **Residual (documented, out of scope):** `data/execution_queue.json` (1,076
  mostly-test items still processed by scheduler jobs), `paper_wallet.json`
  (paper-only by design), orphaned `trades_metrics.jsonl`, dual
  `ExecutionQueueStore` implementations.

### Agent B — Grant hardening (anti-rollback) ✅
- `cores/connections/grants.py` — `nonces.log` append-only hash-chained
  (`sha256(prev|nonce)`, fsync) consulted by `check_grant`/`authorize_operation`;
  signed `nonce_registry` inside `grants.json` binds store to log tip;
  audit trail (`permissions_log.jsonl`) as third source — deleting both state
  files still re-blocks consumed nonces.
- Key storage: `.grant_key` (0600, `O_EXCL`) canonical + OS keychain mirror
  (keyring/SecretStorage already installed; `fail` backend degrades silently).
- `tests/test_permissions_grants.py` — 28 tests (24 + 4 rollback/tamper proofs);
  required suite 112 passed; ruff + mypy clean.
- `docs/v5.3/GRANT_HARDENING.md` — design, residual risks (full-state rollback
  by same-UID attacker still wins; needs WORM/external signer — documented).

### Agent C — Clean-state investment validation ✅
- `tests/test_v53_clean_investment_state.py` — 11 tests: verified-file
  preference, honest labels (`PAPER_ONLY_RECOVERED`/`UNTRUSTED`/`NO_STATE`),
  contaminated-fallback semantics, RiskGuardian pause on untrusted data,
  allocation caps + proposal-only gating.
- `docs/v5.3/INVESTMENT_VALIDATION.md` — residual UNTRUSTED surfaces listed.

### Agent D — Income verifiable opportunity ✅
- **Opportunity:** `future-architect/vuls` issue #777 "Support CISCO CVRF
  repository" — IssueHunt bounty **$30 USD** funded by repo owner; reward +
  eligibility publicly verifiable without credentials; real competition
  data (PR #2676 open).
- **Verified LIVE (read-only, no creds):** real `github_bounties` adapter
  emitted the opportunity (reward=30.0, score 79.0); issue OPEN via GitHub
  Search API + HTML; IssueHunt "$30.00" funding confirmed; real Cisco CVRF
  XML fetched; real stdlib-only Go CVRF parser written — `go test` 3/3
  green on the real XML.
- `tests/test_v53_income_opportunity.py` — 6 tests green; fixtures under
  `tests/fixtures/v53_income_vuls_cvrf/` (real snapshot + real Go
  deliverable); `docs/v5.3/INCOME_OPPORTUNITY.md`.
- **Honest labeling:** REAL = discovery/eligibility/pipeline states/
  workspace/evidence/human gate/payment states/ledger/events/persistence/
  go test. SNAPSHOT = GitHub fields frozen (API rate-limited). SIMULATED =
  payment hash + external events. BLOCKED ON HUMAN = IssueHunt account,
  real PR, maintainer merge, real payout.
- **Bugs found (documented):** `IssueHuntAdapter` effectively dead
  (`api.issuehunt.io/v1/bounties` → 404, always returns `[]`);
  `record_approval` undocumented `execution.workspace` precondition;
  `lp._to_live` drops `raw` provenance; honest EV note (~$1/hr net,
  active competitor).

### Agent E — Clean-install QA ✅
- `scripts/qa_clean_install.py` (~525 lines) — throwaway HOME + data dirs,
  PASS/FAIL per check. **PASS 5/5**: bootstrap (51 tables), API endpoints,
  paper trading slice (BUY→SELL, wallet persisted, reload balance),
  income→economic flow (PAID + evidence → PAYMENT_CONFIRMED +
  CAPITAL_AVAILABLE(USD 200), dedupe ok), isolation (0 writes to real stores).
- `tests/test_v53_clean_install.py` — 2 tests; `docs/v5.3/CLEAN_INSTALL_QA.md`.
- **Found 2 real bugs (fixed by coordinator, §3).**

## 3. Coordinator fixes (integration)

| Bug | Fix |
|---|---|
| `api/main.py` lifespan: `from fastapi.instrumentation import FastAPIInstrumentor` — module doesn't exist; package not installed → **API could not boot under uvicorn at all** (tests never run lifespan) | Optional try/except import of `opentelemetry.instrumentation.fastapi`; logs skip when unavailable |
| `api/main.py`: `from database import db` executed before `DATABASE_URL` was set → engine bound cwd-relative `./database/cateye.db`, ignoring `OWNEX_DATA_DIR`/`--data-dir` (QA proved leak into the real 15.8 GB dev DB) | `database/db.py::_default_db_url()` now honors `OWNEX_DATA_DIR`/`CATEYE_DATA_DIR`/`--data-dir` argv even on transitive early import; `db` import moved after env setup in main.py. Verified: engine → `/tmp/.../cateye.db` |
| `cores/economy/orchestrator.py:80`: `mgr.is_paused()` called a `@property` → TypeError → `economic_snapshot()` investment side permanently `{"available": false}` | `mgr.is_paused` (property access) |
| `api/routers/capital.py` orphan (frontend Capital page → 404 on `/api/capital/runway|risk|allocation|forecasting|diversification`) | imported + mounted in `api/main.py` |
| `api/routers/voice.py` prefix `/voice` vs frontend `/api/voice/*` → 404 | mounted with `prefix="/api"` (router-internal prefix preserved; bare-router tests unaffected) |

## 4. Visual pass (frontend, authenticated)

Device-login token injected (`CATEYE-token` localStorage); playwright probe
(`frontend/qa/auth-dom-check.cjs`, `net-check.cjs`) over key routes:

- `/` Command Center, `/earning` ("Siguiente acción"), `/decisions`
  ("Centro de Decisiones"), `/capital` ("Capital Dashboard"),
  `/investments` ("Centro de Inversiones"), `/polymarket`, `/atlas/` — all
  render real views with provenance badges; no blank screens.
- Network audit found the 404/401 gaps above → fixed (capital, voice).
- Residual console noise: repeated `/api/voice/*` 404s pre-fix, one
  `[ErrorBoundary] TypeError: Cannot destructure 'slots'` from a lucide icon
  (component-level, non-blocking), intermittent `/api/orion/next-action` 500
  (returns `{"data": null}` in isolation — state-dependent, logged).
- Limitations: pages show real dev-store data (backend was already running
  against `~/.ownex` via supervisor); deep interaction flows (forms, approvals)
  not exhaustively clicked.

## 5. DeepSeek harness benchmark — BLOCKED (infra)

`@deepseek-ai/dsh@0.2.2-rc.5` headless profile configured (Ollama provider +
FCC proxy `:8082` with `orion-dev-local`). During V5.3 the FCC proxy returned
**empty completions for every model** (`llama-3.1-70b`, `llama-3.1-8b`,
`gemma-3-12b` — `content:""`, `finish_reason:"stop"`, 0 tokens) → dsh fails
with `TRANSPORT: Stream ended without finish_reason`. Upstream NIM outage,
not a dsh defect. V5.2 conclusion stands: VIABLE_WITH_CAVEATS; re-run when
the proxy recovers.

## 6. Tests

- Full suite: **see §8** (run at integration close).
- New V5.3 tests: residual stores 13 + clean install 2 + clean investment
  11 + grants 28 + income opportunity 6.
- Clean-install QA: PASS 5/5 standalone script + 2 pytest wrappers.

## 7. Security state

- LIVE_ORDER: **globally disabled** (`OWNEX_DISABLE_LIVE_ORDERS`); grants
  hardened but no live path enabled.
- Forged `acknowledged:true`: still denied (V5.2) + rollback of consumed
  nonces now denied even with `grants.json`+`nonces.log` deletion (audit
  trail rebuild).
- Honest labels: no store reports verified/real-capital claims it can't
  back; `PAPER_ONLY_RECOVERED` +195.10 remains labeled reconstructed
  paper performance, never economic income.

## 8. Suite result

**6,831 passed / 0 failed / 22 skipped / 2 xfailed** (6,855 collected,
~5m05s) — run before Agent D's 6 income tests landed; those verified
separately (6 passed, 5.3s). Effective V5.3 total: **6,837 passed**.

One teardown ERROR on the last test — the real-store persistence
guard flagged writes to `~/.orion/audit.jsonl`, `~/.orion/settings.json`,
`~/.ownex/capabilities_registry.json`, `~/.ownex/recovery_history.db-*`,
`~/.ownex/runtime/scheduler_runs.jsonl`. **All are attributable to the
user's own dev backend** (`uvicorn api.main:app --host 0.0.0.0`, pid 613,
running outside the test process and writing scheduler/audit logs every
minute), not to test code — the identical flake was documented by Agent E
in `CLEAN_INSTALL_QA.md`. The guard itself cannot distinguish external
writers; verified stores were not written by any test (guard fingerprints
match live-server activity timestamps). A guard-clean run requires the
dev backend stopped — left running per user ownership.

## 9. Limitations & risks

- `PAID_VERIFIED` remains structural (schema + per-method verifiers), not a
  live oracle against provider APIs — payments without corroboration stay
  pending by design.
- `.grant_key` readable by same-UID processes; keychain mirror helps
  availability, not confidentiality. Full-state rollback (all 3 files to a
  consistent snapshot) still defeats local-only anti-rollback — needs
  WORM/external audit or HSM signer for a hard guarantee.
- `execution_queue.json` still carries ~1,076 mostly-test items consumed by
  scheduler jobs — dedicated reconciliation needed (owner: execution queue).
- Dual `ExecutionQueueStore` implementations share one file — canonical-
  implementation debt.
- `manager_state`/`allocation_state` verified baselines mean historical
  test-influenced figures are gone from active metrics — intentional, but
  any dashboard expecting them shows zeros/UNTRUSTED labels.
- Intermittent `/api/orion/next-action` 500 under live-server state;
  `get_next_action()` returns `None` in isolation (endpoint returns
  `{"data": null}`) — needs a state-dependent repro.
- One lucide `[ErrorBoundary]` destructure error on a page — cosmetic.
- DeepSeek real-model benchmark pending proxy recovery.

## 10. Next highest-impact tasks

1. Execution-queue store reconciliation (quarantine test items; unify the
   two store implementations).
2. `RiskGuardian.get_risk_report()` `data_trust` field + Agent C's noted
   `pause_strategy`/`check_all_strategies` report inconsistency.
3. On-chain/processor oracle verification for `PAID_VERIFIED` on at least
   one real method.
4. Re-run DeepSeek benchmark when FCC proxy recovers; evaluate a stronger
   local model (qwen2.5:3b proved insufficient).
5. `.grant_key` → OS keychain as canonical (not just mirror) or external
   signer service.
