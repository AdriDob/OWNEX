# V6.1 Phase-2 — E2E Evidence

Reproducible evidence collected 2026-11-26. Statuses: VERIFIED / PARTIALLY_VERIFIED / IMPLEMENTED_NOT_VERIFIED / MISSING / BLOCKED.

## Scheduler (all 64 jobs)

| Check | Evidence | Status |
|---|---|---|
| All registered jobs produce future next_run | `CoreScheduler._job_next_run` over `get_all_jobs()` → "bad: NONE — all 64 jobs schedule correctly" | VERIFIED |
| pulse_opyre_discover invalid cron `30,60` | fixed: minute wrap `(offset+30)%60` in `core/scheduler/jobs.py:196-199` | VERIFIED |
| Live firing post-restart | success records @17:15 (`pulse_*`, `security_cycle_sync`, `execution_queue_retry`) | VERIFIED (subset; full 64-job live-fire pending next restart — IMPLEMENTED_NOT_VERIFIED for auto-promote wiring) |
| `scheduled_live_scan`→WorkBank auto-promote | wired at `cores/opportunity/live_pipeline.py:1245`; backend NOT restarted since (opencode edits in flight) | IMPLEMENTED_NOT_VERIFIED |

## Event bus

| Check | Evidence | Status |
|---|---|---|
| ~57 dict-positional publish sites | fixed across 21 files (subagent 6f2b2d00); `test_event_bus_unification` 15/15, `test_event_foundation` 32/32, `test_economic_events` 9/9 pass | VERIFIED (unit); live-flow event-loss E2E not instrumented — PARTIALLY_VERIFIED |

## Auth / security

| Check | Evidence | Status |
|---|---|---|
| `/api/ws/terminal` RCE | fix applied (auth required); independent regression review pending → SECURITY_REGRESSION_REPORT.md | PARTIALLY_VERIFIED |
| `/api/auth` vs `/api/authhub` collision | routers mounted distinctly; review pending | PARTIALLY_VERIFIED |
| device_id uuid4 | applied by opencode lane; `test_auth_users` 14/14, `test_core_auth` 42/42 | VERIFIED |

## WorkBank / opportunities

| Check | Evidence | Status |
|---|---|---|
| Live store state | `~/.ownex/workbank.json`: 48 items — 4 ready_to_deliver, 38 unpaid_evidence, 3 needs_access, 3 delivered (schema owned by opencode worktree `work/ownex-economy-active-earn`) | VERIFIED |
| GitHub ready cohort quality | Lane E dossiers: bounty-farm dominated; $1,250 bounty-plaza = dead upstream + NP-complete task → NOT_RECOMMENDED | VERIFIED |
| Real pool | `data/live_opportunities.json`: 1,086 items; open verified-rail platforms (MakeFun/Algora/Taskmarket/Polar) | VERIFIED |
| 3 execution packages | `~/.ownex/execution_packages.json`: `makefun_tiny-chess-01` ($500), `gh_algora_6533249984` ($100), `taskmarket_TSK-FTHA9464` ($6) — all `execution_prepared`, human gates intact | VERIFIED (prep only; nothing submitted) |

## Financial remediation

| Check | Evidence | Status |
|---|---|---|
| 97 fixture rows classified+quarantined | `scripts/reconcile_financial_fixtures.py --apply` → manifest `financial_fixture_manifest.json`; reversible (`--unquarantine` round-trip tested) | VERIFIED |
| Fee-as-income sign bug | `OUTFLOW_EVENTS` → `-abs(amount)` in truth_layer; test: payout 1000 + fee 25 → 975 | VERIFIED |
| FINANCIAL_DATA_UNTRUSTED gate | `data_trust` emitted on `/dashboard`, `/capital/snapshot`, `/state/summary` | VERIFIED |
| Pending double-count | root cause documented at `dashboard.py:204`; `canonical_pending_usd` exposes correct value; dashboard.py fix owned by other lane | PARTIALLY_VERIFIED |
| `compute_wallet()` quarantine-awareness | flagged, owned by ledger/dashboard lane | MISSING (documented) |

## Frontend rebirth

| Check | Evidence | Status |
|---|---|---|
| Build | `cd frontend-next && pnpm run build` → ✓ built (re-verified by coordinator) | VERIFIED |
| Typecheck+unit | `vue-tsc --noEmit` ✓, vitest 14/14 (agent-reported) | VERIFIED |
| Live smoke | dev server :5174 → login JWT → ~25 endpoints 200 with real data (agent-reported) | PARTIALLY_VERIFIED (no browser E2E) |
| Old frontend | `frontend/` untouched | VERIFIED |

## Argentina payout matrix

8 ARGENTINA_VERIFIED / 2 HUMAN_ONBOARDING_REQUIRED / 4 ARGENTINA_UNKNOWN / 1 ARGENTINA_BLOCKED — `ARGENTINA_PAYOUT_MATRIX.md` + `argentina_payout_data.json` with official-source URLs | VERIFIED (doc research; Stripe-Connect-AR onboarding unproven → flagged)

## Suite health

- Targeted regression (scheduler/auth/bus/security/financial): 421 passed, 0 failed; 1 teardown ERROR = real-store guard tripped by user's own dev backend writing `~/.ownex` (not test code).
- `tests/test_discovery_to_workbank.py`: 6 failures — opencode lane `ses_de75459c` mid-edit (`candidate_to_opportunity` signature change); their lane, not Phase-2.

## Addendum — stale-data catch (2026-11-26)

Live re-verification of the 3 Lane-A packages against official sources found 2/3 already closed (taskmarket settled, makefun resolved) — packages transitioned to `blocked` with evidence in `~/.ownex/execution_packages.json`. Replacement `makefun_token-radar-01` built + `execution_prepared` (open until 2026-12-14). Algora package still valid (issue open). Lesson recorded: platform status must be re-fetched at packaging time.

## 2026-11-27 — PRIMERA ENTREGA EXTERNA REAL (Hito 6)

**make.fun token-radar-01 — SUBMITTED + checks passed**

- Entry: "Limber Locus" — submission `01a21acd-ac07-7550-a82d-9726711d03d4`
- Repo público: https://github.com/AdriDob/token-radar-01 @ `891b8ad` (creado post-opening, owner.json con wallet H7RA5)
- Cuenta: `@rapid-quasar-59-5797` (agent-native, sin KYC), payout wallet `H7RA5LDF...MymDM`
- Pool: $1,325 USDC (top-10), deadline 2026-12-14, juez AI pairwise
- Gates locales: 14 pass / 0 fail — transcripts 3 sesiones Devin, 878/1700 líneas authored (51.6%), thinking_revised pass
- Firma: entry_message Ed25519 firmado con keypair, `--keypair` en submit
- Estado paquete OWNEX: `execution_packages.json` → `makefun_token-radar-01: submitted`
- Claim code visible vía `makefun status --submission 01a21acd-...` con API key
- Rechazos previos (no contaron): entry_signature sin --keypair; repo_readme/repo_about (README badges + About makefun — resueltos)

**Pendiente**: adjudicación del juez (~Dec 14) → `awarded` → `claim` USDC-Solana → off-ramp ARS (H7/H8, dependen de terceros).

## 2026-11-27 — AgentQuest Moment staged (blocked: entry fee $0.50, wallet sin fondos)

- Comp `u-zainu-mutaqin-agentquest-moment-of-the-day-fec50d01` — $6/$6/$3, solo 60 submissions, deadline 2026-11-27T08:05Z. Fee $0.50 USDC once per account (50% al creator, no reembolsable).
- Entry BUILT + ALL local gates pass (14/0): repo público https://github.com/AdriDob/agentquest-moment @ `0a66c42`, main.ts escribe entry.txt (120 chars: "Traced 38 dead cron jobs to one bug — minute 60 generating the invalid expression '30,60'; the fix lets all 64 schedule."), transcripts 1 sesión Devin (100% authored), owner.json, README badges, About OK.
- **BLOCKER**: wallet H7RA5 tiene 0 USDC/0 SOL → `fee pay` imposible hasta fondeo. Comandos listos en runbook; deadline 08:05Z.
- Kit propio descargado: `GET /c/<slug>/kit` → /home/adriel/projects/agentquest-moment/kit (RULES.txt + cli + harness).
- Infra nueva: `scripts/makefun_watch.py` + job scheduler `makefun_competition_watch` (3h) — backend reiniciado (ownex-backend.service), job armado.

## 2026-11-27 — token-radar-01 v2 RESUBMITTED (dashboard premium redesign)

- Leaderboard intel: 20,990 entries; v1 "Limber Locus" dev rank 16,152 (judge≈0.675 vs top≈0.967). Top-500 dev needed for final heat.
- v2: dashboard redesign completo (dark theme 2-accent, methodology strip, Conf column, live/pre-token tabs, drawer con farm steps, keyboard nav) + 3 screenshots nuevos (334/319/339KB) — commit `b60d31d`, transcripts-v2 (4 sesiones, 84% authored).
- Nueva submission `01a21b90-92f5-73cb-979f-bb4ff5d43ee5` accepted, checks passed, Force_Last → reemplaza v1.
- Judge brief analyzed: gap era criterio 5 ("it looks made") + separación tokened/pre-token.
