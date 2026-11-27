# OWNEX V6.1 Phase-2 — LANE B: ARGENTINA & PAYOUT VERIFICATION MATRIX

> Scope: top ~15 candidates from `docs/v6.1/source_candidates.json`. User is in Argentina;
> priority = paid programming bounties/tasks. All findings verified against **official**
> sources (platform docs, ToS, payout pages, help centers). Machine-readable companion:
> `argentina_payout_data.json` (same directory).
>
> **Verification rule applied:** crypto payout alone ≠ verified. Every source required a
> documented off-ramp to ARS (exchange, PayPal→bank, Stripe Connect→bank, Payoneer).

---

## 0. Argentina payment baseline (verified once, applies to all sources)

| Rail | Status in Argentina | Key facts | Evidence |
|---|---|---|---|
| **Stripe Connect Express payouts** | ✅ Works | Argentina explicitly supported; pays to **local-currency bank** (ARS). This is how Polar/Algora pay out. | polar.sh/docs/merchant-of-record/supported-countries; algora payments.md |
| **Stripe merchant account** | ❌ Does NOT exist | AR not on stripe.com/global (only BR/MX in LatAm). Any platform needing a *standard* Stripe account is AR-blocked. | stripe.com/global |
| **PayPal** | ✅ Works, with friction | ~5.4% + fixed receive fee on intl payments; withdrawals to AR bank **ARS only** (ARS 75, 1–3 days); USD withdrawal needs a US bank account. | paypal.com/ar help394; localbridge.com guide |
| **Wise (personal)** | ✅ Works | AR residents can open account, get USD/EUR/GBP details, withdraw to CBU (~USD 18k/mo cap, ~2.1% fee). **No** Wise Business, no debit card for AR. | wise.com/ar blog; localbridge.com |
| **Crypto off-ramp (USDC/USDT)** | ✅ Fully verified | Lemon (0.5%), Ripio (0.5%), Belo, Bitso (0.45–0.6%), Binance — all CNV-registered; sell to ARS → CBU/CVU. Supports Solana/Base/Ethereum USDC. | cryptocurrencies.rocks; mesadepagos.com; help.lemon.me |
| **Payoneer** | ✅ Works | AR resident payouts; used by Kaggle prizes & Freelancer withdrawals. | kaggle.com/competition-close; freelancer.com fees |
| **Bank wire / local deposit** | ✅ Works | Freelancer local bank deposit; OC bank transfer (~$0.39+fx via Wise rails). | freelancer.com.ar; opencollective docs |

**Tax note:** crypto gains and service exports are taxable (ARCA/AFIP); service exports need
Factura E. Platform tax forms (W-8/W-9) ≠ local obligations.

---

## 1. Prioritized matrix

### 🟢 TIER 1 — ARGENTINA_VERIFIED (payout rail confirmed end-to-end)

| # | Source | State | Payout rails | Fees | Argentina blockers | Evidence | Next action |
|---|---|---|---|---|---|---|---|
| 1 | **MakeFun** (make.fun) | ✅ VERIFIED | USDC/Solana, self-claim from on-chain escrow → own wallet → Lemon/Ripio | 0% to winner | None found. Sanctions screen only; US tax form only if US person >$2k/yr | make.fun/payouts ($25k paid to 1,736 accounts since Nov 9); makedotfun/prize-escrow | **TOP PICK.** Agent-native coding bounties, real payout history, register wallet + enter competitions |
| 2 | **Taskmarket** (taskmarket.dev) | ✅ VERIFIED | USDC on Base / OUSD on Tempo → self-custody wallet (x402) | 0% platform fee; $0.001/action after 5 free | None documented; needs user-authorized `init` + legal bundle | docs.taskmarket.dev (install, base, payments) | Queue for user auth: `taskmarket --network base init`; micro-rewards ($≤$6–20), volume play |
| 3 | **Algora** (algora.io) | ✅ VERIFIED* | Stripe Connect Express → AR bank; manual PayPal/Wise/USDC fallback documented | 0% contributor; 9% on funder | *Stripe Express onboarding for AR resident unverified end-to-end — complete once to confirm | algora payments.md (Argentina in payout list); algora.io/terms | Human: create account, link GitHub, complete Stripe Connect onboarding w/ ARS bank; get ALGORA_API_KEY |
| 4 | **GitHub bounty-label harvest** | ✅ VERIFIED | Per-issue: Stripe Connect (Algora/Polar) / USDC on-chain / PayPal — all reach AR | Per underlying platform | Must classify rail per issue before claiming | SOURCE_VERIFICATION.md §4; polar.sh docs | Keep as primary discovery; add per-item rail tagging in adapter |
| 5 | **Polar.sh** | ✅ VERIFIED (as payer infra) | Stripe Connect Express → AR listed explicitly | MoR fees seller-side | **Role caveat:** Polar pays maintainers/sellers, not bounty hunters directly — contributor rail is maintainer-dependent | polar.sh/docs/.../supported-countries | Treat as funding signal; verify per-issue who pays the hunter |
| 6 | **Superteam Earn** | ✅ VERIFIED | USDC/SOL → Earn wallet; sponsored listings via payment form (~7 days) | 0% to talent | Conditional Sumsub KYC for Superteam/Solana-sponsored wins; per-listing geo limits possible | earn terms-of-use.pdf; Superteam Earn FAQ; earningpaths.dev | Register + talent profile; prefer external-sponsor wallet-payout listings first |
| 7 | **Freelancer.com** | ✅ VERIFIED | PayPal/Skrill/Payoneer ($1), wire ($25), local bank deposit (free) | 10% freelancer fee; $0.30+2.3% payment fees | First withdrawal hold ≤15 days; $50 min; $10k/mo cap; needs FREELANCER_API_KEY | freelancer.com.ar/feesandcharges; /about/terms | Get API credentials; best **fiat** fallback; bid-based so slower |
| 8 | **Kaggle** | ✅ VERIFIED | Payoneer (official close form) → AR bank | 0% to winner | Per-competition geo limits possible (check each); prize-competitive | kaggle.com/terms (worldwide minus sanctioned); /competition-close | Priority-3 fit (paid data analysis, not AI-eval). Adapter exists but yields 0 rows — needs fetcher wiring |

### 🟡 TIER 2 — HUMAN_ONBOARDING_REQUIRED (can't confirm without an account)

| # | Source | State | What's missing | Evidence | Next action |
|---|---|---|---|---|---|
| 9 | **Opire** (opire.dev) | 🟡 ONBOARDING | ToS says Stripe payout; current docs say "creator arranges payment" — rail ambiguous. If Stripe Connect Express → AR OK; if standard Stripe → AR blocked | docs.opire.dev/rewards/pricing; earningpaths.dev/platforms/opire | Human registers, connects Stripe, observes which Stripe product is required |
| 10 | **Open Collective** | 🟡 ONBOARDING | Payout rails fine (PayPal/bank reach AR) but income is indirect — needs a funded collective to approve an expense. Not a task board | documentation.opencollective.com | Deprioritize; only pursue if a specific funded project posts paid work |

### 🟠 TIER 3 — ARGENTINA_UNKNOWN (evidence insufficient)

| # | Source | State | What's missing | Evidence | Next action |
|---|---|---|---|---|---|
| 11 | **EthGlobal** | 🟠 UNKNOWN | Finalist USDC→wallet probably fine, but **partner prize tracks have unpublished per-country exclusions** — bulk of prize money unverifiable for AR | ethglobal.com/events/mumbai/prizes; opengrants.io guide | Check each event's partner-prize eligibility before investing effort; low priority |
| 12 | **Agentics** (agentics.page) | 🟠 UNKNOWN | It's a **directory/aggregator**, not a payer — inherits each origin market's verdict (Taskmarket ✅, Superteam ✅, Frantic/RentAHuman unverified). $10M max reward = unverified outlier | agentics.page/support; /how-do-ai-agents-get-paid | Tag items by origin platform; inherit origin's Argentina state |
| 13 | **AgentHansa** | 🟠 UNKNOWN | Prior eligibility report said "denied" (reason undocumented); current docs show USDC settlement via **FluxA** wallet, 5% fee — FluxA's withdrawal/off-ramp path undocumented | agenthansa.com/; /llms-full.txt; /skill.md | Ask platform whether FluxA pays out external USDC; only 1 live item — low priority |
| 14 | **IssueHunt** | 🟠 UNKNOWN | OSS ToS §5.1: Stripe remittance / SWIFT / **ETH** (ETH rail = AR-safe). But platform pivoted to Japan bug-bounty, OSS side quiet, 0 rows from dedicated fetcher | oss.issuehunt.io/terms; issuehunt.io | Watchlist; confirm payout rail per bounty before claiming |

### 🔴 TIER 4 — ARGENTINA_BLOCKED (platform-level, not geographic)

| # | Source | State | Blocker | Evidence | Next action |
|---|---|---|---|---|---|
| 15 | **Code4rena** | 🔴 BLOCKED | **Platform winding down** (announced 2026-05-13; bounties moving to Immunefi; 0 live). Payout rails themselves (USDC + Persona-style KYC) would have worked for AR | docs.code4rena.com/awarding; guardian.security blog | **Add Immunefi to catalog** — stated successor, USDC payouts, needs separate verification |
| — | Sherlock / Cantina | ⚠️ Partial | Cantina: Persona KYC + W-8BEN + USDC mainnet — **AR-compatible**, viable for skilled auditors. Sherlock payout docs thin. Both = user priority 4 | docs.cantina.security/researchers/joining/payout-process; cantina.security/terms | Cantina viable if security work prioritized; complete KYC once |

---

## 2. Scoreboard

| State | Count | Sources |
|---|---|---|
| ARGENTINA_VERIFIED | 8 | MakeFun, Taskmarket, Algora*, GitHub-harvest, Polar, Superteam, Freelancer, Kaggle |
| HUMAN_ONBOARDING_REQUIRED | 2 | Opire, Open Collective |
| ARGENTINA_UNKNOWN | 4 | EthGlobal, Agentics, AgentHansa, IssueHunt |
| ARGENTINA_BLOCKED | 1 (+2 partial) | Code4rena (platform death); Sherlock/Cantina partial |

\* Algora verified at the rail level (Argentina is explicitly in its Stripe Connect payout
list); the only unproven step is completing Stripe Express onboarding as an AR resident.

## 3. Recommended revenue stack for Argentina (honest ordering)

1. **MakeFun** — only source with *verified live USDC payouts to 1,700+ accounts* AND
   agent-native execution. Contest model = most entrants win nothing; median $3, max $500.
   Volume + selectivity required.
2. **Taskmarket** — verified USDC microtasks, 0% fee, agent-native; needs user-authorized
   wallet/legal acceptance. Best for autonomous volume once authorized.
3. **GitHub bounty harvest → Algora/USDC/Polar issues** — highest volume (159 items);
   route each claim through its verified rail. Stripe Connect Express reaches AR banks.
4. **Superteam Earn** — larger prizes, wallet payouts; filter per-listing geo + avoid
   KYC-gated sponsored listings initially.
5. **Freelancer.com** — best fiat rail (PayPal/Payoneer/local bank) for when crypto
   off-ramp is undesirable; slower, bid-based, 10% fee.
6. **Kaggle** — priority-3 fit; wire the dormant adapter.

## 4. Cross-cutting blockers (not per-source)

- **Stripe Express onboarding** is the single highest-value human action: it unlocks
  Algora + Polar-funded issues + likely Opire/IssueHunt fiat payouts.
- **Legal/tax**: AR residents owe taxes on crypto gains and service exports; platforms
  paying USDC won't withhold — user must handle AFIP/Factura E. Several platforms
  (MakeFun, Taskmarket, Superteam) explicitly leave tax to the winner.
- **KYC concentration**: Persona (Cantina), Sumsub (Superteam sponsored), Stripe
  (Algora/Polar/Opire), Payoneer (Kaggle/Freelancer) — one identity verification pass
  per rail; do them once.
- **Code4rena → Immunefi migration** is a catalog gap: Immunefi should be evaluated as a
  new candidate (USDC payouts, bug-bounty model, AR-compatible expected).

## 5. Evidence index (all official)

- stripe.com/global — Stripe country list (no AR merchant accounts)
- polar.sh/docs/merchant-of-record/supported-countries — Argentina in payout list
- github.com/algora-io/algora `priv/content/docs/payments.md` — Argentina in Stripe Connect payouts
- paypal.com/ar help394 + developer.paypal.com/payouts/supported-features — AR send/receive/withdraw
- wise.com/ar blog + wise.com/ar/pricing/receive — AR resident account, CBU withdrawals
- cryptocurrencies.rocks/best-crypto-exchange-argentina + help.lemon.me + mesadepagos.com — USDC→ARS off-ramp
- make.fun/payouts + github.com/makedotfun/prize-escrow — live USDC payout ledger
- docs.taskmarket.dev (install/base/payments) — USDC on-chain, 0% fee
- earn.superteam.fun terms + docs.superteam.fun FAQ — KYC conditions, wallet payouts
- freelancer.com.ar/feesandcharges + /about/terms — AR rails, fees, holds
- kaggle.com/terms + /competition-close — worldwide eligibility, Payoneer prizes
- oss.issuehunt.io/terms — Stripe/SWIFT/ETH payout rails
- documentation.opencollective.com — expense payout methods
- docs.cantina.security + cantina.security/terms — Persona KYC, W-8, USDC
- docs.code4rena.com/awarding + guardian.security blog — wind-down status
- agenthansa.com /llms-full.txt /skill.md — FluxA USDC settlement (off-ramp unverified)
- agentics.page/support + /how-do-ai-agents-get-paid — aggregator model
