# V6.1 — Coordinator synthesis: subsystem classification

Per mandate §10. Every claim cites its audit doc. "Verified" means
demonstrated with real runtime evidence, not code existence.

## Subsystem verdicts

| Subsystem | State | Evidence |
|---|---|---|
| Backend boot/API surface | **PARTIALLY_VERIFIED** | health 200, 1,513 routes enumerated; but boot depended on env quirks fixed in V5.3; root-mounted routers bypass `/api` auth (AUDIT_CONTRACTS §namespace) |
| AuthN/session | **PARTIALLY_VERIFIED → improved** | device-login works; `sub/device_id=unknown` fixed (uuid4); **P0s fixed by coordinator**: terminal WS RCE, authhub prefix collision. Remaining: token-replay-by-device_id, public `/api/auth/*` enumeration (opencode lane, AUDIT_AUTH F3/F4) |
| Scheduler | **WAS BROKEN → FIXED (pending restart)** | all 38 cron jobs dead via kwargs-nesting bug — fixed + verified; interval jobs ran but discarded results; `bus.publish` dict bug fixed/in-flight |
| Discovery | **VERIFIED (data exists)** | `live_opportunities.json`: 1,086 real opportunities / 19 platforms, last fetch 2026-11-24 (AUDIT_JOURNEY) |
| Eligibility/scoring | **PARTIALLY_VERIFIED** | 422 checked / 418 ready; `execution_authorized` hardcoded False by design; autonomous execution disabled (AUDIT_JOURNEY) |
| WorkBank | **IMPLEMENTED_NOT_VERIFIED** | 13 items, 0 `ready_to_deliver`, all stale ≤Oct 20; promote-to-workbank is manual-API-only, never scheduler-invoked (AUDIT_JOURNEY) |
| ExecutionQueue | **IMPLEMENTED_NOT_VERIFIED** | 1,077 items, 0 `queued` → driver no-ops; only human packaging path reaches `queued` (AUDIT_JOURNEY, AUDIT_SCHEDULER) |
| Payment evidence/trail | **IMPLEMENTED_NOT_VERIFIED** | state machine exists (V5.2/V5.3 tests); `payment_trails.json` absent; zero external_events; 2 `paid` items are test fixtures (AUDIT_JOURNEY) |
| RevenueLedger | **PARTIALLY_VERIFIED** | 865 items but 100% `advertised` bucket, $0 earned/paid (AUDIT_JOURNEY) |
| Economic events → Capital | **IMPLEMENTED_NOT_VERIFIED** | emitters correctly gated; `economic_events.json` absent → CAPITAL_AVAILABLE never fired in prod (AUDIT_JOURNEY) |
| Financial truth/capital | **NO CONFIABLE — all figures non-real** | all 97 ledger rows are fixtures/seeds/orphans; fees counted as income via `abs()`; pending double-counted; crypto/takenos/atlas legitimately 0 (AUDIT_FINANCE_PROVENANCE) |
| Investment paper | **VERIFIED** | V5.3 clean-state: 11 tests, PaperTradingExecutor slice, restart reload, provenance labels (docs/v5.3) |
| LIVE_ORDER security | **VERIFIED (fail-closed)** | HMAC grants + anti-rollback nonce log + kill-switch; auth audit re-verified (AUDIT_AUTH) |
| Source catalog | **CATALOG_ONLY mostly** | exactly 1,000 sources: ~931 CATALOG_ONLY, ~69 ADAPTER_IMPLEMENTED, ~16-20 DISCOVERY_TESTED, **0 ARGENTINA_VERIFIED, 0 PRODUCTION_ACTIVE** (SOURCE_VERIFICATION) |
| Working adapters | **PARTIALLY_VERIFIED** | github_bounties yields fresh items; algora/onlydust/freelancer dead or credential-gated; IssueHunt API alive (200) but payout health questionable (SOURCE_VERIFICATION) |
| Frontend (old) | **FROZEN as rollback** | 1,513 routes vs 654 call sites: ~40 dead calls, dual namespace, ~45-endpoint recommended subset (AUDIT_CONTRACTS) |
| New frontend | **MISSING** | V6.1 Phase 4 — pending contract audit consumption |
| Credential manager | **PARTIALLY_VERIFIED** | AES-256-GCM vault exists; two competing vaults; secrets-in-GET-response flagged (AUDIT_AUTH) |
| AI Runtime Hub | **MISSING** | not built; free-ecosystem integration pending (mandate §7) |

## The one-sentence truth

**Discovery works (1,086 real opportunities); everything downstream of
WorkBank is starved by a dead scheduler (now fixed) and a manual-only
promotion path — and every financial figure is fixture-derived, so capital
must stay NO CONFIABLE until provenance remediation lands.**

## Critical path to first real income (from audits)

1. ✅ DONE: cron kwargs fix + bus.publish fix + security P0s (this session)
2. Restart backend → confirm `live_pipeline_scan` + cron jobs fire (ledger evidence)
3. Wire `promote_live_to_workbank` into scheduled flow OR run it manually over scored items
4. Configure PLATFORM_ACCESS credentials → items reach `ready_to_deliver`
5. Human gate chain: prepare → approve → submit → external paid status → PAID_VERIFIED → ledger → CAPITAL_AVAILABLE
6. Parallel: finance provenance remediation (labels, not deletion) + new frontend + credential manager

## Blockers that are NOT code

- Argentina payout verification: **0 sources ARGENTINA_VERIFIED** — every
  candidate needs payout-rail proof (bank/crypto acceptance, KYC rules)
- IssueHunt/Algora payout health unverified; agent-market registration needed
- Real credentials for platforms (human action)
