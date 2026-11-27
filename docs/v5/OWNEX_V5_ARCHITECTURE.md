# OWNEX V5 — ARCHITECTURE (as-built snapshot)

## Domains and their real state

```
DISCOVERY (cores/opportunity/)
  global_sources.py ──> sources_expansion/* ──> live_pipeline.py
       │                     │                      │
       │              task_classifier.py      LiveStore (JSON, OWNEX_DATA_DIR)
       │              (kind/reward/queue/     autonomous_task_queue()
       │               eligibility/comp)       prepare_execution()
       ▼                     ▼                      ▼
  eligibility gate ──> rank_score ──> workspace + PLAN.md + evidence
       (INELIGIBLE/HUMAN_ONBOARDING hard-excluded)

AUTONOMOUS WORK
  prepare_execution -> clone (github issue | contest pinned commit)
  -> manual/agent analysis -> findings package (private)
  -> HUMAN validation -> submission (never automatic)

INVESTMENT (core/investment + cores/trading + cores/brokers + cores/crypto)
  InvestmentManager (OWNEX_DATA_DIR) ──> adapters (~20)
  TradingStore/executors (paper|dry|real gated)
  ALL real-order paths -> cores.connections.permissions LIVE_ORDER ladder
  Read-only brokers: binance_client, iol_client, cex_client, ppi_client

ECONOMY (cores/economy + core/opportunity/payment_trail + financial_truth)
  PaymentTrail/RevenueLedger (real stores, protected)
  EconomicEvent store (events.py) ──> Orchestrator (snapshot/allocation proposals)
  Flow: payment evidence -> PAYMENT_CONFIRMED -> CAPITAL_AVAILABLE -> investment analysis
  [wiring agent completing the PAYMENT_CONFIRMED call-site]

COMMAND CENTER (frontend/)
  MissionControl.vue = de-facto CC (8 routed sections, ~40 widgets)
  DecisionsCenter.vue NEW (/decisions) — pending agent
  Capital.vue stub tabs being wired to /api/capital/*

SECURITY/SELF (cores/connections/permissions.py = SSOT)
  PermissionMode ladder: DISCONNECTED->READ_ONLY->...->LIVE_TRADING_AUTHORIZED
  acknowledge_risk + contiguous escalation + permissions_log.jsonl audit
```

## Known structural debt

- `core/` vs `cores/` dual trees (legacy vs new) — CANONICAL_COMPONENTS.md documents winners; no enforcement yet.
- ~100 API routers, several overlapping (daily.py/daily_mode.py/daily_digest.py; discovery.py/discovery_universal.py).
- Orphaned frontend views (~10 pages + ~6 components built but unrouted).
- freqtrade/hummingbot adapters depend on external binaries (IMPLEMENTED_NOT_VERIFIED).

## Cross-cutting rules now enforced in code

1. Deny-by-default permissions for every real-order path.
2. Advertised reward ≠ income; pool ≠ individual reward; EV_UNKNOWN without probabilities.
3. Events never move money; payments need evidence.
4. OWNEX_DATA_DIR canonical persistence with migration.
