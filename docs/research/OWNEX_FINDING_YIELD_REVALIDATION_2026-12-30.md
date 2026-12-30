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
