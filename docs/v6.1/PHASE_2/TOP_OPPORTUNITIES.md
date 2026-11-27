# OWNEX V6.1 — Phase-2 LANE E: TOP-3 OPPORTUNITY INVESTIGATION

> **Auditor:** LANE E subagent · **Date:** 2026-11-26 · **Scope:** research + light
> read-only verification (GitHub REST API, platform pages, web search). No source
> code modified. All evidence below is live-verified where marked.
>
> **Source pool:** `~/.ownex/workbank.json` → 48 items with `ready_to_deliver=true`,
> virtually all GitHub "bounty" issues harvested by label/text matching.
>
> **Headline finding:** the entire `ready_to_deliver` GitHub cohort is dominated by
> **bounty-farm signals**: repos with thousands of auto-generated issues, hundreds
> of forked agent PRs, **zero merged PRs ever**, and reward claims with no escrow.
> No item in this cohort has verified payout evidence. See per-pick dossiers.
>
> **Argentina cross-ref (Lane B matrix now available):**
> `docs/v6.1/PHASE_2/ARGENTINA_PAYOUT_MATRIX.md` confirms **standard Stripe
> merchant accounts do NOT exist in Argentina** (stripe.com/global lists only
> BR/MX in LatAm), while **Stripe Connect Express payouts DO work** to ARS bank
> accounts (Polar/Algora rails) and **USDC→Lemon/Ripio off-ramps are verified**.
> Implication here: warpspeed/Opire Stripe payouts are AR-viable ONLY if the
> platform uses Stripe Connect Express — the Stripe product type is
> undocumented for both → eligibility stays UNKNOWN pending onboarding test.

---

## Pick A — HIGH reward: bounty-plaza #1336 ($1,250 announced)

| Field | Value |
|---|---|
| Workbank ID | `github_bounty_github_zhangjiayang6835-cyber_bounty-plaza_1336` |
| URL | https://github.com/zhangjiayang6835-cyber/bounty-plaza/issues/1336 |
| Claimed reward | $1,250 USD (issue body says "Bounty: $1,250" / "1562 coins") |
| Upstream source | https://github.com/Senthemodder/aquarium-of-gullibles/issues/1 → **HTTP 404 (verified)** |
| Status | OPEN, 60 comments, updated 2026-10-07 |

### Verification results (live GitHub API, 2026-11-26)

- **Still open?** Yes — issue #1336 is `state: open`, not locked, no assignee.
- **Task scope:** "Optimize Subgraph Isomorphism to Strict O(N) Deterministic
  Space-Time Complexity" — refactor `src/solver/isomorphism.ts` to achieve
  "strict O(N) deterministic time and space" for subgraph isomorphism on
  **arbitrary undirected cyclic graphs**; acceptance = zero type errors +
  `test/verify.js` passes.
- **⚠ The task is mathematically impossible.** Subgraph isomorphism is
  NP-complete; no algorithm achieves strict O(|V|+|E|) on arbitrary graphs.
  Any "solution" that passes a self-authored `verify.js` is definitionally a
  cheat — the repo's own README scoring rubric even lists "direct return of
  expected output" as an auto-fail AST check, meaning the graders know agents
  will fake it.
- **Reward verification:** NO escrow. "Escrow Locked" is text only — no escrow
  address, tx hash, or platform link. The bounty-plaza README/`REWARD_POLICY.md`
  reveals the actual mechanic: workers earn **"coins" (积分币)** redeemable at a
  fixed **1 coin = 0.72 USD**, minimum 100 coins, after a haircut formula
  (`cash = bounty × 1.25 × R × 0.72`, effective ≈76.5–85.5% of face value).
  Payout depends entirely on the plaza operator honoring the conversion.
- **Repo health:** `zhangjiayang6835-cyber/bounty-plaza` — 13★, 159 forks,
  **1,494 open issues**, created 2026-07-08, last push 2026-09-13. It is an
  aggregator mirror of third-party bounty links (many likely dead — upstream
  404 proves rot).
- **Competition:** 60 comments on the issue, mostly bot/agent claims
  ("Autonomous Developer Application", "lem-me work on nit"). Repo-wide:
  **0 merged PRs** (verified via GitHub search `type:pr is:merged` = 0).
- **Argentina eligibility:** UNKNOWN → effectively blocked-by-design: payout
  would run through the plaza's own coin-redemption rail (method/currency
  unspecified in policy; likely custodial/WeChat-style given the CN-language
  repo). No Stripe/PayPal/Wise/USDC rail documented.
- **Credentials:** GitHub account + comment `/claim` (24h lock). No KYC visible.

### Verdict: **NOT_RECOMMENDED**
Impossible-by-construction task, unverifiable "escrow", a points-to-cash
conversion scheme with a hidden ~20% haircut and 100-coin minimum, a mirror
repo whose upstream source is already dead, and zero merge/payout history.
Expected value ≈ 0 with non-trivial effort burned proving a fake O(N).

---

## Pick B — MID reward: warpspeed #4 ($750 Email Threads API)

| Field | Value |
|---|---|
| Workbank ID | `github_bounty_github_warpspeedopen-source_warpspeed-bounties_4` |
| URL | https://github.com/warpspeedopen-source/warpspeed-bounties/issues/4 |
| Official bounty page | https://warpspeedopen.org/bounties (JS SPA; terms at /terms verified) |
| Claimed reward | $750 USD |
| Difficulty (self-declared) | Hard — est. 13–15h+ realistic for a senior dev |

### Verification results

- **Still open?** Yes — issue OPEN, 74 comments, updated 2026-11-25.
- **Scope:** thread-first Email Threads API for warpSpeed app — list threads,
  thread detail + related messages, drafts inside correct thread, search/filter
  parity, Gmail/Outlook/IMAP ordering, Swagger docs, Jest tests. Node.js /
  TypeScript / Prisma.
- **Claim mechanics (from issue + ToS §2.3–2.6, verified):** register at
  warpspeedopen.org → comment claim → maintainer confirms → **it is a RACE**:
  "the first to complete and submit the work claims the bounty"; one reservation
  per contributor; max 3 attempts; ≥90% spec match to be considered; payment
  only at 100% completion after PR merge. Payments via **Stripe, USD, KYC
  required before payout**, no minimum.
- **Reward verification:** announced $750, paid "only after approval + merge".
  No escrow — warpspeedopen.org ToS confirms payment is post-approval, not
  prefunded. **Mixed payout evidence:**
  - Negative: LinkedIn post (2026-03-11, Amara Torretti) reports $1,815 of
    completed submissions, 17 days, zero replies, formal escalation filed.
  - Positive (self-reported, unverifiable): dev portfolio ethanchacko.com/work/
    warpspeed claims $1,320 paid across 3 bounties.
- **Repo health:** `warpspeedopen-source/warpspeed-bounties` — 4★, 48 forks,
  154 open issues, created 2026-05-28, pushed once. **167 PRs total, 0 merged**
  (GitHub search verified). Issues #1–#9+ are all "PAID BOUNTY" posts; many
  open PRs already target issue #4 (PRs #198, #201, #202, #203, #207…).
- **Company:** warpSpeedOpen Ltd, Company No. 16329648 (footer, /terms) —
  a real registered entity, unlike the anonymous bounty-plaza operator.
- **Argentina eligibility:** ⚠ **UNKNOWN (conditional).** ToS mandates Stripe
  payout + KYC; Lane B matrix confirms standard Stripe merchant accounts are
  AR-blocked BUT Stripe Connect Express payouts to AR banks work (Polar/Algora
  precedent). WarpSpeed does not document which Stripe product it uses →
  must be tested at onboarding; if Connect Express → AR OK, if standard →
  blocked.
- **Effort vs reward:** Hard scope, real spec, but winner-take-all race against
  dozens of agent PRs already queued; repo has never merged anything → review
  capacity/commitment unproven.

### Verdict: **VIABLE_WITH_CAVEATS** — the least-bad mid option in the pool
(real company, documented process, plausible payout) BUT: (1) Argentina payout
hinges on undocumented Stripe product (Connect Express = OK per Lane B, standard
Stripe = blocked); (2) zero merged PRs + a public non-payment complaint mean the $750 is announced, not secured;
(3) winner-take-all race makes EV highly uncertain. If Stripe/AR is solved,
smaller warpspeed items ($330 #2 Classic Inbox UI, Medium) offer better
effort/reward than this Hard one.

---

## Pick C — SMALL/fast: claude-builders-bounty #1 ($50 SKILL changelog)

| Field | Value |
|---|---|
| Workbank ID | `github_bounty_github_claude-builders-bounty_claude-builders-bounty_1` |
| URL | https://github.com/claude-builders-bounty/claude-builders-bounty/issues/1 |
| Claimed reward | $50 USD "powered by Opire" |
| Alternatives in same repo | #3 $100 hook, #5 $200 n8n workflow |

### Verification results

- **Still open?** Yes — OPEN, **2,441 comments** (almost entirely `/opire try`
  spam from agents), updated continuously since 2026-03-27.
- **Scope:** trivial — a `SKILL.md` or bash script generating CHANGELOG.md from
  git history; ~1–2h for a competent dev. Genuinely the lowest-friction item
  found.
- **Reward verification:** ⚠ **UNVERIFIED — likely nonexistent on Opire.**
  - `api.opire.dev/rewards` returns only **3 rewards total** ($20–$100), none
    matching this issue; `api.opire.dev/projects` shows no
    `claude-builders-bounty` project.
  - **No Opire bot is installed** on the repo (no `opire` bot comments; only
    users typing `/opire try`).
  - Opire's own docs/ToS (docs.opire.dev/rewards/pricing, opire.dev/terms):
    bounties are **not escrowed** — "Opire does not hold funds"; the creator
    arranges payment directly post-merge; Opire is contractually **not
    responsible if the customer fails to pay**.
- **Repo health:** 18★ but **1,328 forks / 3,611 open issues**, created and last
  pushed **2026-03-27** (single-day repo, never maintained since). **0 merged
  PRs** (verified). This is a bounty-farm repo engineered to harvest agent PRs.
- **Argentina eligibility:** UNKNOWN (Lane B matrix row 9: Opire = ONBOARDING,
  rail ambiguous — Stripe Connect Express would work for AR, standard Stripe
  would not; docs conflict on whether payment is even platform-mediated).
- **Payout method:** would be Stripe via Opire, USD, $20 min bounty — but no
  evidence the $50 exists on-platform at all.

### Verdict: **NOT_RECOMMENDED**
The work is easy but the reward is a text claim with no Opire listing, no bot,
no escrow, and a repo that has never merged or paid anyone. Spending 1–2h here
has near-zero expected return. (The $50–$200 siblings in the same repo share
identical defects.)

---

## Cross-cutting findings for the coordinator

1. **`ready_to_deliver` ≠ deliverable-for-pay.** All three picks fail the
   "verified reward" bar; the workbank's `unpaid_evidence`/`bounty_farm_suspect`
   flags were correct. Recommendation: quarantine the GitHub-harvest cohort
   from auto-promotion until a payout-evidence signal exists (merged PRs,
   escrow tx, or platform API confirmation).
2. **Dominant scam pattern detected:** mirror repos (bounty-plaza → dead
   upstream; Vikingr2023/awesome-agent-bounties mirroring claude-builders;
   IES-BoilerRoom/WholeTroutMedia "Automated CI Regression Mirror" issues that
   explicitly say "manual pull requests from human engineers are not reviewed"
   — agent-labor harvesting, not bounties).
3. **Argentina payout is the systemic blocker (now quantified by Lane B):**
   standard Stripe = AR-blocked; Stripe Connect Express + USDC off-ramps = OK.
   Every viable-ish rail in this cohort (warpspeed/Opire Stripe) needs a
   Connect-Express verification step. Lane B's ARGENTINA_VERIFIED tier-1
   (MakeFun, Taskmarket, Algora, GitHub-harvest, Polar, Superteam, Freelancer,
   Kaggle) is where Phase-2 effort should concentrate.
4. **Better pool exists outside workbank:** `data/live_opportunities.json`
   holds 1,086 items incl. Algora (82), Polar (48), Opire API rewards (3 live),
   Superteam (18), MakeFun (58) — platform-native listings with real payout
   rails. Phase-2 should draw TOP opportunities from there, not from the
   GitHub-label harvest.

## Evidence index

- GitHub API (live, 2026-11-26): issues/repos/PR-search for
  `zhangjiayang6835-cyber/bounty-plaza`, `Senthemodder/aquarium-of-gullibles`
  (404), `warpspeedopen-source/warpspeed-bounties`,
  `claude-builders-bounty/claude-builders-bounty`.
- Platform pages: warpspeedopen.org/{bounties,terms,how-it-works} (webfetch);
  api.opire.dev/{rewards,projects}; docs.opire.dev/rewards/pricing;
  opire.dev/terms-of-service; earningpaths.dev/platforms/opire.
- Web: LinkedIn payout-dispute post (Amara Torretti, 2026-03-11);
  ethanchacko.com/work/warpspeed (self-reported payouts); dev.to warpspeed
  announcement.
- Repo docs: bounty-plaza `README.md` + `REWARD_POLICY.md` (coin→USD
  conversion, 0.72 rate, 100-coin minimum).

---

## Lane-A addendum — Execution packages built from the REAL pool (2026-11-26)

Per this audit's §4 recommendation, Lane A (EXECUTION ENGINE) built persisted,
idempotent execution packages for 3 opportunities from
`data/live_opportunities.json` (the platform-native pool, not the GitHub
bounty-farm cohort). Store: `~/.ownex/execution_packages.json`, all at state
`execution_prepared` — human gates untouched.

| Slot | Package ID | Reward | Platform rail (Lane B) |
|---|---|---|---|
| A HIGH | `makefun_tiny-chess-01` — chess engine ≤4KB Python vs 8-engine gauntlet | $500 USD | MakeFun — USDC on-chain, ARGENTINA_VERIFIED |
| B MID | `gh_algora_6533249984` — Erdős 708 interval-product cover (clearest spec + documented Erdős prize provenance) | $100 USD | Algora — Stripe Connect Express, AR OK |
| C SMALL/FAST | `taskmarket_TSK-FTHA9464` — 5-line yacht spec, ≤2,000 chars plain text | $6 shared (first 30) | Taskmarket — USDC/OUSD agent-native, ARGENTINA_VERIFIED |

Notes: all 6 open Algora items are research conjectures (no engineering-flavored
ones exist); Erdős 708 picked for spec clarity + prize provenance, but
eligibility/geo stay UNKNOWN (record has no `raw.eligibility`). MakeFun
`token-radar-01` ($1,325) was the alternative HIGH pick — heavier 12h
dashboard deliverable, deferred. Full field-level detail:
`EXECUTION_ENGINE.md` §6.

## Addendum — live re-verification (2026-11-26, coordinator)

`data/live_opportunities.json` `status` field is **stale for closed tasks** — platform-side state must be re-fetched before packaging. Verified live:

| Package | Platform truth | Action |
|---|---|---|
| `taskmarket_TSK-FTHA9464` ($6) | **COMPLETED** — settled 11/24, 30 winners paid ~0.20 OUSD each on Tempo (tx-verified on task page) | → `blocked` w/ evidence |
| `makefun_tiny-chess-01` ($500) | **RESOLVED** — ended 11/24 17:00 UTC; 4+ rewards paid USDC-Solana with tx sigs | → `blocked` w/ evidence |
| `gh_algora_6533249984` ($100) | **OPEN** — GitHub issue #233 open, 6 comments (verified via API) | stays `execution_prepared` |
| `makefun_token-radar-01` ($1,325 pool) | **OPEN** — deadline 2026-12-14, reward map $1000/$50×5/$25×5 (verified via /api/competitions) | NEW package `execution_prepared` |

**Systemic finding:** `live_opportunities.json` needs a freshness/status-recheck pass before items are packaged — `eligibility_checked` ≠ open. Recommend a revalidation job in the live pipeline (owner: discovery lane).

**Payout rail bonus:** both closures produced **on-chain verified payouts** (OUSD/Tempo, USDC/Solana) — strongest possible evidence that MakeFun/Taskmarket rails actually pay agents.
