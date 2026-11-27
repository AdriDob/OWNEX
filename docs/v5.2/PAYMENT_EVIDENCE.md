# V5.2 — Payment State Model & Evidence Verification

Status: **IMPLEMENTED_NOT_VERIFIED** (structural verification only — no oracle
calls exist yet; see "Structural vs oracle" below).

## Canonical state model

Single source of truth: `cores/opportunity/payment_evidence.py`
(`PaymentLifecycleState`, `EvidenceVerdict`, `verify_payment_evidence`).

```
ADVERTISED ──► AWARDED ──► PENDING ──► PAID_VERIFIED ──► WITHDRAWN_VERIFIED
    │            │           ▲              │
    │            │           │              └──► (treasury movement, no new income)
    │            └──► REJECTED / EXPIRED / FAILED (terminal-ish outcomes)
    └── advertised reward is NEVER income
```

| State | Meaning | Income? | Emits PAYMENT_CONFIRMED? |
|---|---|---|---|
| `advertised` | Reward listed by platform | No | No |
| `awarded` | Bounty awarded/accepted, unpaid | No | No |
| `pending` | Payment claimed but evidence unverified, or amount is advertised-fallback | No | No |
| `paid_verified` | Payment event verified AND explicit amount | **Yes** (income-recognition point) | Yes, on transition INTO this state |
| `withdrawn_verified` | Funds reached destination account | No (already counted at `paid_verified`) | No |
| `rejected` / `expired` / `failed` | Terminal non-payment outcomes | No | No |

`REJECTED`/`EXPIRED`/`FAILED` exist because the domain needs them
(submitted work can be rejected; listings expire; verification can fail).

### Storage mapping (minimal coherent design — no parallel enum)

- **RevenueLedger** keeps `AMOUNT_BUCKETS`
  (`advertised/expected/approved/pending/paid`) for backward compatibility.
  Each finance entry now carries `payment_state` + `verification`:
  - `paid` bucket ⇔ `paid_verified` — written ONLY when the method verifier
    returns `VERIFIED`.
  - A `"paid"` claim that fails verification is persisted in the `pending`
    bucket with `requested_bucket="paid"`, `payment_state="pending"`, the
    verdict and reasons — and the call returns `"error"` + `"recorded_as"`
    so event-emitting callers (API, live_pipeline) stay silent.
  - Bucket → lifecycle: `advertised→advertised`,
    `expected/approved→awarded`, `pending→pending`, `paid→paid_verified`.
- **live_pipeline `LiveOpportunity.payment_state`** (new field, persisted)
  mirrors the same vocabulary; `record_external_status` maps external
  statuses: `accepted→awarded`, `paid→paid_verified|pending`,
  `withdrawn→withdrawn_verified|paid_verified`, `rejected→rejected`,
  `expired→expired`. `paid_verified` requires **verified evidence AND an
  explicit amount** — an advertised-fallback amount stays `pending` even
  when the payment event verifies (V5.1 `recorded_unverified_amount`
  contract preserved).
- **PaymentTrail** (`core/opportunity/payment_trail.py`) needed NO new
  states: `PAID`/`WITHDRAWN` already require hash + verification
  (`_check_paid_withdrawn_requirements`), so they ARE the verified states.
  Added `OpportunityTrail.lifecycle_state` property mapping trail status →
  canonical vocabulary via `trail_lifecycle_state()`.

## Verifier matrix (all STRUCTURAL — no network calls)

| Method family | Aliases | Required evidence | Verdict on failure |
|---|---|---|---|
| `crypto` | usdc, eth, btc, sol, onchain, wallet, token… | `tx_hash` + `chain` + `confirmations ≥ CRYPTO_MIN_CONFIRMATIONS(1)` + `recipient` + amount match (0.5% / $0.01 tolerance) when an expected amount is given | missing fields → `INSUFFICIENT_EVIDENCE`; confirmations below threshold or amount mismatch → `REJECTED` |
| `processor` | stripe, paypal, adyen, square, paddle, webhook, card… | signed webhook (`signature` + `webhook_id`/`event_id`) OR official API receipt id + `signature` | `INSUFFICIENT_EVIDENCE` |
| `bank` | bank, wire, ach, sepa, transfer, direct_deposit… | receipt `reference`/`receipt`/`receipt_ref`/`confirmation_ref` **and** `human_reviewed: true` | `INSUFFICIENT_EVIDENCE` (never auto-verify — conciliación is human) |
| `platform` | algora, opire, issuehunt, superteam, onlydust, immunefi, hackerone… | official adjudication/payout ref (`adjudication_ref`/`payout_ref`/`official_ref`/`payout_id`/`adjudication_id`…) | `INSUFFICIENT_EVIDENCE` |
| unknown method | anything else (e.g. `payoneer`) | — | `INSUFFICIENT_EVIDENCE` → stays `pending`, never `paid_verified` |
| unspecified (`payout_method=None`) | — | legacy V5.1 structural check: any `VERIFIED_EVIDENCE_KEYS` entry | `VERIFIED` at level `structural_legacy` |
| fixture/test doubles | method or evidence marked `fixture_*`/`simulated`/`test` | legacy structural check | `VERIFIED` at `structural_legacy` — exists ONLY so offline tests can drive the paid path; not a production bypass |

Every verifier returns `VerificationResult{verdict, method, level, reasons}`
→ `VERIFIED` / `REJECTED` / `INSUFFICIENT_EVIDENCE`.

## Structural vs oracle — honest limitations

All verifiers are **structural**: they check that the evidence dict carries
the fields a real payout of that method would produce. They perform **no
network calls**:

- Crypto: `confirmations`/`tx_hash` are caller-asserted. On-chain lookup
  (block explorer / RPC) is a **future oracle**.
- Processor: `signature` is NOT validated against the provider secret
  (no HMAC check, no Stripe API call). Signature verification is a
  **future oracle**.
- Bank: `human_reviewed: true` is a flag, not proof — the human review
  workflow itself is out of scope here.
- Platform: adjudication/payout refs are not re-fetched from platform APIs.

**Residual risk:** a forged-but-well-formed receipt dict passes structural
verification. This is accepted and documented — the oracles above are the
mitigation path. Callers SHOULD declare `payout_method` to get
method-specific rigor; omitting it falls back to the weaker legacy
structural check (`structural_legacy` level is recorded on every entry for
audit).

## Event contract (V4 §6 / V5.2)

- `PAYMENT_CONFIRMED` is emitted **only** on transition INTO
  `paid_verified` (live_pipeline: `status="paid"` + `VERIFIED` verdict +
  explicit amount; revenue ledger API: `paid` bucket actually persisted).
- `WITHDRAWN_VERIFIED` emits **no** new `PAYMENT_CONFIRMED` — income was
  already recognized at `paid_verified`; withdrawal is treasury movement.
- `CAPITAL_AVAILABLE` is published only after the Revenue Ledger `paid`
  bucket reconciles (orchestrator-verified totals, deduped).
- `advertised`/`awarded`/`pending` claims emit nothing.

## API gaps for the coordinator

- `api/routers/discovery.py::live_revenue_record_amount` accepts
  `payout_method` already (passed through) but does NOT require it —
  undeclared methods get the weaker `structural_legacy` check. Consider
  requiring `payout_method` for `bucket="paid"` once callers declare methods.
- The API emits `PAYMENT_CONFIRMED` for any non-error `paid` result; the
  ledger now returns `"error"` + a pending entry on failed verification, so
  the API correctly raises 400 and emits nothing — but the pending claim
  IS persisted (intended). The API response does not surface
  `recorded_as`/`verification` details to the client.
- `record_external_status` accepts `payment_method` inside `evidence` as an
  alias for `payout_method`; other call sites (executors, workbank) do not
  yet populate either field — they get `unspecified` verification.
- `PaymentTrail.record_payment`/`verify_payment_on_chain` remain the
  trail-side verified path; wiring trail verification through
  `payment_evidence` verifiers (e.g. crypto confirmations) is future work.
- Orchestrator consumption (`cores/economy/orchestrator.py`) needed NO
  changes: `verified_income`/`paid_refs` semantics are preserved — only
  genuinely verified `paid` entries reach `capital_available`.
