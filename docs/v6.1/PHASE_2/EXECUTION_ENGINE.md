# V6.1 Phase-2 — Lane A: EXECUTION ENGINE

**Owner:** Lane A (cores/direct_work_engine/**) · **Date:** 2026-11-26
**Mandate:** turn WorkBank `ready_to_deliver` items into fully prepared,
reviewable, restart-safe execution packages. No auto-advance past human gates.

---

## 1. What already existed (audit, not rebuilt)

| Component | File | Role |
|---|---|---|
| `WorkBank` / `WorkItem` | `cores/direct_work_engine/workbank.py` | Accumulator of prepared jobs; `ready_to_deliver` flag + `status` |
| `DirectWorkExecutionEngine` | `cores/direct_work_engine/execution.py` | Executor dispatch (CoderAgent/Browser/Desktop/platform/generic) — runtime execution, not packaging |
| `plan_execution` | `cores/direct_work_engine/execution_planner.py` | Canonical opportunity→plan (roadmap Prepare→Execute→QC→Deliver, EV, human hours) |
| `PaymentPipelineStore` | `cores/direct_work_engine/payment_pipeline.py` | Canonical 10-state pipeline + WorkBank/ExecutionQueue/Revenue sync (note: file has duplicated trailing blocks — pre-existing tech debt, untouched) |
| Delivery endpoints | `api/routers/direct_work.py:541-612` | Human-driven `deliver/prepare` (AssistedExecutor → disk package), `deliver/approve`, `auto-submit` — **owned by another lane, NOT modified** |
| Execution mirror | `core/execution_queue/mirror.py` | WorkBank→ExecutionQueue state mirror (qualified→ready→queued→submitted) |

**Gap found:** `ready_to_deliver` items had *no persisted, reviewable
execution package* — the only packaging path was the manual
`POST /workbank/{id}/deliver/prepare` (AssistedExecutor, file artifacts),
which produces files but no opportunity validation, no evidence checklist,
and no honest state machine of its own. Packages were also not idempotent
or restart-safe as structured data.

## 2. What was added

### New module: `cores/direct_work_engine/execution_package.py`

**`ExecutionPackageStore`** — persisted at `OWNEX_DATA_DIR/execution_packages.json`
(dev fallback `./data/`, same resolution rule as `WorkBank._default_store_path`).

Per item it stores: `item_id`, `state`, `package` (full content),
`content_hash` (sha256 over stable content), `history` (append-only events
with actor + evidence), `created_at`, `updated_at`.

**Package content** (`build_package(item)`):

- `opportunity_validation` — every field the mandate requires:
  `source_url`, `platform`, `scope` (description), `reward{amount,currency,status}`,
  `eligibility`, `argentina_compat`, `account_credentials{access_status,requirement}`,
  `difficulty`, `barrier_score`, `tools`, `dependencies`,
  `evidence_required`, `success_criteria`, `risks`,
  `submission_method`, `payout_status`, `payout_method_reported`.
  **Honesty rule:** anything not reported by the WorkItem is the literal
  string `"UNKNOWN"`. Derived fields are labeled as derived
  (`reward.status="reported"`, `argentina_compat="remote_reported"` /
  `"reported_compatible"` / `"reported_other_country"`).
- `execution_plan` — delegates to canonical `execution_planner.plan_execution`
  (roadmap, human minutes, automation %, EV/h). No duplicated planning logic.
- `evidence_checklist` — every check starts `pending`; `submission_confirmation`
  and `payout_evidence` are always appended. Nothing self-marks complete.
- `human_gates` — `["human_approved", "submitted"]`.

**State machine** (enforced in `ExecutionPackageStore.transition`):

```
execution_prepared → human_approved → submitted → awarded → paid_verified
                   ↘ rejected / blocked   (non-terminal states only)
```

- `human_approved` and `submitted` **require `actor="human"`** → `PermissionError` otherwise.
- `paid_verified` **requires non-empty `evidence`** → award ≠ payment ≠ verified payout.
- Invalid jumps (`execution_prepared → submitted`, skipping gates) → `ValueError`.
- Terminal states (`paid_verified`, `rejected`, `blocked`) accept no transitions.

**Idempotency / restart-safety:**

- Same item content → same `content_hash` → `upsert` is a no-op for
  state/history (single `execution_prepared` event, proven by test).
- Content change on a non-terminal record → state resets to
  `execution_prepared` + `content_changed_reset` history event (old approvals
  do not carry over to new content). Terminal records keep their state.
- Store reloads from JSON on construction → survives restarts.

### Wiring (minimum intervention)

- `workbank.daily_cycle()` now calls `build_all_ready(bank=self)` after the
  ExecutionQueue mirror — best-effort, wrapped in try/except, result exposed
  as `summary["execution_packages"] = {built, refreshed, errors, item_ids}`.
  Every `ready_to_deliver` item gets/refreshes its package automatically each
  cycle; nothing outside `cores/direct_work_engine/` was touched.

### API surface (module-level functions, for router integration by owner lane)

```python
build_execution_package(item, store=None) -> dict
build_package_for_item_id(item_id, bank=None, store=None) -> dict | None
build_all_ready(bank=None, store=None) -> {"built","refreshed","errors","item_ids"}
get_package_store(store_path=None) -> ExecutionPackageStore
store.get(item_id) / store.list_all()
store.transition(item_id, target, actor=..., evidence=None)
```

## 3. Evidence

- `tests/test_v61_execution_package.py` — **12 tests, all green**:
  package content, UNKNOWN honesty, Argentina/access derivation,
  idempotent upsert, restart persistence, content-change reset,
  full honest chain, human-gate `PermissionError`, invalid-transition
  `ValueError`, `paid_verified` evidence requirement, `build_all_ready`
  ready-only filtering, `daily_cycle` summary hook.
- Regression: `test_workbank.py + test_payment_pipeline.py +
  test_execution_planner.py + test_direct_work_api.py` → **94 passed**.
- `ruff check` on touched files → clean.
- **Real-data smoke:** `build_all_ready` over the live
  `~/.ownex/workbank.json` (42 `ready_to_deliver` items) → **42 packages
  built, 0 errors**, state `execution_prepared`, persisted to
  `OWNEX_DATA_DIR/execution_packages.json`.

## 4. REAL vs STUB

- **REAL:** package generation, validation field extraction, UNKNOWN
  honesty, state machine enforcement, human gates, evidence requirement,
  JSON persistence, idempotent upsert, restart reload, daily_cycle hook,
  real-data run over 42 live items.
- **STUB / not done (by design or ownership):**
  - `difficulty`, `dependencies`, `payout_status`, `eligibility`,
    `argentina_compat` are `UNKNOWN` for essentially all current items —
    the WorkBank items genuinely don't carry that data. No field was
    invented to fill the gap.
  - `tools` is a minimal derived hint (`submission via platform UI`),
    not a per-opportunity tool analysis.
  - `execution_plan` reuses `plan_execution` whose `success_probability`
    is a documented conservative heuristic, not measured acceptance.
  - No HTTP endpoint exposes packages yet (see §5).
  - Packages do not yet feed `core/execution_queue` or
    `payment_pipeline` states — separate lanes own those stores.

## 5. Contract for other lanes (documented, not implemented)

Suggested endpoints for the router owner (`api/routers/direct_work.py`):

| Endpoint | Behavior |
|---|---|
| `GET /workbank/{id}/execution-package` | `store.get(item_id)` → record (`state`, `package`, `history`) or 404 |
| `POST /workbank/{id}/execution-package/rebuild` | `build_package_for_item_id(item_id)` → refreshed package |
| `GET /execution-packages` | `store.list_all()` summary (state counts, ready for review) |
| `POST /execution-packages/{id}/transition` | body `{target, actor, evidence?}` → `store.transition`; human gates must pass `actor:"human"` from an authenticated human session — **the router MUST bind actor to the authenticated principal, never to request body alone** |

State mapping note: package `submitted` ≈ existing `mirror_workbank_approved`
→ ExecutionQueue `submitted`; package `paid_verified` should only be reached
via `mirror_payment_result`-style verified payout evidence, aligning with
`payment_pipeline` `VERIFICATION→PAID`.

## 6. Live-opportunities adapter + first 3 real packages (follow-up)

Lane E proved the WorkBank GitHub cohort is bounty-farm dominated; the real
open pool is `data/live_opportunities.json` (1,086 items). Added
`adapt_live_opportunity()` + `build_live_package()` / `build_live_packages()`
in `execution_package.py` — maps ONLY fields the record reports
(top-level + `raw.eligibility` when present); everything else stays UNKNOWN.

New honest mappings: `raw.eligibility.argentina_compatible` →
`argentina_compat=reported_compatible|reported_incompatible`;
`requires_account` → `access_status`; `payment_method` →
`payout_method_reported`; `blockers` → verbatim `reported_blocker:*` risks;
`tags` → `reported_tags`; `## Deliverables` spec section → `spec:*`
deliverables (verbatim, cap 8). `access_status=UNKNOWN` now yields risk
`access_unverified` (was misleadingly `access_not_configured`).

### The 3 packages built (persisted `~/.ownex/execution_packages.json`, state `execution_prepared` — no human gate crossed)

| Slot | Package ID | Reward | Why chosen |
|---|---|---|---|
| A HIGH | `makefun_tiny-chess-01` | $500 USD | "Strongest chess engine in 4 KB of Python" — concrete, completable spec (8-engine gauntlet, Elo vs sunfish baseline), ARGENTINA_VERIFIED rail (USDC on-chain per Lane B), `requires_account=yes` only blocker. Skipped `token-radar-01` ($1,325): heavier 12h dashboard+repo deliverable, AI-judge ranked — chess is a cleaner first win. |
| B MID | `gh_algora_6533249984` | $100 USD | All 6 open Algora items are math-conjecture bounties (no engineering-flavored ones exist). Erdős 708 chosen over disjoint-cosets ($200): clearest spec ("Exact target and reward" section) AND best payout provenance — cites the original Erdős $100/1000-rupee prize + Combinatorics Foundation discretionary route (Stripe Connect Express → AR OK per Lane B). Honest caveat: research-grade difficulty, `raw` absent → eligibility/geo/access all UNKNOWN. |
| C SMALL/FAST | `taskmarket_TSK-FTHA9464` | $6 shared (first 30, ~$0.20-0.60 each) | Simplest completable item in pool: write ≤2,000-char plain-text 5-line yacht spec, no attachments/code. Agent-native USDC (OUSD) rail, `argentina_compatible=yes`, requires verified agent owner (one-time). Fastest path to a completed operational journey. |

Field completeness: makefun/taskmarket items carry `raw.eligibility`
(geo, payment method, account flags) → those fields are populated;
`difficulty`, `dependencies`, `payout_status` remain UNKNOWN everywhere
(not reported). Algora items have no `raw` → eligibility/geo/access all
UNKNOWN (correct — Algora payout rail is Stripe Connect Express per Lane B
but the record itself doesn't say so).

Cross-ref: `TOP_OPPORTUNITIES.md` §Lane-A-addendum.

## 7. Limitations / blockers (not code)

- 38 of 42 live items carry `status="unpaid_evidence"` (access_requirement
  notes "bounty auto-publicada sin escrow verificable") — packages surface
  this honestly in `risks`/`payout_status=UNKNOWN`, but real payout
  verification needs external evidence no code can fabricate.
- `github` platform items are mostly mirrored third-party bounties (e.g.
  gofrantic mirrors); `scope` preserves the real description so a human
  reviewer sees the true source — platform-level mislabeling is upstream
  (discovery lane), not fixed here.
- Argentina payout compatibility remains `UNKNOWN` for all items: zero
  sources are ARGENTINA_VERIFIED (SOURCE_VERIFICATION.md). This is a data
  blocker, not a code gap.
- `payment_pipeline.py` contains duplicated definitions (pre-existing);
  left untouched — flagged for its owner lane.
