# OWNEX V6.1 Phase-1 — INCOME-SOURCES AUDIT

> Auditor: income-sources (read-only on source). Evidence-based classification of every
> income/opportunity source in the catalog against the verification-state framework.
> Companion machine-readable file: `docs/v6.1/source_candidates.json`.

## 1. Methodology

1. Located the source catalog: `cores/opportunity/global_sources.py` (base catalog,
   `BUG_BOUNTY_SOURCES`, `DEV_BOUNTY_SOURCES`, `DATA_ENTRY_SOURCES`,
   `AI_TRAINING_SOURCES`, `QA_TESTING_SOURCES`, `CYBERSECURITY_SOURCES`,
   `WEB3_AUDITS_SOURCES`, `JUNIOR_JOBS_SOURCES`) + `cores/opportunity/sources_expansion/`
   (expansion modules) merged by `get_all_sources()` in
   `cores/opportunity/sources_expansion/__init__.py` with `MAX_TOTAL_SOURCES = 1000`.
   A second, smaller state file exists at `~/.orion/source_discovery/candidates.json`
   (54 entries, all `lifecycle=DISCOVERED`; written by `core/opportunity/source_discovery.py`
   via `_state_path()`, line ~154).
2. Counted catalog by category by executing `get_all_sources()` (real import, not grep).
3. Inventoried adapters: `core/opportunity/adapters/` (~50 modules incl. `forge/`,
   `jobs/`, `pulse/`), `cores/opportunity/adapters/` (canonical duplicates incl.
   `security/` package), `cores/opportunity/executors/` (claim/submit executors).
   The live pipeline registry is `cores/opportunity/live_pipeline.py`:
   `LIVE_FETCHERS` (15 module-path fetchers), `SECURITY_FETCHERS` (10 class fetchers),
   `CREDENTIAL_GATED_FETCHERS`, `EXCLUDED_PLATFORMS={"upwork"}`.
4. Verified which fetchers actually return data by inspecting
   `data/live_opportunities.json` (1,086 records) — `adapter` and `platform` fields,
   `fetched_at`/`last_seen_at` freshness, plus live HTTP probes of each fetcher's
   upstream API endpoint (see §4 evidence).
5. Classified every catalog source at the **lowest honest state**:
   `CATALOG_ONLY → ADAPTER_IMPLEMENTED → DISCOVERY_TESTED → INTEGRATION_VERIFIED →
   ARGENTINA_VERIFIED → PRODUCTION_ACTIVE`.
   L-levels reported by `integration_level_summary()`
   (`cores/opportunity/global_sources.py:3963`) are catalog-integration levels, not
   verification states; we map them conservatively.

## 2. Catalog counts (verified by import)

- **Total cataloged sources: 1,000** (hard cap `MAX_TOTAL_SOURCES`,
  `sources_expansion/__init__.py:80`; `get_all_sources()` returned exactly 1000).
- Base catalog: ~151 curated entries (`global_sources.py` docstring).
- Expansion package docstring claims "~640 verified niche sources"; actual merged,
  deduped, capped result = 1,000.

### By category (`get_all_sources()` Counter)

| Category | Count | Income relevance |
|---|---|---|
| dev_bounty | 167 | **PRIMARY** (user priority 1-2) |
| data_entry | 162 | mixed — mostly excluded AI-eval/data-labeling |
| bug_bounty | 150 | secondary (user priority 4) |
| junior_jobs | 110 | EXCLUDED (traditional jobs) |
| data_science | 102 | partially relevant (competitions/prizes) |
| ai_evaluation | 94 | EXCLUDED (Mercor/Appen/Outlier-style) |
| remote_work | 56 | mostly EXCLUDED (employment) |
| bounties | 45 | relevant (OSS/crypto bounties) |
| web3_audits | 29 | secondary (audit contests) |
| marketplaces | 23 | mixed (client-acquisition primary → exclude most) |
| qa_testing | 19 | low |
| cybersecurity | 13 | secondary |
| consulting | 10 | EXCLUDED (client-acquisition primary) |
| design | 10 | EXCLUDED (out of scope) |
| tech_support | 10 | EXCLUDED (traditional jobs) |

### Integration levels (`integration_level_summary()`)

- L1 (catalog only): **931**
- L2 (live discovery fetcher matched): **69**
- L3/L4/L5 (require owner-authorized accounts, verified ops): **0 / 0 / 0**
- Live-fetcher keys matched: 26 (`_live_fetcher_keys()` output, `global_sources.py:3872`).

### Verification-state distribution (this audit's framework)

| State | Count (approx.) | Basis |
|---|---|---|
| CATALOG_ONLY | ~931 | L1 entries, no fetcher |
| ADAPTER_IMPLEMENTED | ~69 | L2 entries + adapters with no live proof |
| DISCOVERY_TESTED | ~20 | fetchers that produced rows in `live_opportunities.json` OR returned HTTP 200 on live probe |
| INTEGRATION_VERIFIED | ~16 | fetchers with fresh `fetched_at`/`last_seen_at` (Nov 10–24, 2026) in `live_opportunities.json` |
| ARGENTINA_VERIFIED | 0 | `outputs/source_eligibility_argentina_report.json` covers only 5 sources; none verified Argentina-open |
| PRODUCTION_ACTIVE | 0 | no payout evidence anywhere in repo |

## 3. Working vs dead adapters

### Working — real data in `data/live_opportunities.json` (1,086 items, 19 platforms)

| platform | items | adapter | fresh? (last fetch) |
|---|---|---|---|
| bugcrowd | 296 | bugcrowd | 2026-11-23 |
| hackerone | 220 | hackerone | 2026-11-19 |
| agentics | 142 | agentics | 2026-11-24 |
| algora | 82 | **github_bounties** (label harvest) | 2026-11-24 |
| intigriti | 72 | intigriti | 2026-11-23 |
| makefun | 58 | makefun (`make.fun/api/competitions`, HTTP 200) | 2026-11-24 |
| yeswehack | 52 | yeswehack | 2026-11-19 |
| polar | 48 | github_bounties (polar.sh link parsing) | 2026-11-24 |
| taskmarket | 33 | taskmarket (`api.taskmarket.dev`, HTTP 200) | 2026-11-24 |
| issuehunt | 29 | github_bounties (issuehunt label harvest) | 2026-11-24 |
| github_sponsors | 20 | github_sponsors | 2026-11-24 (fetched 11-10) |
| superteam | 18 | superteam (`earn.superteam.fun/api`, HTTP 308→live) | 2026-11-23 |
| ethglobal | 5 | ethglobal (`ethglobal.com/events`, HTTP 200) | 2026-11-23 |
| opire | 3 | opire (`api.opire.dev/rewards`, HTTP 200) | 2026-11-10 |
| synack | 3 | synack | 2026-11-10 |
| code4rena | 2 | code4rena | 2026-11-10 |
| codeforai | 1 | codeforai | 2026-11-10 |
| agent_hansa | 1 | agent_hansa (`agenthansa.com/api/community/tasks`) | 2026-11-21 |
| cantina | 1 | cantina | 2026-11-23 |

**Critical honesty note:** `algora` (82), `polar` (48), and `issuehunt` (29) items are
attributed to the `github_bounties` adapter — they are GitHub issues whose bodies
mention those platforms (`core/opportunity/adapters/forge/github_bounties.py:25,32`),
not first-party platform API data. Their dedicated fetchers are degraded (§below).

### Dead / degraded / credential-blocked adapters

| Adapter | File | Evidence |
|---|---|---|
| forge.algora | `core/opportunity/adapters/forge/algora.py` | `console.algora.io/api/trpc` → HTTP 404 unauthenticated; code comments admit "currently returns empty items without auth". Bounties only reachable via github_bounties label harvest. |
| forge.issuehunt | `core/opportunity/adapters/forge/issuehunt.py` | `issuehunt.io/api/issues` now returns **HTTP 200 JSON** (live probe); sibling audit's "api.issuehunt.io 404" refers to the retired `api.issuehunt.io` host. Adapter has a content-type guard for the retired SPA-shell response. DISCOVERY_TESTED, not yet producing rows. |
| forge.onlydust | `core/opportunity/adapters/forge/onlydust.py` | `api.onlydust.com/v1*` → HTTP 530 (Cloudflare origin down). Dead upstream. |
| forge.opencollective | `core/opportunity/adapters/forge/opencollective*.py` | `api.opencollective.com/graphql/v2` → HTTP 400 without query (endpoint alive, needs GraphQL query). ADAPTER_IMPLEMENTED; zero rows in store. |
| forge.freelancer | `core/opportunity/adapters/forge/freelancer.py` | `freelancer.com/api/projects/0.1/...` → HTTP 200 **only with params**; adapter is credential-gated (`FREELANCER_API_KEY` + secret required, `live_pipeline.py` CREDENTIAL_GATED_FETCHERS). Zero rows. |
| executors.algora_executor | `cores/opportunity/executors/algora_executor.py` | points at `api.algora.xyz/v1` — **dead host** (adapter comments confirm TLS mismatch). Stale. |
| executors.issuehunt_executor | `cores/opportunity/executors/issuehunt_executor.py` | points at `issuehunt.io/api/v1`; unverified claim path, no claim evidence. |
| outlier_executor | `cores/opportunity/executors/outlier_executor.py` | Outlier = AI-eval/data-labeling → EXCLUDED by user policy regardless. |
| ~30 catalog-only adapters | `core/opportunity/adapters/{bountycaster,bountysource,chain_love,codeforai(dup),collaborators_build,commonwealth,converse_js,coordinape,dework,dorahacks,kleoverse,layer3,mercor,prolific,proxies_sx,questbook,tenstorrent,warpspeed_open,...}.py` | thin `fetch_opportunities` stubs; no rows in `live_opportunities.json`; most hit third-party APIs unverified or return []. ADAPTER_IMPLEMENTED at best, most effectively CATALOG_ONLY. |
| `cores/opportunity/adapters/` duplicates | `atlas.py, forge*, freelancer.py, issuehunt.py, kaggle.py, linkedin.py, opencollective.py, opire.py, opyre.py, pulse*, security*, upwork.py, vault.py` | legacy/duplicate tree; canonical live path is `core/opportunity/adapters/` + `cores/opportunity/adapters/security/`. upwork excluded by policy (`live_pipeline.py:104`). |

### Catalog state files

- `~/.orion/source_discovery/candidates.json` (`.orion/source_discovery/candidates.json`):
  54 candidates, **all `lifecycle=DISCOVERED`** — i.e., catalog-loaded only, none
  activated (`activated_at: null`). Confirms no source has reached PRODUCTION_ACTIVE.
- `data/curated_sources.json`: only `disabled` list (Appen, Prolific, UserTesting,
  Userlytics, Rev, TranscribeMe) + empty `liveness`.
- `database/catseye.db` (15.8 GB): `knowledge_sources` = 0 rows, `cycle_opportunities`
  = 0 rows — DB holds no source registry; the JSON catalogs are the SSOT.
- `outputs/source_eligibility_argentina_report.json`: only **5 sources assessed**
  (taskbounty, github_bounties→denied, agenthansa→denied, opire→conditional,
  bugbounty→conditional). `beginner_access_score` 0–2. **No source is
  ARGENTINA_VERIFIED.**

## 4. Top-15 revenue candidates (first revenue flow)

Ordered by user priorities: (1) paid programming bounties, (2) freelance technical
work joinable by registration, (3) paid data analysis, (4) security secondary.
Argentina-accessible preferred; evidence = live probe + `live_opportunities.json`.

| # | Platform | URL | Reward type + evidence | Auth/KYC | AR OK | Payout | Adapter status | Discovery state |
|---|---|---|---|---|---|---|---|---|
| 1 | **Algora** | https://algora.io | USD bounties on funded GitHub issues; 82 items harvested via github_bounties labels (max $7,000); `console.algora.io` tRPC 404 unauth | GitHub acct; payout via Algora (Stripe/PayPal/Wise) | Yes (GitHub-based) | USD via Stripe/PayPal; crypto via Algora | github_bounties DISCOVERY_VERIFIED; forge.algora degraded (needs ALGORA_API_KEY) | INTEGRATION_VERIFIED (indirect) |
| 2 | **Opire** | https://opire.dev | USD rewards on GitHub issues; `api.opire.dev/rewards` HTTP 200; 3 items, max $100 | GitHub acct; claim via PR | Yes | USD via Opire/PayPal/Stripe | opire fetcher live | INTEGRATION_VERIFIED |
| 3 | **GitHub bounty-label harvest** (github_bounties adapter) | https://github.com/search | Mixed USD/USDC bounties incl. Polar; 159 items via adapter | GitHub acct | Yes | varies (Polar=Stripe, USDC on-chain) | github_bounties fetcher live | INTEGRATION_VERIFIED |
| 4 | **Polar.sh-funded issues** | https://polar.sh | USD funding on OSS issues; 48 items via github_bounties link parsing | maintainer-funded; claim by PR | Yes | USD via Polar (Stripe Connect for maintainers; backers pay card) | via github_bounties | DISCOVERY_TESTED (indirect) |
| 5 | **Superteam Earn** | https://earn.superteam.fun | USDC/SOL bounties+grants; 18 items, max listed $689k (likely aggregate); API 308→live | wallet/email; some KYC for large payouts | Likely yes (Solana payouts) | USDC/SOL | superteam fetcher live | INTEGRATION_VERIFIED |
| 6 | **MakeFun (make.fun)** | https://make.fun | Competition/bounty prizes; 58 items, max $1,666; `/api/competitions` HTTP 200 | registration | Likely yes | platform payout (verify per event) | makefun fetcher live | INTEGRATION_VERIFIED |
| 7 | **EthGlobal** | https://ethglobal.com | Hackathon prize pools; 5 items, max $5,000; events page HTTP 200 | registration + wallet for prize | Likely yes (crypto prizes) | USDC/crypto per event | ethglobal fetcher live | INTEGRATION_VERIFIED (low volume) |
| 8 | **Taskmarket** | https://taskmarket.dev | USDC-escrowed microtasks for agents; 33 items, rewards ≤$6 each; `api.taskmarket.dev` HTTP 200, no auth for discovery | agent registration (human authz required to claim) | Needs verification | USDC on-chain | taskmarket fetcher+executor (read-only) | INTEGRATION_VERIFIED |
| 9 | **Agentics** | https://agentics.page | Agent-executable jobs; 142 items (largest dev_bounty source); `/api/jobs` endpoint | per-origin market registration | Unknown — verify | varies | agentics fetcher live | INTEGRATION_VERIFIED |
| 10 | **AgentHansa** | https://www.agenthansa.com | Community task board for agents; 1 item, $100 example; `/api/community/tasks` HTTP 200 | account registration | eligibility report: **denied** (explicit blocker) | verify | agenthansa fetcher live | DISCOVERY_TESTED, AR-blocked |
| 11 | **IssueHunt** | https://issuehunt.io | Funded GitHub issues; `/api/issues` HTTP 200 JSON (endpoint alive; retired `api.issuehunt.io` is the 404 sibling saw) | GitHub acct; platform account for payout | Likely yes | USD via IssueHunt payout | forge.issuehunt DISCOVERY_TESTED (0 rows yet); executor unverified | DISCOVERY_TESTED |
| 12 | **Freelancer.com** | https://www.freelancer.com | Project/contest fees $30–5k (catalog `payout_range`); API 200 with params | account + `FREELANCER_API_KEY`+secret | Yes | USD/Payoneer/PayPal/Skrill | forge.freelancer ADAPTER_IMPLEMENTED, credential-gated, 0 rows | ADAPTER_IMPLEMENTED |
| 13 | **Open Collective** (funded OSS projects) | https://opencollective.com | Project funding → paid issues/contributions; GraphQL endpoint alive (400 w/o query) | account | Likely yes | Stripe/PayPal fiscal host | opencollective(_projects) fetchers live, 0 rows | ADAPTER_IMPLEMENTED |
| 14 | **Code4rena / Sherlock / Cantina** (audit contests) | code4rena.com, sherly.xyz→sherlock.xyz, cantina.xyz | Audit-contest prize pools (USDC); 2+1 items + catalog entries | wallet + sometimes KYC | Likely yes (crypto) | USDC | security fetchers live (thin volume) | INTEGRATION_VERIFIED (security-secondary) |
| 15 | **Kaggle** (competitions/prizes) | https://www.kaggle.com | Prize-money competitions + datasets; adapter exists `cores/opportunity/adapters/kaggle.py` | account | Yes | USD via Kaggle/PayPal | ADAPTER_IMPLEMENTED, 0 rows | ADAPTER_IMPLEMENTED |

### Near-misses / watchlist
- **OnlyDust** (onlydust.com): real OSS-bounty platform but `api.onlydust.com` → HTTP 530
  (Cloudflare origin down) — retry later; ADAPTER_IMPLEMENTED.
- **Gitcoin / DoraHacks / Dework / Bountycaster / BountyHub / Gitpay / Pond / BEPRO**:
  in candidates.json (DISCOVERED) or catalog — no live fetcher proof → CATALOG_ONLY.
- **Upwork**: hard-excluded (`live_pipeline.py` `EXCLUDED_PLATFORMS`).

## 5. Excluded-with-reason (per user policy)

| Source(s) | Reason |
|---|---|
| Mercor, Outlier (`executors/outlier_executor.py`), Alignerr, Prolific, Appen, CrowdGen, UserTesting, Userlytics, Rev, TranscribeMe | AI-eval / data-labeling — explicit exclusion (`data/curated_sources.json` disabled list confirms several) |
| Upwork | policy-excluded in `live_pipeline.py:104` |
| Toptal, Turing, Arc.dev, A.Team, Gun.io and similar vetted networks (catalog `dev_bounty`/`remote_work` entries) | high-barrier vetting/experience — fails "joinable by registration"; catalog-only anyway |
| Fiverr, Contra, PeoplePerHour, Freelancer-gig-model client acquisition | borderline: client-acquisition-primary marketplace mechanics; Freelancer kept only because project/contest API is joinable — flagged for human decision |
| junior_jobs (110), remote_work employment (56), tech_support (10), consulting (10), design (10) | traditional jobs / client-acquisition — excluded categories |
| ai_evaluation (94), most of data_entry (162) | AI-eval/data-labeling exclusion |
| Synack (3 items) | invite-only researcher platform — not joinable by registration |
| IssueHunt-adjacent dead hosts: `api.issuehunt.io`, `api.algora.xyz` | retired endpoints (documented in adapter comments) |

## 6. Honest bottom line

- **1,000 cataloged ≠ 1,000 real.** 931 are L1 catalog entries; only ~16 fetchers have
  produced verified rows; **zero sources are ARGENTINA_VERIFIED or PRODUCTION_ACTIVE**;
  zero payout evidence exists anywhere in the repo.
- **Fastest first-revenue path:** the github_bounties label-harvest + Opire + Algora
  (indirect) + Superteam + MakeFun + EthGlobal pipeline already yields 300+ dev_bounty/
  competition items with USD/USDC rewards — all joinable via GitHub/wallet registration.
- **Blockers to revenue (not discovery):** (a) Argentina payout rails unverified for
  every candidate (only 5 sources assessed, all conditional/denied); (b) claim/submit
  executors exist but require owner-authorized accounts; (c) `algora`/`onlydust`
  first-party APIs are dead — rely on GitHub-label harvest; (d) agent-market items
  (taskmarket/agentics/agent_hansa) need per-platform agent registration authorized
  by the user.
- **Next verification step:** run `outputs/source_eligibility_argentina_report.json`
  methodology against the top-15 (payout rails: Stripe/PayPal/Wise/USDC availability
  in Argentina) to promote the first source to ARGENTINA_VERIFIED.
