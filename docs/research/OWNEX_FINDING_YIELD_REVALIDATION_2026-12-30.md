# OWNEX Finding Yield — Second-Pass Source Revalidation

**Date:** 2026-12-30  
**Reviewed ref:** `main` at `4eb7acbeadabc099dc0bd57652e4a4645b488723`  
**Research branch:** `research/finding-yield-diagnostic-20261230`  
**Review mode:** static source review via GitHub. The canonical local checkout `/home/adriel/projects/Rastro` is not mounted in this session. No tests, scheduler, database, or runtime services were started.

## Executive result

The P0 evidence-integrity defect from the first diagnostic is still present in the current remote `main` source. A second issue is also confirmed: the code contains an automatic submission route whose default global setting blocks unattended submission, but that policy can be disabled and an elite-bypass path exists. This is not safe enough for a strict “human approval before every external submission” contract.

This report does **not** claim that mock findings were written in the live database or that a report was submitted. Source paths and scheduler registrations were verified; live execution was not.

## 1. Current source revalidation

### 1.1 Scheduled cycle is registered and is not scope-authorized

`core/scheduler/jobs.py::get_security_jobs()` registers:
- `security_cycle_start` → `core.cycles.tasks:auto_start_security_cycle` (`0 */2 * * *`);
- `security_cycle_advance` → `core.cycles.tasks:advance_security_pipeline` (`30 * * * *`);
- `security_auto_submit` → `core.cycles.tasks:auto_submit_pending_findings` (`45 * * * *`).

The `security_cycle_advance` cron is hourly at minute 30, despite comments describing it as every 30 minutes.

`core/cycles/tasks.py::_pick_scan_targets()` selects active `Target` rows based on DNS resolution. DNS resolution proves neither program authorization nor bounty scope. `advance_security_pipeline()` passes `scope=[target]`, where `target` is only a URL/domain string. It does not load a verified program scope, policy snapshot, allowed asset pattern, or authorization state.

### 1.2 Recon can leak cached assets and fabricate new ones

In `cores/cycles/stages/recon_executor.py`:
- `_discover_endpoints()` returns `OffensiveEngine._cached_endpoints` without a visible target match/filter in this call path.
- If no cached/DB endpoints exist, it creates a hard-coded collection of representative API routes and methods.
- `_discover_subdomains()` only checks whether tool binaries are present; it then fabricates common prefixes such as `api`, `dev`, `staging`, and `admin`.
- `_detect_tech_stack()` returns a representative React/Express/PostgreSQL/Redis/AWS stack when there is no detection evidence. Its cached-endpoint branch returns only `detected-by-engine`, not a source-backed product/version fingerprint.

An empty result or an explicit “not collected” state is the correct output when discovery has no evidence. A cached endpoint must also be bound to the exact target and scope snapshot that produced it.

### 1.3 Attack-surface output promotes guesses to observations

In `cores/cycles/stages/attack_surface_executor.py`:
- URL schemes are translated into port guesses.
- Default ports 80/443 are emitted as `state="open"` without socket confirmation.
- Ports 8080/8443 are emitted as `filtered` without a scan.
- `_identify_services()` turns those guessed port numbers into named services.

The schema must distinguish `inferred`, `observed_open`, `observed_closed`, `filtered`, and `unknown`. A guessed 443 is not proof that a port is open, and a port number is not a service fingerprint.

### 1.4 Validation still fabricates verdicts and persists them

In `cores/cycles/stages/validation_executor.py`:
- `_validate_hypothesis()` always invokes `_mock_execute_steps()` and `_mock_verdict()`.
- The mock step builder fabricates baseline/test status codes, response sizes, timings and response bodies.
- The mock verdict returns `confirmed` for IDOR, XSS, SQLi, auth bypass, injection and misconfiguration with fixed confidence.
- `execute()` passes confirmed mock outputs to `_persist_findings()`.
- `_persist_findings()` writes a real `Finding(status="confirmed")` and may create a fallback `Target` if no target exists.

The persistence boundary currently does not require a live observation, executed experiment, reproducibility record, verified scope, or impact evidence. This is still the highest-priority defect.

## 2. Automatic submission and approval policy

### 2.1 Automatic submission is callable from two paths

- `core/cycles/tasks.py::auto_submit_pending_findings()` loads every `Finding(status="confirmed")` not already linked to a submitted/pending report and calls `pipeline.process_finding()`.
- `api/lifespan.py::_init_auto_report()` subscribes to `finding:status_changed`; when the new status is `confirmed`, it also calls `pipeline.process_finding()`.

The `security_auto_submit` job is registered in the scheduler. Current runtime execution was not tested.

### 2.2 Default guard exists, but it is configurable and bypassable

In `cores/auto_submit/pipeline.py::AutoSubmitPipeline.on_finding_confirmed()`:
- `CATEYE.never_submit_without_approval` defaults to `True`.
- If that setting is `False`, `auto_approve_elite=True` and the finding passes the elite quality gate, the pipeline can call `_auto_submit()` without a per-finding manual approval.
- The `elite_bypass` payload can bypass the global guard for a finding that passes the elite gate.
- Missing platform credentials queue the item for review, but configured credentials allow `core.revenue.pipeline.submit_report()` to make the external submission.

The existing `tests/test_auto_submit.py::test_elite_auto_submits` deliberately sets `never_submit_without_approval=False` and asserts that `submit_report()` is called. Thus the current code explicitly supports unreviewed auto-submission when configuration enables it.

### 2.3 API entry points

`api/routers/auto_submit.py` provides:
- `POST /approve/{finding_id}`, which calls the pipeline with `manual_approval=True`;
- `POST /trigger/{finding_id}`, whose docstring says it bypasses approval and calls the pipeline with `elite_bypass=True`.

The global `AuthMiddleware` protects non-public `/api/*` paths, but the router itself does not express a separate operator-role or step-up approval dependency. The approval contract should be enforced in the submission service, not inferred from an elite score or a configurable flag.

**Required policy:** every external bounty report submission must require an explicit, auditable, per-finding human approval. Scheduled sweeps and status-change handlers may score, package, and queue reports for review; they must never submit externally. An elite score is not consent.

## 3. Scheduler audit caveat — stale documentation

The old `docs/v6.1/AUDIT_SCHEDULER.md` says cron jobs are nested under `job.kwargs["kwargs"]` and therefore never fire. That statement is stale relative to the current source:
- `core/scheduler/jobs.py::_cron_job()` now passes `cron=cron` and `args=args or []` directly to `JobDefinition`;
- `core/interfaces/scheduler.py::JobDefinition` collects those direct keyword arguments into `job.kwargs`;
- `CoreScheduler._job_next_run()` reads `job.kwargs.get("cron")`.

The current source therefore no longer exhibits the specific nested-`kwargs` defect described in that older audit. This does **not** prove the current scheduler has successfully fired these jobs in the live environment; no runtime or ledger inspection was performed here. Do not use the old audit as proof that the Security Cycle or auto-submit jobs are inert.

## 4. Existing regression tests are insufficient

`tests/test_e2e_security_pipeline.py` still accepts any of `completed`, `skipped`, or `failed` for stage tests. The full cycle ends with `completed >= 0`, which cannot fail. It does not assert:
- no synthetic endpoint/subdomain/technology output;
- no guessed open ports/services;
- no mock response/verdict;
- no persisted confirmed Finding;
- no request before scope authorization;
- evidence provenance or reproducibility.

`tests/test_scheduler_jobs.py` asserts that `security_cycle_start` and `security_cycle_advance` exist. Any quarantine must update those expectations while preserving unrelated security-program discovery jobs.

`tests/test_auto_submit.py` currently verifies the configurable auto-submit path. Tests must instead pin the strict policy: no scheduled or event-driven path submits without a persisted human approval record.

## 5. Minimum safe patch boundaries

Keep the first code patch narrow. Do not add a new scanner, orchestrator, reasoner, or endpoint store.

1. **Quarantine the mock-backed scheduled cycle.** Disable automatic start/advance of this Security Cycle until its active path is scope-gated and uses real discovery/validation. Do not disable unrelated bounty-program discovery adapters.
2. **Fail closed in ValidationExecutor.** Without an injected real validator and a verified scope context, return `blocked`/`inconclusive`. Remove the mock-to-confirmed path. A fixture can remain in tests, with explicit fixture provenance.
3. **Remove synthetic recon fallbacks.** Return honest empty/partial results. Bind cached and DB endpoints to the exact target and authorization/scope snapshot.
4. **Correct attack-surface semantics.** Guesses remain `inferred`; only an actual permitted probe can emit observed port/service states.
5. **Enforce the human submission invariant in the service layer.** Scheduled and event-driven invocations only queue for review. An external submit requires an auditable per-finding approval; do not allow `elite_bypass` or a configurable global flag to substitute for approval.
6. **Add regression tests** for mock IDOR/XSS/SQLi/auth-bypass not persisting; empty recon staying empty; missing/out-of-scope policy blocking before requests; and auto-submit sweep/event handlers never calling `submit_report()` without explicit approval.

## 6. Repository safety / implementation status

- Remote `main` remains at `4eb7acbeadabc099dc0bd57652e4a4645b488723` at the time of this review.
- `research/finding-yield-diagnostic-20261230` is one documentation-only commit ahead of `main`, with no divergence.
- `integrity-gate-integration` compares as 40 commits ahead and 19 behind remote `main`; it is divergent and must not be merged or rebased as a shortcut.
- The canonical local checkout and any uncommitted local Hermes/Fbuff work are not visible in this session. No code was changed, no tests were claimed, no scheduler/runtime was started, and no external submission was made.

Before code implementation, inspect the actual local worktree, changed files, worktrees, branch heads, agent checkpoints, and local tests. Integrate only after the owner validates the isolated patch.


## 7. Third-pass review — alternate promotion and status mutation boundaries

This pass was also static source inspection at the same remote `main` SHA. It adds three important qualifications to the findings above.

### 7.1 Findings API allows direct status promotion

In `api/routers/findings.py`:
- `PUT /api/findings/{finding_id}/status` assigns `body.status` directly to `Finding.status` and commits. It does not restrict the allowed values in the request model, enforce a legal transition table, require a validation/evidence bundle, or record an approval object.
- `PATCH /api/findings/{finding_id}` also accepts an arbitrary optional status and commits it.
- Both routes publish `finding:status_changed` when the status changes.

The API is behind the global authenticated-session middleware, but the route itself does not require a separate review permission or evidence check. Therefore any authenticated caller permitted to reach this route can currently mark a record `confirmed` through a generic status update. This is a data-integrity weakness even if the caller is the owner in normal UI usage.

**Required fix:** allow only explicitly enumerated statuses; define legal transitions; do not let a generic edit endpoint assert `confirmed`. Confirmation must go through a dedicated action that checks a complete EvidenceBundle and verified scope, records reviewer identity/time/reason, and preserves the previous status/history. API authentication alone is not evidence.

### 7.2 The ValidationPromoter is another promotion boundary

Both `core/validation/promoter.py` and `cores/validation/promoter.py` contain the same confidence-based `ValidationPromoter` implementation in the reviewed source:
- `promote()` calls `ConfidenceEngine.evaluate(result)`.
- If `confidence.should_promote` is true, it can create a database Finding when a session was passed.
- The creator stores the Finding with `status="open"`, not `confirmed`.
- The stored notes include validation ID, PoC data, signals and attack candidate ID; there is no visible verified program-scope reference, source-kind/provenance contract, or human review record in this promotion call.

The fact that the initial status is `open` is safer than setting it to `confirmed`, but score-driven persistence still allows a low-integrity candidate to enter the authoritative Findings table. The duplicate package paths also need a canonical import decision; do not delete either file until the architecture map and local import graph are checked.

### 7.3 ValidationEngine does not receive a scope contract at its public boundary

The reviewed `core/validation/engine.py::ValidationEngine.run(candidate, session=None, dry_run=False)` accepts no verified-scope argument or authorization object. In the non-dry-run path it calls `_execute_plan()`, which selects the configured probe engine or its HTTP adapter, and then calls the promoter. No scope check appears in this public run path.

This does not prove that every upstream caller omits a scope check; it means the engine boundary cannot independently guarantee that it was authorized. The repair should make authorization a mandatory input to any active validation adapter/engine, or place one shared mandatory scope gate immediately before the network adapter so no alternate caller can bypass it.

### 7.4 Auto-submit handler mismatch — correct interpretation

Confirmed from the complete `cores/auto_submit/pipeline.py` source:
- The class exposes `on_finding_confirmed()`, `_auto_submit()` and helper methods.
- The class does **not** define `process_finding()`.
- Both `core/cycles/tasks.py::auto_submit_pending_findings()` and `api/lifespan.py::_init_auto_report()` call `pipeline.process_finding()`.

Consequently, these two callers appear broken in the current source and are expected to raise an attribute error when invoked. Do not describe them as successfully submitting reports. The actual direct submission path still exists in `AutoSubmitPipeline.on_finding_confirmed()`, and `POST /api/auto-submit/trigger/{finding_id}` explicitly invokes it with `elite_bypass=True` after the quality gate. The existing test `test_elite_auto_submits` also verifies the configurable auto-approval behavior by setting `never_submit_without_approval=False`.

The proper fix is not to add a compatibility `process_finding()` alias that reactivates unsafe behavior. The safe direction is to make scheduled/event-driven callers queue only, and require an explicit persisted per-finding human approval before any method can reach `submit_report()`. Remove or redesign the elite-bypass endpoint so an elite score cannot stand in for an approval record.

## 8. Revised complete P0/P1 boundary checklist

The implementation must cover all of these independent boundaries, rather than only `ValidationExecutor`:

1. Scheduled Security Cycle start/advance must be quarantined until verified scope and real recon/validation exist.
2. Mock-backed `ValidationExecutor` must not emit confirmed verdicts or persist Findings.
3. Recon must not synthesize endpoints, subdomains, technologies, or leak cached endpoints across targets.
4. Attack-surface guesses must remain inferred and must not feed hypotheses as observed open ports/services.
5. Generic Findings status update routes must not allow direct confirmation without evidence and review.
6. `ValidationPromoter` must require scope/provenance/evidence invariants before it can persist an authoritative Finding.
7. `ValidationEngine` must not permit active requests without mandatory scope authorization.
8. All scheduled/event listeners must queue for review only; an external submission requires a persisted human approval.
9. `elite_bypass` and configurable unattended auto-approval must not circumvent the approval invariant.
10. The currently broken `process_finding()` callers must be corrected by queue-only semantics, not by restoring an unattended submit path.
11. Regressions must cover every boundary and prove that unrelated jobs and WorkBank/Investment Lab/Twyne remain untouched.



## 9. Fourth-pass review — actual scope enforcement and direct submit API

### 9.1 The existing ScopeEnforcer is not a fail-closed gate

An implementation already exists at `cores/scope_enforcement.py`, but its behavior does not meet the security contract:

- `ScopeEnforcer.enforce_endpoint()` raises only when the decision is `OUT_OF_SCOPE`. For `UNKNOWN`, it logs a warning and returns normally.
- `ScopeEnforcer.enforce_asset()` likewise raises only for `OUT_OF_SCOPE`; an unknown/missing program policy returns normally.
- The policy store is an in-memory dictionary populated through `register_policy()`. The inspected implementation does not load or refresh authoritative program/asset policy from the database.
- A repository code search for `get_scope_enforcer`, `enforce_endpoint(`, and `enforce_asset(` found only the implementation and its unit tests, not a production validation callsite. Therefore the existence of this component is not proof that active scans are protected by it.

**Implication:** calling the current `enforce_endpoint()` without changing its semantics would still permit unknown-scope traffic. The security boundary must reject both `OUT_OF_SCOPE` and `UNKNOWN`, and it must require an identifiable, current, verified policy rather than a string target or an ephemeral optional object.

### 9.2 URL-type scope rules are parsed but not evaluated for full endpoints

The platform parsers map:
- HackerOne asset type `URL` → `AssetType.URL`;
- Bugcrowd `website` → `AssetType.URL`;
- Intigriti `url` → `AssetType.URL`.

But `ProgramScopePolicy.is_endpoint_in_scope()` checks `DOMAIN`, `SUBDOMAIN`, `WILDCARD`, `API_ENDPOINT`, `IP`, and `CIDR` rules. It does not evaluate `AssetType.URL` rules in either the exclusion or inclusion pass. The current test suite tests that URL rules are parsed, but does not test that URL-scope inclusions/exclusions actually affect `is_endpoint_in_scope()`.

Other important coverage gaps:
- `enforce_endpoint()` is not tested to raise for an unknown program or unknown endpoint.
- `enforce_asset()` is not tested to raise for unknown policy/asset.
- Wildcard matching compares `urlparse(url).netloc` (which can include a port) to a suffix. The behavior for explicit non-default ports needs explicit tests.
- Policy freshness, program status, policy revision and rules-of-engagement are not checked at the enforcement boundary.

Before reusing the component, tests must cover exact URLs, paths, ports, IP/CIDR, wildcard inclusion, explicit exclusions, redirects, malformed URLs, missing policies, stale policies and unknown assets. Exclusion precedence must hold for all supported asset types.

### 9.3 A second direct report submission API bypasses the approval service

`api/routers/revenue.py::POST /api/revenue/submit` accepts:
- `finding_id`;
- `platform`;
- `program`;
- `api_key` in the request body;
- optional arbitrary `evidence` dict.

It then directly calls `RevenuePipeline.submit_report()`. The route does not call the AutoSubmit review/approval workflow and does not verify a persisted per-finding approval record before submitting. The global authentication middleware provides an authenticated session for protected `/api/*` routes, but that is not the same as a separate explicit approval for this particular finding and report.

This means protecting only `cores/auto_submit/pipeline.py` would leave an alternate external submission path open. All external report submission must converge on one service-level approval guard. No route, voice command, agent or scheduler should call `RevenuePipeline.submit_report()` directly.

The voice `_submit_report()` method inspected in `cores/voice/advanced_commands.py` is only a spoken placeholder response and does not currently submit a report; do not treat it as an active direct submit path.

### 9.4 Scope and submit invariants — revised acceptance tests

Add these regression cases to the previous checklist:

**Scope enforcement**
1. Unknown program policy causes `ScopeViolationError` before any active request.
2. Unknown endpoint/asset decision causes a block, not a warning-and-continue.
3. URL-type inclusion rule is evaluated against the complete URL.
4. URL-type exclusion rule always overrides an inclusion.
5. Explicit port, scheme, path and redirect destination are checked against policy.
6. Stale/unverified policy cannot authorize active testing.
7. Verify every active validation/probe call path invokes the same mandatory gate; no secondary caller can call an HTTP adapter directly without an authorization decision.

**Submission**
8. `POST /api/revenue/submit` cannot invoke `RevenuePipeline.submit_report()` without the explicit persisted approval for the same finding, platform and report content.
9. Changing finding ID, platform, program, or report evidence after approval invalidates the approval or requires a fresh approval.
10. No automated caller can forge the approval context by passing `manual_approval=True` or `elite_bypass=True` in an ordinary payload.
11. The approval record must identify the authenticated reviewer, finding ID, report content digest, platform/program, timestamp and decision.
12. All submit entry points converge on the same protected method; direct calls to `RevenuePipeline.submit_report()` are not exposed to general application code without a valid authorization object.

## 10. Fourth-pass repository status

- Source ref reviewed: remote `main` at `4eb7acbeadabc099dc0bd57652e4a4645b488723`.
- The scope component exists but currently has fail-open unknown semantics, incomplete URL-rule evaluation, in-memory policies, and no production callsites found by code search.
- A direct authenticated `/api/revenue/submit` endpoint invokes external submission without the per-finding approval workflow.
- The voice submit command inspected is a placeholder and is not an active submission mechanism.
- The canonical local checkout remains unavailable in this environment. No source code or runtime stores were changed; no tests or live scans were run; no external submission was made.


## 11. Fifth-pass review — mounted validation API and evidence-free report submission

### 11.1 The validation API is mounted and accepts caller-supplied URLs

`api/main.py` includes `validation.router`. The router exposes `POST /api/validation/validate` and `POST /api/validation/batch`.

For `/validate`:
- The request accepts a caller-supplied `url`, method, headers, params, body, identity references or raw tokens, plus `endpoint_id` and `target_id`.
- The handler loads the referenced endpoint by ID, but the inspected code does not verify that the endpoint belongs to the supplied target ID or that `request.url` matches the endpoint's registered URL/host.
- It passes the caller-supplied URL to `ValidationLoopEngine.evaluate()`, which builds a `RequestSpec` and calls the request replayer.
- No call to `ScopeEnforcer` or verified program-policy check occurs before replaying the request.
- `VerdictHandler.process_verdict()` is called with `evidence_records=[]`; if the verdict is `confirmed`, it still creates a Finding. The Verdict row includes metadata and evidence-link labels, but this caller has not supplied captured Evidence records to the handler.
- When verdict status is confirmed and confidence is at least 0.6, the route also calls `generate_and_save_report()`.

For `/batch`:
- It fetches endpoints for a target and invokes the same `ValidationLoopEngine` without a verified scope policy.
- It calls the VerdictHandler with `evidence_records=[]`.
- The inspected code passes `target_id=0` to `process_verdict()` when persisting a batch verdict, rather than the endpoint's actual target ID. This is a separate persistence correctness defect to test and repair.

The route is protected by the application's session-auth middleware because it lives under `/api/*`, but session authentication does not authorize the specific program asset. Before any replay, the route must prove that the URL is bound to the exact endpoint and target and that the target is currently authorized by a verified program scope.

### 11.2 ReportGate is a confidence threshold, not an evidence/scope authorization gate

In `cores/validation/gate.py::ReportGate.admit()`, admission is:

`verdict.status == "confirmed" and verdict.confidence >= threshold`

The gate does not require:
- a verified scope policy;
- source/observation provenance;
- non-empty persisted evidence records;
- identity/resource ownership proof;
- a reproduction count tied to actual request/response records;
- a report approval.

Thresholds vary by vulnerability and can be tuned, but a high confidence score cannot substitute for authorization or evidence provenance. The gate's local acceptance statistics are internal admit/reject counts, not measured bounty-program acceptance.

### 11.3 RevenuePipeline itself has no approval/evidence precondition

The `RevenuePipeline.submit_report()` public method accepts only `finding_id`, `platform_id`, `program`, optional `evidence` and `api_key`. There is no approval token/record, reviewer identity, content digest, or authorization context in its method signature. The method creates a draft Report and immediately invokes `platform.submit()`.

The mounted `POST /api/revenue/submit` route calls this method directly.

The repository test `tests/test_revenue_pipeline.py::TestSubmitReport::test_submit_without_evidence` explicitly expects `submit_report()` to succeed with no evidence argument, using a mocked external platform. Therefore this is not merely an API route lacking an extra check: the lower-level submission service itself currently permits evidence-free submission.

**Required fix:** make the shared submission service require a persisted approval bound to the exact finding, platform, program and report-content digest; require minimum report evidence and scope verification; reject calls without those values. All callers should use this service. Existing unit tests must be updated to assert rejection when approval or evidence is absent.

### 11.4 API reachability confirmed

The source in `api/main.py` includes:
- `findings.router`;
- `validation.router`;
- `revenue.router`;
- `auto_submit.router`.

This confirms that the previously documented generic status-update, active validation, direct revenue submit, and auto-submit routes are wired into the main FastAPI application. The global middleware requires a valid user session for these protected API routes, but no independent per-program authorization or per-finding submission approval is enforced by that middleware.

### 11.5 Additional regression requirements

1. `/api/validation/validate` rejects a caller URL that does not exactly correspond to the endpoint and target records.
2. `/api/validation/validate` blocks unknown/out-of-scope programs before the first HTTP request.
3. `/api/validation/validate` cannot persist a confirmed Finding when zero Evidence records were captured.
4. `/api/validation/batch` enforces program scope for every endpoint and uses the endpoint's actual target ID.
5. `ReportGate.admit()` cannot alone authorize promotion; authorization/evidence invariants are checked separately at the persistence boundary.
6. `RevenuePipeline.submit_report()` rejects a call with no persisted per-finding approval, regardless of caller.
7. `RevenuePipeline.submit_report()` rejects missing/empty evidence and a report-content digest that differs from the approved digest.
8. The revenue API, AutoSubmit API, scheduled tasks and event listeners all converge on the same submission service guard.
9. Router tests prove all unauthenticated submissions are rejected and authenticated users still need the explicit approval action.

## 12. Current risk ordering after five source passes

**P0 — block before enabling further autonomous security work**
1. Scope enforcement is unused in the inspected production callsites and itself fails open for UNKNOWN.
2. `/api/validation/validate` accepts caller-controlled URLs and actively replays requests without verified scope.
3. Mock-backed Security Cycle validation can persist confirmed Findings.
4. The Findings API can directly set status to `confirmed`.
5. `RevenuePipeline.submit_report()` permits submission without evidence or per-finding approval; its mounted API route calls it directly.

**P1 — fix before treating findings as reliable**
1. Recon fallback fabrication and cross-target cache binding.
2. Attack-surface guessed ports/services presented as observations.
3. Confidence-only `ValidationPromoter` and `ReportGate` persistence/admission.
4. VerdictHandler can create a Finding from a confirmed verdict with an empty evidence-record list.
5. AutoSubmit routes and callers need a single queue-only automation path and audited approval service.
6. CATEYE context loss and SQLAlchemy Session sharing in parallel validation.

No item in this list proves past misuse or past external submission. These are source-level reachable capabilities and missing guards verified on remote `main`; no live request was executed in this review.


## 13. Existing human-approval infrastructure — what can be reused

There is an existing authenticated approval pattern in `api/routers/execution_queue.py`:

- `POST /api/execution-queue/{item_id}/approve` extracts the user/session token and derives `approved_by` from the validated session, not from the request body.
- It calls `core.execution_queue.driver.approve_and_execute()`.
- The driver only accepts an item in `waiting_human`, sets `payload.approved=True` and `payload.approved_by`, and then routes it to the executor.
- The driver contains a pre-execution mutating-action guard in `_run_platform_executor()`.

This is a useful pattern to adapt, but it is **not yet a complete report-submission approval system**:

1. `_MUTATING_ACTIONS` includes `submit_work`, `submit_pitch`, `submit_pr`, `submit`, etc., but not `submit_report`.
2. `_route_to_executor()` has no dedicated `revenue` / bounty-report executor route.
3. The payload stores `approved` and `approved_by`, but no approval timestamp, reviewer session/audit reference, exact report-content digest, platform/program binding or expiry.
4. An approval can therefore not be proven to apply to the exact report content that will later be submitted.
5. `api/routers/human_actions.py` is a read-only parser for `docs/FINAL_HUMAN_ACTIONS.md`; it is not an approval mutation API.
6. `cores/opportunity.live_pipeline.record_approval()` is an approval pattern for an opportunity/workspace lifecycle, not an approval bound to a bug-bounty report payload.

**Implementation recommendation:** adapt the existing Execution Queue human gate rather than create another independent approval service, but strengthen the item contract before routing report submissions:
- store a canonical report draft and SHA-256 digest;
- bind approval to `finding_id`, exact platform/program and report digest;
- record authenticated reviewer identity, server-side timestamp, decision and reason;
- make approval single-use and invalidate it when the report payload changes;
- require the executor to recompute and compare the digest immediately before `RevenuePipeline.submit_report()`;
- add `submit_report` as a mutating action and a dedicated Revenue executor only after these invariants are implemented;
- keep the scheduled/event-triggered paths limited to creating or updating `waiting_human` items.

Do not route through the current generic driver unchanged: `payload.approved=True` alone is too weak for a high-impact bounty disclosure.

## 14. Current state after six source passes

- Six documentation/source-review commits are now expected on `research/finding-yield-diagnostic-20261230` (verify compare before relying on this count).
- The review identified fail-open/unused scope enforcement, an actively reachable validation API without scope checks, mock-backed confirmation/persistence, direct status confirmation, confidence-only promotion, empty-evidence Finding persistence, direct evidence-free revenue submission, and a weakly bound existing human-approval mechanism.
- No local checkout, uncommitted agent work, local test results, or runtime state were available in this environment. No code or operational data was modified; no scheduler, backend, active scan, or external submission was run.
