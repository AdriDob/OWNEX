# OWNEX — Finding Yield Diagnostic & Recovery Plan

**Date:** 2026-12-30  
**Base reviewed:** `main` at `4eb7acbeadabc099dc0bd57652e4a4645b488723`  
**Purpose:** explain why OWNEX is producing hypotheses but few defensible findings, and define a safe, minimal recovery sequence.  
**Review type:** static GitHub source review only. The canonical local checkout at `/home/adriel/projects/Rastro` was not accessible in this session; no local tests or runtime jobs were executed. Re-check local truth before implementation.

## Executive diagnosis

OWNEX has useful real components — ReconRunner, Endpoint inventory, OffensiveEngine, ValidationBridge, ValidationEngine, evidence/report code, target-auth resolution, and learning components — but they are not yet connected into one evidence-preserving security research path.

The main problem is **not a lack of vulnerability names, payloads, or LLM calls**. It is a broken conversion from a real asset and a concrete observation into an executable, authorized experiment, then into reproducible evidence.

The reviewed code contains five root causes:

1. **A scheduled duplicate Security Cycle can use synthetic inputs and synthetic validation, then persist the synthetic result as a confirmed Finding.** This is the most urgent integrity defect.
2. **The actual CATEYE scheduler has a second independent pipeline.** It generates hypotheses from sparse endpoint metadata and then drops much of the available context before calling the validator.
3. **The declared scope-check stage is not called by the actual ScanScheduler loop.** The cycle job also constructs `scope=[target]` from a target domain rather than loading a verified bounty-program scope record.
4. **Several independent hypothesis/validation/promotion paths coexist** (`cores/cycles/stages`, `core.validation`, `core.http_probe`, `cores.validation`, `cores.engine.hypothesis`). Their outputs and status semantics differ.
5. **Tests verify that stages return a dictionary, not that they use real evidence.** The E2E test can pass while a pipeline returns fabricated endpoints and fabricated confirmed vulnerabilities.

This creates a high-volume / low-yield loop: generic hypotheses are generated, validators often receive insufficient context, and the system has weak reasons to distinguish “suspicious”, “tested”, “reproducible”, and “accepted by a bounty triager”.

**Conclusion:** OWNEX is currently stronger at producing candidate labels than at proving security-impacting behavior. Fix evidence integrity and context continuity before expanding models, payload catalogs, or scanner count.

---

## 1. P0 — Synthetic Security Cycle can manufacture confirmed findings

### 1.1 It is wired into the scheduler

- `api/lifespan.py` initializes and starts both the legacy `ScanScheduler` and the ORION `CoreScheduler`.
- `api/lifespan.py` registers jobs returned by `core.scheduler.jobs.get_all_jobs()`.
- `core.scheduler.jobs.get_security_jobs()` registers `security_cycle_advance`, handler `core.cycles.tasks:advance_security_pipeline`, cron `30 * * * *`.
- `core/cycles/tasks.py::advance_security_pipeline()` picks up to two active targets whose hosts resolve, then calls `SecurityCycle.run_pipeline()`.
- It passes `scope=[target]`; that is a target-name/domain value, not proof that the asset is covered by a current bounty program.

The schedule comment says “every 30 minutes”, while `30 * * * *` actually means once per hour at minute 30. This is a secondary scheduling/documentation mismatch.

### 1.2 Recon stage manufactures fallback assets

`cores/cycles/stages/recon_executor.py`:

- If the cached engine and DB contain no endpoint data, `_discover_endpoints()` returns a fixed list of generic API routes such as `/api/v1/users/{id}`, `/admin/users`, `/uploads` and `/graphql`.
- `_discover_subdomains()` does not enumerate subdomains; it returns preset names (`www`, `api`, `dev`, `staging`, `admin`, etc.).
- `_detect_tech_stack()` returns a representative hard-coded stack (React, Express, PostgreSQL, Redis, AWS, Docker, etc.) when no detected data is available.

These are test/demo fixtures, not recon results. Yet the stage reports `completed` and includes them in its details.

### 1.3 Attack surface stage guesses ports and services

`cores/cycles/stages/attack_surface_executor.py`:

- `_scan_ports()` infers ports from endpoint URLs and adds default web ports even without observed socket results.
- It marks 80/443 as `open` and 8080/8443 as `filtered` based on defaults.
- `_identify_services()` maps guessed port numbers to services.

A default guess must never be represented as an observed open port or a detected service.

### 1.4 Hypothesis stage converts technologies/services into vulnerability claims

`cores/cycles/stages/hypothesis_executor.py` creates hypotheses from technology and service names. Examples include “Redis Unauthenticated Access”, “MySQL Database Exposure”, WordPress plugin vulnerabilities and Django DEBUG exposure without a version, a confirmed port, an actual response, or proof of the relevant condition. It also adds generic endpoint hypotheses.

A technology fingerprint may guide investigation; it is not evidence that a vulnerable component/version or insecure configuration exists.

### 1.5 Validation stage fabricates both responses and verdicts

`cores/cycles/stages/validation_executor.py`:

- `_validate_hypothesis()` always logs “Using mock validation” and calls `_mock_execute_steps()` and `_mock_verdict()`.
- The mock step generator assigns preset HTTP statuses, response bodies, response sizes and timings. For example, it fabricates an IDOR body containing an administrator's email/role, an XSS script reflection, an SQL error or a JWT-like access token.
- The mock verdict maps IDOR, XSS, SQLi, auth bypass, injection and misconfiguration to `confirmed` with fixed confidence values.
- `execute()` calls `_persist_findings()` for those “confirmed” results.
- `_persist_findings()` creates a real DB `Finding` with `status="confirmed"`, and even creates a fallback Target if necessary.

This is a critical evidence-integrity defect: if the scheduled Security Cycle runs this executor, synthetic demonstration output can be persisted as an actual confirmed Finding. This review does **not** claim such records have already been written; the path and scheduler registration are present in the reviewed source.

### Immediate containment

- Disable or remove only the scheduled `security_cycle_advance` job from production scheduling until its production path is real and scope-gated. Do not stop unrelated ORION jobs.
- Keep deterministic fixtures only in explicit tests/demo mode. A fixture must carry unforgeable-in-the-pipeline provenance such as `source_kind="fixture"` and must be rejected by production promotion.
- Production validation with no real validator, no live request/response evidence, or no verified scope must return `blocked` / `inconclusive`, never `confirmed`.
- Recon/AttackSurface fallback should return an honest empty/partial result with a reason, not representative assets that look discovered.
- Do not silently switch from a real validation error to a successful mock fallback.

---

## 2. P1 — The real CATEYE scheduler loses the evidence needed for useful tests

The second path is the legacy `api/scheduler.py::ScanScheduler`, started separately by `api/lifespan.py::_init_scheduler()`. It performs actual ReconRunner work (Subfinder, Katana, Wayback, HTTPX, Nuclei, etc.) and persists endpoint records.

This path is useful, but the current hand-off to validation is too lossy.

### 2.1 Hypothesis input is thin

`ScanScheduler._stage_hypothesis()` calls `generate_hypotheses()` with one endpoint at a time and fields including ID, path, method, parsed metadata and risk score. When no hypothesis is returned, `_path_based_hypothesis()` may infer a type from URL strings such as `/graphql`, `/admin`, `/login`, `/upload`, `/redirect`, or ID-like path fragments.

Path patterns are a useful routing hint, but they are not a positive vulnerability signal.

### 2.2 The auto-validation bridge drops endpoint context

`ScanScheduler._stage_auto_validate()` constructs each endpoint input with only:

- `path`
- `method`
- `host`
- `target_id`

It does not pass the full request/response capture, query/body parameters, API schema, identity references, ownership relationship, response sample, or scope asset reference.

`core/validation/bridge.py::from_hypothesis()` then fills unknown parameter values with the literal `"FUZZ"`, starts with empty headers, and guesses whether auth is needed from text in a rejection explanation. The validator therefore receives a weak or invented request context instead of the real request that was observed.

This particularly damages IDOR/BOLA, mass assignment, authentication/authorization, GraphQL, business-logic and multi-step workflow findings, where the principal signal is a relationship between roles, identities, resources and state transitions.

### 2.3 Batch validation shares a SQLAlchemy Session across worker threads

`ValidationBridge.validate_batch()` uses a `ThreadPoolExecutor(max_workers=4)` and passes the same `session` object to each worker's `validate_endpoint()`. SQLAlchemy Session objects are not safe to share concurrently across threads. This can create flaky persistence, transaction interference or exceptions during promotion.

Use one session per worker/task or run the DB-writing stage sequentially; never share one Session concurrently.

### 2.4 Scope-check is declared but not in the execution loop

`api/scheduler.py` has a `scope_check` interval in `STAGE_INTERVALS` and a docstring that lists a SCOPE_CHECK stage, but the inspected `_run_pipeline()` loop invokes discover, recon, hypothesis, auto_validate, promote, validate, report and ai_bounty. No `_stage_scope_check` method or invocation was found in that scheduler path.

A per-target cooldown and a target being in the DB are not authorization. Every active validator must require a verified program scope/asset record before sending a probe.

---

## 3. P1 — Multiple competing engines make evidence and status semantics inconsistent

The repository contains several paths capable of producing or promoting findings:

| Path | Role | Current concern |
|---|---|---|
| `cores/cycles/stages/HypothesisExecutor + ValidationExecutor` | Scheduled Security Cycle job path | Synthetic recon and synthetic confirmed validation |
| `api/scheduler.py` + `core.validation.bridge` + `core.validation.engine` | Actual CATEYE path | Real probing exists, but scope/context continuity is weak |
| `core.pipeline.hypothesis_bridge` + `core.http_probe.engine` | Promote path from endpoint hypothesis IDs | Infers vuln type from path/params and probes separately; needs unified provenance/scope gate |
| `cores.validation.loop_engine` + `VerdictHandler` | Re-validation of open high/critical Findings | Receives empty `endpoint_signals`, headers and params in the inspected caller |
| `cores.engine.hypothesis.HypothesisEngine` | ROI/hypothesis API | Separate heuristic hypothesis path; optional LLM disabled by default in the inspected route |

Do not build another orchestrator or rewrite these domains independently. First designate one canonical path for live security research, one canonical validator, one evidence bundle contract and one promotion/status contract. Other routes should call that path or become explicitly test/demo-only.

The architecture map already warns that `core/` and `cores/` have divergent ownership; any cleanup must respect the canonical map and local agent work. Do not bulk-delete or move files based on names.

---

## 4. P2 — Confidence is not yet a calibrated finding probability

Examples from reviewed source:

- `core/offensive/triager.py::TriagerSimulator` calculates acceptance probabilities from completeness, reasoner confidence and severity. It is a heuristic estimate, not a calibrated probability of Immunefi/HackerOne/etc. acceptance.
- `core/validation/evidence_confidence.py::ConfidenceEngine` counts generic signal matches and computes a score; response status/body-size changes and SQL-looking words can contribute even without demonstrated impact.
- `core/validation.promoter.ValidationPromoter` uses a score threshold to create a Finding record. The score alone cannot establish authorization, exploitability or bounty eligibility.
- `core/offensive.reasoners.BaseReasoner` stores outcome history and confidence multiplier in memory. The shown feedback path uses automated `should_promote` as the “confirmed” outcome rather than verified triage/payout results, so this is not durable learning from real outcomes.

Required semantic separation:

1. `hypothesis` — a testable explanation, not a finding.
2. `candidate` — hypothesis with a concrete asset, endpoint/code location and experiment plan.
3. `tested` — the authorized experiment actually ran and produced raw observations.
4. `reproducible` — repeated controlled runs reproduce the security behavior.
5. `validated_local` — security impact and root cause are demonstrated locally/on a permitted local fork.
6. `report_ready` — scope, duplicate/known-issue, evidence, impact and report quality gates pass.
7. `submitted`, `accepted` / `duplicate` / `informative` / `rejected`, `reward_awarded`, `paid` — external platform states, each with its own evidence.

Never map “score >= x”, “HTTP 200”, a status/body-size change, a test fixture, or an LLM statement directly to `confirmed` or `paid`.

---

## 5. What will actually improve finding yield

The priority is better context and better experiments, not more generic hypotheses.

### 5.1 Preserve a complete, redacted observation record

For each endpoint/operation, keep:

- exact target asset, source URL, acquisition time and source tool;
- verified program ID + exact scope asset/pattern + policy snapshot/hash + authorization state;
- method, normalized route, query parameter names/types, JSON/form body schema, content type;
- response status, safe/redacted headers, bounded response body sample/hash, timing, redirect behavior;
- authentication context references (anonymous, account A, account B, role/admin), with secrets held in the vault and never copied into logs or evidence bundles;
- API schema/OpenAPI/GraphQL operation where available;
- technology product **and version** only when supported by response/source evidence;
- source-code repository, commit SHA, deployed program/version/address and audit references for code-review targets;
- relationships between resources, owning user/tenant, and relevant workflow state where known.

Do not store raw credentials or private user data in a Finding. Store vault references and redacted observations.

### 5.2 Build hypotheses from concrete signals and security boundaries

Priority classes for web/API targets:

- BOLA/IDOR and tenant isolation using two controlled identities and a resource ownership matrix;
- function-level authorization and role/permission matrix;
- mass assignment and server-side state transition validation;
- business-logic abuse across multi-step workflows, refunds, credits, invitations, approvals and state changes;
- GraphQL object/field authorization and query cost controls, subject to safe program rules;
- SSRF only with a controlled canary/owned callback endpoint and explicit scope permission;
- file upload/path handling and parser boundaries using benign local fixtures.

For code-visible targets (Solidity, Rust/Anchor, Cosmos/Substrate, backend APIs):

- pin source commit and map to deployed/in-scope asset;
- build call graphs for user-controlled input to state-changing operations;
- enumerate trust boundaries, roles, account constraints and asset flows;
- test invariants, arithmetic boundaries, replay/idempotency, cross-program/cross-contract invocation and upgrade/config surfaces;
- compile and run unit/integration tests or a local fork where the program permits it;
- reconcile every candidate with audit and known-issue exclusions before report preparation.

Use the LLM as a code-reading challenger and experiment designer. It should return file/line/commit references, preconditions, attacker control, proposed local test, expected invariant, alternative explanations and falsification criteria. A model-generated vulnerability name is never a finding.

### 5.3 Use differential experiments instead of generic payload spraying

A useful test must define:

- principal/control identity and expected permission;
- baseline request and expected behavior;
- controlled variation (other account, other tenant, role, object ID, state, boundary value);
- actual requests and responses with redaction;
- expected vs observed result;
- repeated reproduction (normally at least 2 of 3 runs where applicable);
- demonstrated impact, not a mere anomaly;
- safe stopping condition and request budget.

For IDOR/BOLA, use two test accounts with intentionally separate resources. For SSRF, use a controlled callback that we own. For Web3, reproduce on a local fork or local harness only. No unauthorized production exploitation, public-testnet testing where prohibited, DoS, credential attacks or uncontrolled callbacks.

### 5.4 Require an EvidenceBundle before promotion

Each evidence bundle should carry:
- target/program/scope asset identity and verification reference;
- hypothesis ID and source provenance;
- pinned app/source version or code commit;
- baseline and test request/response records, redacted, hashed and timestamped;
- identities/roles used as vault references;
- actual execution log and tool version;
- reproduction attempts and result;
- impact proof / affected security boundary;
- alternative explanations and falsification results;
- known issue / audit / duplicate review;
- severity rationale mapped to the program's published rules;
- limitations and missing evidence.

Promotion should be denied if scope is unknown, provenance is simulated, the experiment did not execute, there is no security-impact evidence, or the PoC cannot be reproduced.

---

## 6. Implementation order — minimal and measurable

### P0 — Protect finding integrity (first patch)
1. Quarantine the scheduled mock-backed `security_cycle_advance` route from production until it no longer runs fake recon/validation or writes Findings.
2. Make mock fixtures explicit and test-only. If a production dependency is unavailable, return `blocked` / `inconclusive`, not synthetic success.
3. Remove the fallback that creates a DB `Finding(status="confirmed")` from mock verdicts.
4. Ensure all existing/alternate promotion routes reject `source_kind=fixture|mock|simulated`.
5. Add a regression proving that a fixture-generated “confirmed” response can never create a persisted confirmed Finding.
6. Add a regression proving that a missing validator or missing evidence cannot be promoted.

### P1 — Scope and runtime route
1. Require a verified program/scope object before any active probe. A target row or `scope=[target_domain]` is not sufficient.
2. Wire the scope gate into every active validation entry point, not only a docstring or scoring field.
3. Make the canonical live path explicit. Avoid two independent scheduled pipelines for the same security work. Prefer the actual CATEYE ReconRunner/ScanScheduler as the live scanner and let the Work Cycle layer expose status/reporting rather than independently fabricate or scan.
4. Keep manual/local research (e.g. Obyte source clone or Raydium local fork) as a separate mode with pinned source and no public-network testing.
5. Fix `ValidationBridge.validate_batch()` so the SQLAlchemy Session is not shared across its worker threads.

### P1 — Preserve evidence/context
1. Extend the normalized Endpoint/Observation record rather than creating a second unrelated endpoint database.
2. Preserve parameters, response samples, API schema, auth-context references and resource relationships from recon into the hypothesis and validation bridge.
3. Pass real parameter names/values/types and identity references to the validator; never fill absent values with `FUZZ` and then treat that as a meaningful experiment.
4. Keep secret values in the credential vault; store only reference IDs in candidates/evidence.

### P2 — Improve hypothesis and experiment quality
1. Deduplicate the multiple reasoner families behind the existing canonical bridge; avoid another engine.
2. Use concrete signals (captured API behavior, two-identity ownership matrix, exact deployed source version, code call graph and invariant analysis), not technology labels or endpoint names alone.
3. Generate a small number of falsifiable hypotheses, rank them by proof feasibility and realistic individual bounty EV, and allocate more local test time to the strongest ones.
4. Add targeted hypothesis families for business logic, tenant isolation, authz, state transitions, API schemas, smart contracts and protocol invariants.
5. Make static analysis, source-aware LLM review and dynamic tests complement each other; each output must point to real files/lines or observed HTTP traces.

### P2 — Learn from real outcomes
Use triage results and real payout evidence:
- accepted;
- duplicate / known issue;
- informative / out of scope;
- rejected / not applicable;
- reward amount awarded;
- payment processed / received.

Do not train a success model on the internal confidence score as if it were an external acceptance. Store the platform, program, asset, vulnerability class, severity, evidence quality, time spent, result and payout separately.

### P3 — Measure yield, not activity

Track the funnel per program and per research hour:

`authorized assets → real observations → context-complete endpoints/code paths → testable hypotheses → experiments actually run → reproducible security impacts → report-ready → submitted → accepted → paid`

Useful metrics:
- hypotheses per endpoint (too many generic ones is a warning);
- share of hypotheses with a concrete source signal and falsification plan;
- experiment execution rate and inconclusive rate;
- reproducibility rate;
- validated findings per research hour;
- duplicate / N/A / out-of-scope rate;
- triage acceptance and award rate by vulnerability family/program;
- time from target selection to first reproducible proof;
- actual payment latency and net payout.

Do not optimize for total hypotheses, total “confirmed” DB rows, generic confidence percentages, or maximum theoretical program bounty.

---

## 7. Acceptance tests for the recovery

The repair is not complete until all tests below pass in an isolated test database and with the scheduler disabled unless the test explicitly exercises a fake scheduler clock:

1. Empty recon data produces zero discovered endpoints/subdomains/technologies; no mock fallback leaks into production results.
2. Guessed/default ports are labelled unknown/unobserved and cannot create service hypotheses.
3. No mock or fixture validation path can persist a `Finding(status="confirmed")`.
4. A production validation without a verified scope object is blocked before any HTTP request.
5. Out-of-scope host, redirect, IP, alternate port and subdomain are blocked before active probing.
6. A real, explicitly authorized local test app with two accounts can produce one known BOLA/IDOR control finding; a correctly isolated account must not.
7. Same request with the same identity and a different resource ID does not automatically count as IDOR unless another account's protected data/action is actually exposed.
8. SQL-looking text, status-code changes, body-size differences and timeouts alone cannot promote a finding.
9. Reproduction evidence records exact requests/responses and repeats the control experiment.
10. ValidationBridge preserves parameters, body schema, response context and vault identity references.
11. DB sessions are never shared across concurrent worker threads.
12. Finding lifecycle distinguishes hypothesis, tested, reproducible, validated_local, report_ready, submitted, accepted, duplicate, rejected, reward_awarded and paid.
13. Existing alternate promotion routes enforce the same provenance, scope and evidence contract.
14. End-to-end test asserts actual input provenance, executed test count, evidence content and absence of mock artifacts. It must not merely accept any of completed/skipped/failed.
15. Existing behavior outside security research (WorkBank runtime, Investment Lab, Twyne, scheduler jobs unrelated to security) remains unchanged.

Tests must use local fixtures/mocks for the test application, but those fixtures must be explicitly marked and must never be confused with real bounty findings.

---

## 8. Required first implementation hand-off

The first implementation PR should be small and limited to:
- the scheduled mock Security Cycle containment;
- production-vs-fixture provenance enforcement at the Finding promotion boundary;
- regression tests proving fake findings cannot be persisted;
- exact runtime wiring/feature status documentation.

Do not attempt the broad P1/P2 architecture improvements in the same PR. After containment is locally proven, implement scope gating and data-context continuity as separate reviewed patches.

**Do not merge or modify `main` automatically. Do not run the scheduler or mutate operational stores during implementation verification. Do not submit external reports.**

## Source files inspected

- `api/lifespan.py`
- `api/scheduler.py`
- `core/scheduler/jobs.py`
- `core/scheduler/scheduler.py`
- `core/interfaces/scheduler.py`
- `core/cycles/tasks.py`
- `core/cycles/security.py`
- `cores/cycles/stages/recon_executor.py`
- `cores/cycles/stages/attack_surface_executor.py`
- `cores/cycles/stages/hypothesis_executor.py`
- `cores/cycles/stages/validation_executor.py`
- `cores/engine/hypothesis/engine.py`
- `cores/engine/hypothesis/generators.py`
- `core/offensive/engine.py`
- `core/validation/bridge.py`
- `core/validation/engine.py`
- `core/validation/evidence_confidence.py`
- `core/validation/promoter.py`
- `core/pipeline/hypothesis_bridge.py`
- `core/http_probe/engine.py`
- `cores/validation/loop_engine.py`
- `tests/test_e2e_security_pipeline.py`
- `docs/architecture/CANONICAL_COMPONENTS.md`
- `.ai/AGENT_CHARTER.md`
- `.ai/OWNEX_PROJECT_CONTRACT.md`
- `.ai/COMPLETED_FEATURES.json`

