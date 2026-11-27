# OWNEX V6.1 — Phase-1 Audit: Revenue Journey (READ-ONLY)

**Auditor:** REVENUE-JOURNEY subagent · **Date:** 2026-11-26 · **Scope:** strictly read-only; no source files modified.
**Live metrics under audit:** 0 opportunities / 0 executions / 0 income.

Intended journey audited:

```
Discovery → Eligibility → LiveStore/Opportunity → WorkBank → Guided Execution
→ Evidence → Human Approval → Submission → Awarded → Payment Verification
→ Withdrawal Verification → RevenueLedger → EconomicEvent → Capital
```

Legend: **IMPLEMENTED** (code exists and is wired) · **HAS_DATA** (real persisted state) · **EMPTY** (store absent/zero real entries) · **BROKEN** (code exists but cannot produce flow / contradicts itself).

---

## Stage-by-stage findings

### 1. Discovery — IMPLEMENTED + HAS_DATA (stale ~2 days, scheduler dead)

Two parallel discovery tracks exist:

- **Live opportunity pipeline (canonical for this journey):** `cores/opportunity/live_pipeline.py`
  - `run_live_scan()` (live_pipeline.py:349) fetches via adapter fetchers; `scheduled_live_scan()` (live_pipeline.py:1231) is registered as scheduler job `live_pipeline_scan` every 6h (`core/scheduler/jobs.py:761-771`).
  - Store: **JSON file** `data/live_opportunities.json` via `LiveStore` (live_pipeline.py:116-241). Not a DB table — `data/catseye.db` has **zero tables** (verified via sqlite3).
  - **Real state:** 1,086 items. Platforms: bugcrowd 296, hackerone 220, agentics 142, algora 82, intigriti 72, makefun 58, yeswehack 52, polar 48, taskmarket 33, issuehunt 29, github_sponsors 20, superteam 18, + 7 more.
  - Timestamps: `fetched_at` 2026-11-10T15:15 → 2026-11-24T03:13; `last_seen_at` max 2026-11-24T03:27. File mtime Nov 24 03:34. **Nothing discovered in the last ~2.5 days.**
- **Per-scan discovery snapshots:** `data/opportunity_discovery/discovery_*.json` — 85 files, last `discovery_20261110_143927.json` (Nov 10). All identical 22–48 KB payloads = likely fixture/seed scans, not live fetches.
- **Forge adapters** (`core/opportunity/engine.py`, adapters in `core/opportunity/adapters/`): scheduler jobs `forge_*_discover` ran 6×, last 2026-10-29 19:15 (`data/runtime/scheduler_runs.jsonl`).

**Verdict: IMPLEMENTED / HAS_DATA — but production stopped ~Oct 29–Nov 24 because the scheduler that drives it has been dead since 2026-10-29 19:41** (see Stage 4/infra note).

### 2. Eligibility / scoring — IMPLEMENTED + HAS_DATA

- `run_eligibility_check()` (live_pipeline.py:1205) + `evaluate_eligibility()` (:1150) + `queue_eligibility()` (:531) + `autonomous_task_queue()` (:708) + `rank_opportunities()`.
- Ethics screen `ETHICS_BLOCKLIST` (live_pipeline.py:1258) and `quality_screen` (:1287) run inside `scheduled_live_scan` via `screen_store()`.
- `execution_authorized` is explicitly **always False**: live_pipeline.py:2282 `"execution_authorized": False,  # badge alone never authorizes work`.
- Autonomous execution is **disabled by design**: `core/opportunity/engine.py:638-645` — `"autonomous execution disabled: platform credentials not configured (see PLATFORM_ACCESS) and delivery requires human approval"`. The cycle produces only a ranking (`action_required: "human_review"`).
- **Real state:** status distribution in live_opportunities.json: `eligibility_checked` 422, `ready` 418, `expired` 222, `discovered` 19, `rejected` 3, `in_progress` 2. `payment_state` field absent on all 1,086 items (payment lifecycle never initialized).
- WorkBank-side scoring: `ZeroBarrierScorer` + `StrictFilter` + `success_floor` in `cores/direct_work_engine/workbank.py:183-250` (`_MIN_BARRIER_SCORE` gate at :241).

**Verdict: IMPLEMENTED / HAS_DATA.** Scoring works; it is a *gate*, not a blocker — but note every item is capped at human-review by design.

### 3. LiveStore/Opportunity → WorkBank — IMPLEMENTED but **the bridge is manual-only and produced nothing actionable**

- `promote_live_to_workbank()` (live_pipeline.py:999) runs `WorkBank.daily_cycle` over live candidates and calls `mark_ready_from_workbank` (:1072). **It is NOT called by `scheduled_live_scan`** — only via manual API `POST` (`api/routers/discovery.py:474-476`).
- `WorkBank.daily_cycle` (workbank.py:183) selects items only if: strict filter passes, barrier score ≥ `_MIN_BARRIER_SCORE`, and `access_status == "public"` with deliverables → `ready_to_deliver=True` (workbank.py:311-317). Everything else → `needs_access`.
- **Real state — `data/workbank.json` (mtime Nov 7 14:29):** only **13 items**, statuses: `needs_access` 10, `needs_revalidation` 3. **`ready_to_deliver: 0` for all 13.** `created_at` range 2026-09-13 → 2026-10-20 — all stale (>5 weeks). Descriptions show `revalidación: http_404` — the Algora URLs are dead. Platforms: other 6, algora 3, immunefi 3, gitcoin 1.
- Scheduler job `work_bank_daily_cycle` (cron `15 6 * * *`, jobs.py:494-503) would refresh this daily — **it has never appears in `scheduler_runs.jsonl`** and the ledger itself ends Oct 29.

**Verdict: IMPLEMENTED / EMPTY-of-actionable-items.** This is the first stage where real flow effectively stops: 840 scored live opportunities never become a single `ready_to_deliver` WorkItem.

### 4. Guided Execution / ExecutionQueue — IMPLEMENTED, scheduler alive-but-idle; queue is a graveyard of non-`queued` states

- Store: `data/execution_queue.json` (1.1 MB, mtime Nov 26 16:40 — written today by ledger sync, not by execution).
- **Real state: 1,077 items.** States: `ready` 610, `discovered` 442, `submitted` 17, `executing` 4, `paid` 2, `qualified` 1, `waiting_human` 1. **`queued`: 0.**
- Provenance of the mass: `source:"manual"` 828 (these are `live:*` items auto-created by `RevenueLedger.record_amount` advertised-sync — revenue_ledger.py:247 `self._store.add(item_id, {"source": "manual"})`), `source:"workbank"` 241, `test`/`verify` 2, unknown 6.
- 865 items carry `payload.finance` — **all `advertised` bucket only** (e.g. `live:issuehunt:gh_issuehunt_5851988317`, $750 advertised, recorded 2026-11-21). Zero `earned`/`paid`/`pending` buckets.
- The `paid` items are **test fixtures**: `test-item-001`, `test-evidence-integration`. The `executing` items are tests/stale: `workflow-test-4`, `e2e-test`, `test-pipeline-001`, `algora_trigger_dev` (workbank item whose URL 404s). The 17 `submitted` are mostly `bugcrowd_*` *program names* (e.g. "The Trade Desk") — bug bounty programs mislabeled as submittable work items, plus `deliv-1`/`e2e-1` test IDs. None represent a real submission.
- **Scheduler evidence:** `execution_queue_process` runs every 60s and logs `success` — but `process_queue()` (core/execution_queue/driver.py:18-47) only picks `pending_by_state("queued")` → **with 0 queued items it is a no-op forever**. The only writer of `queued` is `mirror_workbank_packaged` (mirror.py:54-61), invoked solely by human-driven `POST /workbank/{id}/deliver/prepare` (`api/routers/direct_work.py:542-570`).
- **Scheduler is dead anyway:** `data/runtime/scheduler_runs.jsonl` last record 2026-10-29 19:41:28; all `scheduler_locks/*.lock` mtimes Oct 29 19:15–19:41. No `live_pipeline_scan`, `work_bank_daily_cycle`, `execution_queue_retry`, or `dlq` job has *ever* appears in the ledger. API process (uvicorn pid 70644, v9.0.0, up since 16:48 today) registers jobs via `api/lifespan.py:415-445` + `_start_orion_scheduler` (:457-460), but nothing has fired since Oct 29 — consistent with repeated failed binds (`[Errno 98] address already in use`, logs/cateye.log:48059) and BG-INIT churn.

**Verdict: IMPLEMENTED / HAS_DATA (but 100% non-executable residue + test fixtures).** Real executions: **0**.

### 5. Evidence → Human Approval → Submission — IMPLEMENTED, gates exist, ~1 real approval on record

- Human gate is architectural: `approve_and_execute` (driver.py:112-148) requires `payload.approved` before any mutating external call; delivery is human-driven via `POST /workbank/{id}/deliver/approve` → `mirror_workbank_approved` → SUBMITTED (direct_work.py:584-612, mirror.py:64-74).
- Submission executors exist for opire/issuehunt/algora/freelancer/mindrift/taskmarket/outlier/agentics/agenthansa (`core/opportunity/executors/`, `cores/opportunity/executors/`) plus `auto_submit.py` — but `engine.py:643` documents they are dormant without `PLATFORM_ACCESS` credentials.
- Approval stores: `data/capability_approvals.json` = `{}` (empty). `cores/review_queue.py` is a *derived read model* over findings, not a persistent approval store.
- **Real approval evidence:** exactly one — `factory-l3-001` in execution_queue.json, `waiting_human`, `payload.approved: true, approved_by: "adriel"`, executor_type `coder`, action `solve_issue` (history: discovered→…→waiting_human). Stuck: the queue processor only handles `queued`, and nothing advances `waiting_human` except the manual approve API.

**Verdict: IMPLEMENTED / nearly EMPTY.** The pipeline is deliberately human-gated; with no `ready_to_deliver` items there is nothing to approve.

### 6. Awarded → Payment Verification → Withdrawal Verification — IMPLEMENTED, **EMPTY (zero real claims)**

- `core/opportunity/payment_trail.py`: `OpportunityTrail` state machine with PAID/WITHDRAWN requiring hash+verification (:168-251). **Store `data/payment_trails.json` does not exist** → zero trails ever recorded.
- `cores/opportunity/payment_evidence.py`: V5.2 structural verifiers per payout method (`_verify_crypto`, `_verify_processor`, `_verify_bank`, `_verify_platform`); only `VERIFIED` + explicit amount reaches `paid` bucket (live_pipeline.py:1940-2110 `record_external_status`).
- `record_external_status` is exposed at `POST /api/discovery/live/{key}/external-status` (api/routers/discovery.py:626-634). **Zero `external_events` exist** in all 1,086 live opportunities (`raw.external_events` count = 0) — no submitted/accepted/paid/withdrawn transition was ever recorded.
- `data/live_opportunities.json` contains **no `submitted`/`accepted`/`paid`/`withdrawn` statuses at all** — the furthest any item got is `ready`/`eligibility_checked`/`in_progress` (2).

**Verdict: IMPLEMENTED / EMPTY.** No awarded work, no payment claims, no verification events — real or fixture (the only `paid` queue items are the two named `test-*`).

### 7. RevenueLedger → EconomicEvent → Capital — IMPLEMENTED, ledger has advertised-only data; event store EMPTY; capital = $0

- `cores/opportunity/revenue_ledger.py`: buckets `advertised/awarded/pending/earned/paid/net`; `paid` requires `has_verified_evidence` (:194-264). Financial data lives inside `execution_queue.json` `payload.finance` — **865 items, all `advertised` bucket, latest recorded 2026-11-21/24** (live_pipeline advertised sync, live_pipeline.py:1035-1069). **No `earned`, `paid`, or `pending` entries anywhere.**
- `cores/economy/events.py`: `EconomicEvent` store → `data/economic_events.json`. **File does not exist** → zero `PAYMENT_CONFIRMED`, zero `CAPITAL_AVAILABLE`, ever. Emitters exist and are correctly gated: `emit_payment_confirmed` fires only on VERIFIED+explicit-amount paid claims (live_pipeline.py:2082-2099, discovery.py:577-593, payment_trail.py:515-528); `publish_capital_event` only reconciles verified paid (orchestrator.py:184-218).
- `cores/economy/orchestrator.py`: `capital_available()` (:97) sums ledger `paid` bucket + PAID-verified trails only → both sources are empty → **capital_available = {} / $0**.
- `data/financial_ledger.json` (unrelated manual ledger): 2 fixture entries ($1000 income "hackerone" `verified:false`, $200 expense, both 2026-10-13) — test data, not pipeline output.
- Investment side (`core/investment/manager.py` via `_investment_side`, orchestrator.py:68-85) exists but receives no capital events.

**Verdict: IMPLEMENTED / EMPTY downstream of `advertised`.** The ledger→event→capital chain is correctly built and correctly silent — there is simply no verified money upstream.

---

## Pipeline stop-point analysis

| # | Stage | Status | Evidence |
|---|-------|--------|----------|
| 1 | Discovery | IMPLEMENTED / HAS_DATA (stale) | live_opportunities.json: 1,086 items, last_seen 2026-11-24T03:27; scheduler_runs.jsonl frozen 2026-10-29 19:41 |
| 2 | Eligibility/scoring | IMPLEMENTED / HAS_DATA | 422 eligibility_checked + 418 ready; execution_authorized always False (live_pipeline.py:2282) |
| 3 | LiveStore→Opportunity | IMPLEMENTED / HAS_DATA | LiveStore JSON store working |
| 4 | WorkBank | IMPLEMENTED / **EMPTY (0 actionable)** | workbank.json: 13 items, 0 ready_to_deliver, all created ≤2026-10-20, http_404 revalidation failures |
| 5 | Guided Execution / queue | IMPLEMENTED / **BROKEN-in-practice** | execution_queue.json: 1,077 items, **0 in `queued`**; process_queue no-ops; only `deliver/prepare` API can enqueue |
| 6 | Evidence | IMPLEMENTED / EMPTY | 0 external_events in live store |
| 7 | Human Approval | IMPLEMENTED / ~EMPTY | capability_approvals.json `{}`; 1 approved item stuck `waiting_human` |
| 8 | Submission | IMPLEMENTED / EMPTY | executors dormant (no PLATFORM_ACCESS creds, engine.py:643); submitted items are mislabeled bugcrowd programs + test IDs |
| 9 | Awarded | EMPTY | no awarded status anywhere |
| 10 | Payment Verification | IMPLEMENTED / EMPTY | payment_trails.json absent; payment_evidence.py verifiers never invoked with real claims |
| 11 | Withdrawal Verification | IMPLEMENTED / EMPTY | same trail store; WITHDRAWN_VERIFIED unreachable |
| 12 | RevenueLedger | IMPLEMENTED / HAS_DATA (advertised only) | 865 finance entries, 100% `advertised` bucket; 0 earned/paid/pending |
| 13 | EconomicEvent | IMPLEMENTED / **EMPTY** | data/economic_events.json does not exist; 0 PAYMENT_CONFIRMED / CAPITAL_AVAILABLE ever |
| 14 | Capital | IMPLEMENTED / $0 | orchestrator.capital_available() has no verified inputs |

### The single earliest stage where the pipeline stops producing real flow

**WorkBank (Stage 4) — specifically the `ready_to_deliver` gate.**

Everything upstream works: discovery fetched 1,086 real opportunities (Nov 10–24), eligibility scored them (840 actionable), and the advertised-reward sync populated the ledger/queue residue. But `promote_live_to_workbank` is **manual-API-only** (never scheduled — `scheduled_live_scan` omits it, live_pipeline.py:1231-1244), the daily `work_bank_daily_cycle` cron hasn't run since the scheduler died (Oct 29), and its last output (workbank.json, Nov 7) contains **zero `ready_to_deliver` items** — 10 `needs_access` + 3 `needs_revalidation` with dead (http_404) URLs.

Because nothing is `ready_to_deliver`, the human `deliver/prepare` call that would fire `mirror_workbank_packaged → queued` never happens → `queued` stays at 0 → `execution_queue_process` (running "successfully" every 60s historically) has nothing to do → no execution → no evidence → no approval → no submission → no payment → no ledger `paid` → no `PAYMENT_CONFIRMED`/`CAPITAL_AVAILABLE` → capital $0.

Compounding root cause: **the CoreScheduler has fired zero jobs since 2026-10-29 19:41** (`scheduler_runs.jsonl` + all lock mtimes), so even the manual-trigger-dependent refreshes (live scan every 6h, workbank cycle daily) are not running. The API is up (v9.0.0, `/api/health` ok) but the job engine is silent — likely fallout from the port-8000 bind conflicts visible in logs/cateye.log:48059/48127.

### What input would unblock it

In order of leverage:

1. **Restart/fix the CoreScheduler** so `live_pipeline_scan` (6h), `work_bank_daily_cycle` (daily 06:15), and `execution_queue_process` (60s) actually fire — one dead scheduler explains the Oct 29 → Nov 24 discovery gap and the stale workbank.
2. **Invoke `POST /api/discovery/live/promote-to-workbank`** (or wire it into `scheduled_live_scan`) to run `ZeroBarrierScorer`+`StrictFilter` over the 840 `discovered`/`eligibility_checked` live items — the raw material already exists in `data/live_opportunities.json`.
3. **Fix access gating:** items land `needs_access` because `PLATFORM_ACCESS` marks platforms `needs_manual_setup`; either configure platform credentials (`PLATFORM_ACCESS` / `opportunity.env` via `/live/connections`) or accept that only `public`-access platforms can ever reach `ready_to_deliver`.
4. **Refresh or purge the 13 stale workbank items** (http_404 URLs) — they can never be delivered.
5. Downstream unblocking is then purely human: `deliver/prepare` → `deliver/approve` → executor submission → `external-status paid` with real payout evidence → `PAYMENT_CONFIRMED` → `CAPITAL_AVAILABLE`. No code changes needed for stages 6–14; they are correctly gated and waiting for real inputs.

### Caveats / honesty notes

- `data/execution_queue.json` "submitted"/"paid" entries are **test fixtures and mislabeled program records**, not revenue events — they must not be counted toward the 0-income metric correction (income is genuinely $0 verified).
- Two parallel opportunity trees exist (`core/opportunity/` — currently being edited by opencode sessions — vs canonical `cores/opportunity/`). This audit treated `cores/opportunity/live_pipeline.py` + `core/execution_queue/` + `cores/direct_work_engine/workbank.py` as canonical per the journey described; `core/opportunity/engine.py` contributes the disabled-autonomy policy and forge adapters.
- `financial_ledger.json` is a separate manual ledger with 2 unverified fixture entries; it is NOT part of the RevenueLedger chain.
