# OWNEX V5.3 — Income Engine: one real-world opportunity, end-to-end

Agent D deliverable. Test suite: `tests/test_v53_income_opportunity.py`
(**6 tests, all green**). Fixtures: `tests/fixtures/v53_income_vuls_cvrf/`.
Run: `.venv/bin/python -m pytest tests/test_v53_income_opportunity.py -x -q`
→ 6 passed (~5.5s). `ruff check` clean. The Go-dependent test is
`skipif`-guarded when no `go` toolchain is present.

## 1. The opportunity

| Field | Value | Evidence |
|---|---|---|
| Platform | IssueHunt (discovered via `github_bounties` adapter) | live `fetch_opportunities()` run 2026-11-24 |
| Issue | [future-architect/vuls#777 — "Support CISCO CVRF repository"](https://github.com/future-architect/vuls/issues/777) | GitHub Search API + public issue page |
| Reward | **$30 USD** funded | IssueHunt Summary embedded in issue body: "Backers (Total: $30.00)" by `future-architect` (repo owner) |
| State | OPEN, 0 labels, 7 comments, created 2019-02-12, updated 2026-11-24 | Search API `state:"open"`, HTML page |
| Repo | `future-architect/vuls` — Go, GPL-3.0, 12,366★, default branch `master`, HEAD `184f72ed` | public repo page + `git ls-remote` |
| Task | Add support for Cisco CVRF XML as a vulnerability data source | issue body links a real CVRF sample |
| Payout rail | IssueHunt pays contributors after PR merge | [oss.issuehunt.io issue page](https://oss.issuehunt.io/r/future-architect/vuls/issues/777) |

### Why this one is verifiable without credentials

- The reward is **self-funded by the repo owner** and rendered publicly in
  the IssueHunt badge + summary block inside the issue body — no login
  needed to confirm "$30 Funded".
- The task's technical target is a **real public artifact**: the issue
  itself links `cisco-sa-20190212-nae-dos_cvrf.xml` on
  `tools.cisco.com`, fetched live (12,103 bytes) and committed as a
  fixture. It contains CVE-2019-1688, CVSSv3 base 7.7, product
  `CVRFPID-255985` = "Cisco Network Assurance Engine".
- Competition is real and counted: **1 open competing PR** (#2676,
  "fix(models): include Cisco CVSS v3/v4 scores" — verified OPEN via the
  public PR page; PR #2677 closed unmerged). Neither implements CVRF
  repository parsing, so the deliverable is differentiated, but the EV
  penalty is honestly applied by `estimate_task`/`autonomous_task_queue`.

## 2. Journey coverage (what the tests prove)

| Stage | Code path | Status |
|---|---|---|
| Discovery | REAL `github_bounties.fetch_opportunities()` output (frozen snapshot) → REAL `lp._to_live` sanitizer/converter → `LiveStore.upsert` | ✅ REAL data, REAL code |
| Eligibility | `lp.evaluate_eligibility` → catalog `IssueHunt`: argentina_compatible=yes, payment_method=platform_supported, requires_account=yes, no blockers | ✅ REAL code + catalog |
| Scoring | `lp.autonomous_task_queue` + `lp.score_opportunity` → score **79.0**, `FUNDING_BADGE_DETECTED`, `execution_authorized=false`, est. 12h / $18 AI cost / $12 net | ✅ REAL code |
| Workspace prep | `lp.prepare_execution` with snapshot-backed fetch stubs → `in_progress`, `approval_required=true`, competition signal `open_prs=1`, evidence pack (ISSUE.md/PLAN.md/opportunity.json) written | ✅ REAL code, SNAPSHOT inputs |
| Technical work | Real Go module: acceptance test installed first → `go test` **fails** (undefined) → parser added → `go test` **passes** on the real Cisco CVRF XML | ✅ REAL `go test` subprocess |
| Deliverable | `DELIVERABLE.patch` (new-file diffs) + `DELIVERY_MANIFEST.json` with sha256 of every file | ✅ REAL artifacts in tmp workspace |
| Human gate | `lp.record_approval` — negative proofs (evidence-free `submitted` rejected, `paid` transition rejected), approval recorded, **no submission performed** | ✅ REAL code |
| External states | `lp.record_external_status` submitted→accepted→paid with `simulated:true` evidence | ⚠️ SIMULATED transitions through REAL state machine |
| Payment evidence | `payment_trail.OpportunityTrail` walked DISCOVERED→…→OWED→VERIFICATION→PAID via REAL transitions; `record_payment` + `verify_payment_on_chain` | ⚠️ SIMULATED hash through REAL verifier |
| Revenue | `record_external_status("paid")` → RevenueLedger `paid` bucket → `PAYMENT_CONFIRMED` + `CAPITAL_AVAILABLE` events → `capital_available() == {"USD": 30}` → `economic_snapshot` proposal-only | ✅ REAL code |
| Persistence | `live_opportunities.json`, `payment_trails.json`, `economic_events.json`, `execution_queue.json` all under `OWNEX_DATA_DIR=tmp`; reload verified | ✅ REAL |

## 3. What was actually VERIFIED vs ASSUMED

**Verified live (2026-11-24, read-only, no credentials):**

- `github_bounties.fetch_opportunities()` emitted this opportunity with
  `reward=30.0` — the adapter's `$`-regex picked the IssueHunt-funded
  amount out of the issue body.
- Issue #777 is OPEN (Search API + HTML), unfunded-state-independent.
- IssueHunt funding block: $30.00, single backer = repo owner.
- PR #2676 is OPEN (public PR page state marker), #2677 closed.
- Repo HEAD `184f72ed3dbd49279b21971810893e1cfed6bb7b` on `master`
  (`git ls-remote --symref`).
- Real CVRF sample fetches and parses; parser extracts exactly the facts
  the issue quotes (CVE-2019-1688, 7.7, CVRFPID-255985).
- `go test` green on the deliverable (3 tests).

**Assumed / snapshot (frozen, labeled):**

- All GitHub/IssueHunt fields inside the pytest run come from
  `opportunity_snapshot.json` — real data captured at fetch time, **not**
  re-fetched per test run. api.github.com core REST was rate-limited
  (unauthenticated, 60/h) at capture time, so issue fields came from the
  Search API + HTML pages. Refresh before any real submission.
- `github_repo.open_issues` is `null` in the snapshot (not captured);
  the stub coerces to 0 — cosmetic field, not used in scoring.
- The workspace "clone" is a **scoped module skeleton**, not a vuls
  checkout — the full repo (~large) was cloned once during development
  for orientation but is not vendored.

**Simulated (never real):**

- Payment hash `0xV53FIXTURE…` and `simulated:true` external events —
  stand-ins for human submission, maintainer merge, and IssueHunt payout.
- `paid == advertised == $30` is the honest common case (IssueHunt pays
  the funded amount); the trail/ledger dedupe still proven (single
  `live:` payout → capital 30, never 60).

## 4. Eligibility evidence

`evaluate_eligibility` → `catalog:IssueHunt`:

- `argentina_compatible: yes` — IssueHunt pays via PayPal/bank
  internationally; no geo restriction in program terms.
- `payment_method: platform_supported` — payout handled by IssueHunt
  after merge, not by the maintainer directly.
- `requires_account: yes` — **HUMAN ACTION**: an IssueHunt account is
  required to claim; the agent cannot register.
- `requires_interview/experience/portfolio/assessment: no`.
- `blockers: []`.

## 5. Reward & payout evidence

- Advertised/funded: **$30.00 USD** — IssueHunt badge + summary block
  (public, embedded in issue body). Not a promise of payment; IssueHunt
  releases funds to the merged-PR author.
- Payout method: IssueHunt platform payout (PayPal or bank transfer per
  their contributor terms) — requires the human's IssueHunt account and
  payout details. **Blocked on human action.**
- Time estimate: pipeline heuristic says ~12h / $18 est. AI cost / $12
  est. net (score 79). Realistic human+agent effort for a first
  CVRF-parser PR is plausibly lower for the parser core but higher for
  maintainer review cycles on a 2019 issue with an active competitor.

## 6. What remains BLOCKED on human action

1. **IssueHunt account** — registration, payout details, KYC if any.
2. **Actual submission** — open a real PR to `future-architect/vuls`
   implementing `cvrf` repository support (the deliverable package in
   the test workspace is the starting artifact; it must be rebased onto
   real vuls layout — likely `cvrf/` or `contrib/` — and wired into the
   scanner's repository dispatch, which the snapshot does NOT cover).
3. **Maintainer merge** — external, unbounded latency; issue is from
   2019 and maintainer cadence is slow (last update 2026-11-24).
4. **Competition** — PR #2676 is open on adjacent scope; a faster or
   broader PR could absorb the bounty. First-mergeable-PR dynamics on
   IssueHunt favor speed.
5. **Real payment** — only IssueHunt can mark the bounty paid; the
   pipeline's `paid_verified` state correctly stays unreachable until a
   human supplies real evidence.

## 7. Bugs / gaps found (documented, NOT fixed — ownership rules)

1. **`IssueHuntAdapter` is dead code in practice** —
   `core/opportunity/adapters/issuehunt.py` calls
   `https://api.issuehunt.io/v1/bounties` which returns **HTTP 404**
   ("Something went wrong with the request.", verified 2026-11-24). The
   adapter always returns `[]`. IssueHunt opportunities only surface via
   `github_bounties` (GitHub search). Worth either fixing the endpoint
   or marking the adapter deprecated.
2. **`record_approval` undocumented precondition** — returns
   `{"error": "opportunity not prepared"}` unless
   `raw["execution"]["workspace"]` exists; callers must run
   `prepare_execution` first. Reasonable but only discoverable by
   reading source.
3. **`github_repo.open_issues` not captured in snapshot** — core REST
   rate limit; cosmetic.
4. **`_to_live` drops `raw`** — discovery-stage provenance must be
   re-attached manually (the test does this explicitly); a future
   improvement could carry a sanitized `provenance` sub-dict.
5. **Deliverable scope gap (honest)**: the `cvrf` parser is a standalone
   package; wiring it into vuls's scanner dispatch
   (`scanner/dispatch.go`, repository interfaces) is NOT implemented —
   that integration is part of the real PR work and is documented as
   remaining scope, not claimed as done.

## 8. Files created

- `tests/test_v53_income_opportunity.py` — 6 tests (discovery×2,
  technical×1, payment journey×1, honesty×2).
- `tests/fixtures/v53_income_vuls_cvrf/opportunity_snapshot.json` —
  REAL_DATA_SNAPSHOT of the live opportunity.
- `tests/fixtures/v53_income_vuls_cvrf/cvrf_pkg/` — the real Go
  deliverable (`go.mod`, `cvrf/cvrf.go`, `cvrf/cvrf_test.go`,
  `cvrf/testdata/cisco-sa-20190212-nae-dos_cvrf.xml` = real Cisco CVRF).
- `docs/v5.3/INCOME_OPPORTUNITY.md` — this document.

No existing source files were modified.
