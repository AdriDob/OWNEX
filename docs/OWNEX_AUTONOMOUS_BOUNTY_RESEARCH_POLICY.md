# OWNEX Autonomous Public Bounty Research Policy

**Catalog snapshot:** 2026-12-31  
**Implementation:** `cores/opportunity/autonomous_bounty_policy.py`  
**Catalog:** `data/bounty_programs/autonomous_candidates.json`

## Objective

Prioritize public smart-contract bounty programs that OWNEX can investigate end-to-end without asking the user to create an account, complete KYC, obtain credentials, request access, or perform manual setup before the research begins.

The target outcome is a complete, evidence-backed report package for the user to inspect and submit manually. Account creation, identity checks, and submission belong after the package is ready, if the program requires them.

A published reward is not guaranteed income. A reward becomes income only after the program accepts the finding and the funds are actually paid.

## Mandatory selection gates

A program can be fully autonomous only when all of these are verified:

1. The program rules, scope, affected assets, exclusions, and payout terms are public.
2. The in-scope source code can be fetched without registration, credentials, an allowlist, or private repository access.
3. Required dependencies and the build/test toolchain are available without manual account setup.
4. The program permits local-fork reproduction and the permitted test environment is unambiguous.
5. Research can start without human registration, credentials, or manual approval.
6. Every reportable asset can be mapped to an exact deployed implementation and source revision.
7. Audit reports, known issues, prior disclosures, and exclusions can be reviewed before report preparation.

Unknown values are not treated as false, safe, or eligible. Unknown access or scope blocks autonomous intake; unknown buildability or partial source coverage limits the research status. Only `research_ready` counts as fully autonomous. `research_partial` permits analysis of accessible components but must never be presented as a complete autonomous finding/report pipeline.

## Candidate snapshot

The candidate catalog is a dated research snapshot, not a live eligibility guarantee. Re-fetch the program page, scope, repositories, dependencies, deployment records, and known-issue register before each run.

| Program | Reward structure | Payout | Research intake |
|---|---|---|---|
| Flux Finance | Critical: $25k minimum, up to $550k; High: $25k fixed; Medium: $10k fixed; Low: $1k fixed | USDC on Ethereum; no KYC | **First candidate, not fully cleared.** Public repository, but last observed update is 2023-02-07; buildability and source-to-deployment mapping remain unverified. |
| Metric OMM | Critical: $50k-$500k; High: $10k-$50k; Medium: $2.5k-$10k; Low: $1k fixed. Variable tiers are tied to funds directly affected. | USDC on Ethereum; no KYC | **Component-limited candidate.** Core pool, oracle, and known-issue repositories are public. Periphery documents a private `metric-core` submodule requiring read access. Do not claim complete periphery coverage or a credential-free full build. |
| SushiSwap | Critical: $20k-$200k; High: $5k-$20k; Medium: $1k-$5k; Low: $1k fixed | USDC through $100k; SUSHI may apply above that; no KYC | Watchlist only. Source repository and exact multi-chain deployment map are not yet verified in this catalog. |
| ICHI | Critical: $50k fixed; High: $20k fixed; Medium: $5k fixed; Low: $1k fixed | USDC through $10k; xICHI above that; critical payout distributed over six months; no KYC | Watchlist only. Source repository and source-to-deployment mapping are not yet verified. |

### Why Flux is first

Flux combines the strongest fixed stablecoin tiers in this initial set: USD 25,000 for High and USD 10,000 for Medium. Its repository is public, and the bounty permits local-fork testing. Its source README documents that the protocol is a Compound V2 fork, however, and the program excludes known Compound V2 issues. OWNEX must inspect the inherited code lineage and map every target deployment to the relevant implementation before treating a finding as reportable.

The public repository was last observed as updated on 2023-02-07 while the bounty terms were updated on 2026-12-04. This age gap is a verification task, not proof that the deployed code is stale or incorrect.

### Why Metric is second

Metric publishes higher minimums for Critical and High and pays in USDC without KYC. The reward for these tiers is calculated from directly affected funds and bounded by the tier floor and cap; it must not be recorded as a fixed amount.

Metric's core pool repository is public and includes Foundry tests and audit-version tags. Its periphery repository states that `lib/metric-core` is a private submodule requiring read access. OWNEX may research independently accessible components, but must mark periphery coverage incomplete until the dependency is actually accessible and buildable. Metric's public known-issue repository is mandatory input to duplicate/root-cause review.

## Ranking policy

Ranking is lexicographic, not based on headline maximum:

1. Autonomous research access and completeness.
2. Public source coverage and credential-free buildability.
3. Stablecoin payout across all relevant tiers.
4. No KYC requirement for payout.
5. Highest published flat reward.
6. Published minimum reward floors.

A dynamic reward floor is kept separate from a flat/fixed reward. A headline maximum never overrides an access blocker or missing source-to-deployment mapping.

## Report package contract

A candidate is not a report. Each finding must pass its own checks:

- Program and exact asset are in scope.
- Exact deployed bytecode/implementation is matched to a pinned source revision.
- The source and deployment records have hashes and provenance.
- Static-analysis output is only a lead, never proof.
- A local-fork PoC reproduces the actual security impact.
- Impact and severity match the program's accepted impact taxonomy and minimum conditions.
- Audit reports, prior issues, root-cause duplicates, and exclusions have been reviewed.
- The package contains the runnable test, command, environment, chain/fork block, logs, traces, state changes, and original evidence artifacts.

The package inventory requires these artifact kinds:

- `scope_snapshot`
- `source_snapshot`
- `deployment_source_match`
- `local_poc_test`
- `impact_trace`
- `known_issues_review`
- `severity_analysis`
- `reproduction_bundle`

Each artifact must have an ID, SHA-256, origin, and capture timestamp. A local PoC record must include a run ID and successful exit code. These metadata checks establish structural completeness only; they do not authenticate the truth of an artifact or replace inspection of its contents.

## Safety and workflow boundary

- No production probing or public-testnet testing when the program prohibits it. Use only the authorized local fork and public source material.
- Never ask the user to create a platform account merely to start source research.
- Never request or store the user's platform credentials as a prerequisite to research.
- Never submit a report, contact a project, claim a bounty, or make an external transaction automatically.
- Do not describe a draft or structurally complete package as accepted, report-ready, or payable until the evidence is reviewed against the full program terms.
- Preserve rejected hypotheses and reasons, but do not promote them into findings.
- Registration/KYC requirements for eventual payment are recorded separately from pre-research access requirements. The catalog currently marks researcher-country eligibility and payout usability from Argentina as **unverified** for all four candidates. That uncertainty does not stop public-source research; it must be resolved after the report package is prepared and before submission/payment is relied upon. The module's `post_report_manual_checks()` exposes these residual human checks without placing them in the autonomous research gate.

## Runtime use

Load the catalog with:

```python
from cores.opportunity.autonomous_bounty_policy import (
    assess_research_readiness,
    load_program_catalog,
    post_report_manual_checks,
    program_report_preflight_blockers,
    rank_programs,
)

programs = load_program_catalog()
for program in rank_programs(programs):
    print(program.program_id, assess_research_readiness(program))
    print(program_report_preflight_blockers(program))
    print(post_report_manual_checks(program))
```

The policy module performs no network requests and no scanning. A discovery worker must refresh the source evidence before acting on the catalog. The current catalog intentionally leaves Flux buildability and all source-to-deployment matches unverified; Metric remains component-limited; SushiSwap and ICHI remain blocked from autonomous intake until their public source maps are verified.
