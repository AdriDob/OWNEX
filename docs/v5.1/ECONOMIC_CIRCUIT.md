# ECONOMIC CIRCUIT — V5.1 Map & Bypass Audit

Scope: every path by which money can become "verified income" / deployable
capital in OWNEX, the evidence gate on each, and the residual gaps.

Canonical rule (V3 §10/§12, V4 §6): **only evidence-backed paid money is
capital**. Advertised / expected / approved / pending are estimates and
never count.

---

## 1. Circuit map — income side

```
External observation                Ledger write                    Read / reconcile
─────────────────────               ─────────────                   ─────────────────
live_pipeline.                       RevenueLedger.                  get_financial_summary()
  record_external_status()  ──►       record_amount()          ──►     (paid bucket requires
  live_pipeline.py:1921              revenue_ledger.py:162            non-empty evidence,
  evidence mandatory :1943           paid w/o evidence → error :181    twice: write + read)
  paid → ledger mirror :1965-1992                                │
                                                                  ▼
API POST /live/{key}/status    api/routers/discovery.py:625    orchestrator._income_side()
  → record_external_status                                          cores/economy/orchestrator.py:28
                                                                  │
API POST /live/revenue/{id}/amount                               ▼
  api/routers/discovery.py:547                              capital_available()
  → record_amount (evidence enforced)                          orchestrator.py:87
  → emit_payment_confirmed + publish_capital_event :567-597        paid_refs dedupe :109-122
                                                                  │
PaymentTrail (agent_bounties)                                     ▼
  record_payment → verify_payment_on_chain → PAID          economic_snapshot() :203
  payment_trail.py:165,190                                  propose_allocation() :131
  PAID requires hash+verified+ts :154-158                   publish_capital_event() :171
       │                                                     (idempotency_key dedupe :179-200)
       ▼
  _emit_economic_events() payment_trail.py:475
    PAYMENT_CONFIRMED (deduped) + publish_capital_event()
```

### Event store

`cores/economy/events.py` — append-only `EconomicEvent` log at
`$OWNEX_DATA_DIR/economic_events.json` (fallback `<repo>/data/`).
Atomic tmp+`os.replace` write, rollback on failure
(`EventPersistenceError`, events.py:51,97-107). `record_event`
dedupes on `(event_type, payload.idempotency_key)` (events.py:130-133).
`CAPITAL_AVAILABLE` is emitted **only** by
`orchestrator.publish_capital_event()` — explicit call, never a read
side-effect (orchestrator.py:171-200).

### PaymentTrail persistence (hardened by prior agent)

`core/opportunity/payment_trail.py` — JSON store at
`$OWNEX_DATA_DIR/payment_trails.json`. All mutations go through
`_apply_with_persist` (:519): registered trails persist atomically or
roll back memory and raise `TrailPersistenceError`; unregistered
(ad-hoc/test) trails mutate memory only. `_emit_economic_events` fires
only for store-registered trails (:489-490) and never breaks the
transition (:515-516).

---

## 2. Bypass table — every path that can mark income "paid"

| # | Path | File:line | Evidence required? | Verdict |
|---|------|-----------|--------------------|---------|
| 1 | `RevenueLedger.record_amount(bucket="paid")` | cores/opportunity/revenue_ledger.py:181-182 | YES — non-empty `evidence` dict, enforced at write | **GATED** |
| 2 | `get_financial_summary` paid bucket | revenue_ledger.py:223-225 | YES — evidence-free `paid` latest-entries skipped at read (defense in depth vs `update_payload`/hand-edited store) | **GATED (read-side)** |
| 3 | `live_pipeline.record_external_status(status="paid")` | cores/opportunity/live_pipeline.py:1943-1950, 1965-1992 | YES — `evidence` mandatory for ALL external transitions; paid additionally requires lifecycle `accepted → paid` (EXTERNAL_TRANSITIONS :1914) and mirrors into ledger with evidence | **GATED** |
| 4 | API `POST /live/{key}/status` | api/routers/discovery.py:625-643 | Delegates to #3 — 400 on error | **GATED** |
| 5 | API `POST /live/revenue/{id}/amount` bucket=paid | api/routers/discovery.py:547-598 | Delegates to #1 — 400 without evidence; emits PAYMENT_CONFIRMED + CAPITAL_AVAILABLE only after ledger recorded (:593) | **GATED** |
| 6 | `PaymentTrail.mark(PAID)` / `transition()` | payment_trail.py:154-163, 329-339 | YES — PAID requires `payment_verified` + `payment_hash` + `payment_verified_at`; WITHDRAWN requires confirmed hash+ts | **GATED** |
| 7 | `PaymentTrail.record_payment` | payment_trail.py:165-188 | Partial — any non-empty `payment_hash` string accepted; real verification only via `verify_payment_on_chain` (hash must match :198) | **GATED (weak hash)** |
| 8 | `PaymentTrail.verify_payment_on_chain` | payment_trail.py:190-210 | YES — hash must equal recorded hash; sets PAID only when `verified=True` | **GATED** |
| 9 | `PaymentTrail.record_withdrawal(confirmed=True)` | payment_trail.py:212-235 | YES — non-empty tx hash; PAID fallback still passes through PAID requirements | **GATED** |
| 10 | Trail status API `POST /agent-bounties/trail/{id}/status` | api/routers/agent_bounties_dashboard.py:218-249 | Goes through `transition()` → `mark()` (#6). No HTTP route exposes `record_payment`/`verify_payment_on_chain`, so trails cannot reach PAID via API today | **GATED (unreachable)** |
| 11 | `ExecutionQueueStore.update_payload` arbitrary payload | core/execution_queue/models.py:134-140; callers driver.py:132,143, tasks_coder_autopilot.py:154,192 | NO — can inject `finance.latest.paid` WITH fabricated evidence; read-side filter (#2) only blocks evidence-free entries | **RESIDUAL — internal-only write path; forged evidence still counts. Mitigated: no HTTP route exposes raw update_payload for finance; requires in-process/internal access** |
| 12 | `cores.ledger.record_event(PAYOUT_RECEIVED)` → TruthLayer | cores/ledger/__init__.py:134-185; cores/financial/truth_layer.py:97-99,361-367 | NO at write — `PAYOUT_RECEIVED` maps to `VERIFIED_REAL` via EVENT_CATEGORY_MAP regardless of `source`. Reachable via bank CSV/Plaid sync (cores/financial/bank_payout.py:473) and balance sync (cores/payment_compat/sync.py:475); no direct user route to PAYOUT_RECEIVED found | **RESIDUAL — separate truth surface (verified_balance), does NOT feed orchestrator capital_available. User-uploaded CSV can mint verified_real entries** |
| 13 | `cores/revenue/pipeline._record_payout` → `PayoutRecord(status="confirmed")` | cores/revenue/pipeline.py:329-377; API `POST /revenue/payouts` api/routers/revenue.py:109 | NO — manual endpoint records confirmed payout with zero evidence | **RESIDUAL — parallel ledger: feeds `revenue_summary.total_earned` only; does NOT write cores.ledger, RevenueLedger, or PaymentTrail → cannot inflate orchestrator capital** |
| 14 | `core/manage/ledger mark_as_received` | core/manage/ledger.py:180-197 | YES — refuses RECEIVED without evidence/tx proof (V5.1 commit dc15e27bc) | **GATED** |
| 15 | Direct attribute forgery on `OpportunityTrail` (`payment_verified=True`, `status=PAID`) + `register_trail` | payment_trail.py:547-564 | NO validation in `register_trail` — accepts pre-built trail objects | **RESIDUAL — in-process only; no route constructs/registers trails from user input (agent_bounties_dashboard:47 builds an unregistered PENDING placeholder). Documented, not closable without breaking the dataclass contract** |
| 16 | Hand-edited `payment_trails.json` / `economic_events.json` / execution-queue store | payment_trail.py:391, events.py:55 | Filesystem access = game over anyway; `_ensure_loaded` trusts store contents | **ACCEPTED — tamper-evident only via atomic writes, no signatures** |

### Consumers of `get_financial_summary()`

- `cores/economy/orchestrator.py:32-35` — `_income_side()` stores the
  full summary; `capital_available()` (:106-107) sums only
  `verified_income` (already evidence-filtered) and dedupes trail
  payouts against `paid_refs` (:109-122). **Coherent.**
- `api/routers/discovery.py:540-544` — read-only exposure. **Coherent.**
- `paid_refs` IS consumed — by `capital_available()` for trail-vs-ledger
  double-count dedup (match on `(item_id/opportunity_id, currency)`).
  No other consumer needed.

---

## 3. What changed (this agent vs prior agent)

**Prior agent (Agent C, pre-crash) — verified present, not redone:**
- `revenue_ledger.py`: `record_amount` refuses `paid` without evidence
  (:181-182); `get_financial_summary` skips evidence-free paid entries
  and emits `paid_refs` (:205-245).
- `payment_trail.py`: atomic persistence (`_apply_with_persist`,
  `_persist`, `TrailPersistenceError`, `_emit_economic_events`,
  store load/save under `OWNEX_DATA_DIR`).
- `cores/economy/{events,orchestrator}.py`: event store with
  idempotency; orchestrator dedupes `CAPITAL_AVAILABLE` via
  `idempotency_key` (:179-200) and consumes `paid_refs` (:109-122).
- `live_pipeline.record_external_status` evidence gate + ledger mirror
  + economic events (:1921-2034) — earlier V5 wiring.
- `tests/test_economic_integrity.py` (216 lines, 12 tests).

**This agent:**
- No code changes required — verification confirmed all prior work is
  coherent and complete (dedup wired, gates enforced, tests green).
- This document (`docs/v5.1/ECONOMIC_CIRCUIT.md`).

---

## 4. Test results

```
.venv/bin/python -m pytest \
  tests/test_economic_events.py tests/test_economic_orchestrator.py \
  tests/test_economic_wiring.py tests/test_economic_integrity.py \
  tests/test_payment_trail.py tests/test_ledger_recurring.py \
  tests/test_e2e_flows.py tests/test_live_pipeline.py -q
→ 166 passed in 1.47s

ruff check (all owned files) → All checks passed!
```

Coverage of the integrity suite (`test_economic_integrity.py`):
paid-without-evidence refused; injected evidence-free paid entries never
become capital; single PAYMENT_CONFIRMED + CAPITAL_AVAILABLE per real
payout; replay/idempotency never double-counts; ledger+trail same
opportunity_id counts once; event-store failure never rolls back a
trail transition.

---

## 5. Residual gaps (documented, not closed)

1. **`update_payload` evidence forgery** (#11): internal callers can
   inject a `paid` entry *with* fabricated evidence. Read-side filter
   cannot distinguish forged from real evidence. Closing requires an
   evidence schema/signature — out of scope for V5.1; flagged for
   TECHNICAL_DEBT.
2. **TruthLayer `PAYOUT_RECEIVED` = VERIFIED_REAL by event type**
   (#12): `classify_value` checks EVENT_CATEGORY_MAP before source
   (truth_layer.py:97-99), so any `record_event(PAYOUT_RECEIVED)` is
   verified regardless of provenance. Bank CSV import is user-supplied
   data minting "verified" money. Affects `verified_balance` surface,
   NOT orchestrator capital. Recommend: require `metadata.tx_hash` /
   confirmation for PAYOUT_RECEIVED, mirroring the existing
   `_withdrawal_has_evidence` downgrade (:306-312,338-341).
3. **`cores/revenue/pipeline` parallel ledger** (#13): manual
   `/revenue/payouts` endpoint records `confirmed` payouts with no
   evidence; feeds `revenue_summary` only. Two "earned" numbers exist
   (this + orchestrator verified_income) — consumers must not mix them.
4. **Trail attribute forgery** (#15): `register_trail` trusts
   pre-built objects; `payment_verified` is a plain dataclass field.
   In-process only today.
5. **Store files unsigned** (#16): JSON stores are atomic but not
   tamper-evident.
