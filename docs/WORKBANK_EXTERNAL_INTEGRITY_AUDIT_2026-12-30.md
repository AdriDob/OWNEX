# WorkBank external integrity evidence

**Verification date:** 2026-12-30  
**Repository base:** `main` at `4eb7acbeadabc099dc0bd57652e4a4645b488723`  
**Purpose:** Preserve the external-source findings for the five WorkBank integrity checks without modifying WorkBank runtime data or asserting that any advertised reward is income.

> This is an evidence memo, not an update to the canonical WorkBank catalogue. Candidate-level status changes require the original record and source URL to be matched first.

## Executive result

| Check | Candidate / scope | Evidence result | WorkBank treatment |
|---|---|---|---|
| OpenAI Security vs Safety | `openai_0`, `openai_1` | Two distinct public programs with different accepted issue classes. | Keep separated; do not combine payout figures or treat them as per-finding amounts. |
| Microsoft Copilot | `microsoft_ai_0` | The general listing and the detailed program page expose different maximums; a separate M365 event has expired. | `CONDITIONAL_GO` until the candidate's exact source URL is matched. |
| HackerOne / Bugcrowd payouts | Argentina payment eligibility | Both platforms document payout setup and tax requirements. HackerOne documents Veriff identity checks; Bugcrowd documents its own payout and tax setup. | Do not mark payout compatibility `VERIFIED` until the available country/method is confirmed in the researcher's account. |
| Azure AI scope | `microsoft_ai_1` | Azure AI Services terminology has evolved; exact service/resource type must be matched against the Azure bounty's signed-in scope list. | `CONDITIONAL_GO`; do not infer scope from the generic label “Azure AI”. |
| Superteam Earn | `superteam_ear_001` | Public listings include shared-pool contests and content campaigns, not necessarily individual technical bounties. The candidate ID cannot be mapped without its original URL. | Leave unresolved; do not attach it to a similarly named listing. |

## 1. OpenAI: Security and Safety are separate programs

OpenAI's public bug bounty index presents separate **Security Bug Bounty** and **Safety Bug Bounty** tracks:

- Security concerns vulnerabilities that bypass security controls and enable unauthorized access to data, features or systems.
- Safety covers AI safety and abuse risks, including prompt injection that causes agents to misuse existing permissions, disclosure of protected reasoning, and abuse-control bypasses at scale.
- OpenAI's Safety announcement describes the program as complementary to its Security Bug Bounty.

**Candidate mapping**

- `openai_0`: Security Bug Bounty.
- `openai_1`: Safety Bug Bounty.

Do not add the two published figures together. Neither a program maximum nor a severity-band value represents a guaranteed payment for an individual report. The `$10,000` and `$1,500` figures in the earlier WorkBank record must remain source annotations until the exact Bugcrowd program, asset, severity band and reward terms are attached to each record. No paid finding or received payment was established by this check.

Sources:
- [OpenAI Bug Bounty programs](https://openai.com/bug-bounty/)
- [Introducing the OpenAI Safety Bug Bounty program — March 25, 2026](https://openai.com/index/safety-bug-bounty/)

## 2. Microsoft Copilot: current official-page reconciliation (checked 2026-12-30)

The three Microsoft pages are not one interchangeable reward schedule:

### Standard Microsoft Copilot Bounty Program

The detailed [Copilot Bounty Program page](https://www.microsoft.com/en-us/msrc/bounty-ai) currently states **$250–$20,000 USD**. Qualified findings must be **Critical or Important**, reproducible on the latest fully patched version, submitted through the MSRC Researcher Portal, and sufficiently documented for Microsoft to reproduce and fix.

Its published reward table is severity- and report-completeness-dependent. Examples from the current table:

| Vulnerability class | Critical, complete | Important, complete |
|---|---:|---:|
| Deserialization of untrusted data | $20,000 | $10,000 |
| Code injection | $15,000 | $10,000 |
| Authentication issues | $12,000 | $6,000 |
| SSRF / improper access control | $12,000 | $6,000 |
| SQL / command injection | $10,000 | $5,000 |
| Information disclosure / inference manipulation | $10,000 | $5,000 |
| Other in-scope vulnerability types | $5,000 | $2,500 |

The table also shows significantly reduced awards for reports marked “Not Complete”; lower-severity Moderate and Low entries are $0 in this bounty table. These are conditional program award amounts, not fixed payments for an arbitrary task.

**Scope-page host discrepancy:** the program description names `copilot.microsoft.com` and `m365.cloud.microsoft`; its separate Scope section names `copilot.com` and `copilot.cloud.microsoft`. Following the official links confirmed that `copilot.microsoft.com` redirects to `copilot.com`, while `m365.cloud.microsoft` and `copilot.cloud.microsoft` are distinct reachable product hosts. Do not infer that every Copilot subdomain, tenant, agent or integrated Microsoft 365 surface is included. Confirm the exact product and asset in the current MSRC program scope and researcher portal before testing.

### Why the index still says “up to $30,000”

The [general MSRC bounty index](https://www.microsoft.com/en-us/msrc/bounty-programs) still shows “up to $30,000” in the Copilot row. That summary does not override the detailed current standard-program page's $250–$20,000 description and reward table. It must not be entered as the individual reward or used to calculate WorkBank task EV.

### Separate Microsoft 365 Copilot / Zero Day Quest event

The separate [Microsoft 365 Copilot Bounty Program page](https://www.microsoft.com/en-us/msrc/bounty-m365-copilot) specifies **$250–$30,000**, but it was explicitly restricted to researchers participating in the Zero Day Quest Live Hacking Event and ran **February 17–March 18, 2026**. That period has ended. Its event-specific maximum is not available to a new researcher or a standard Copilot submission.

### Candidate decision: `microsoft_ai_0`

- Keep **`CONDITIONAL_GO`** pending the original candidate URL and exact target/asset match.
- If its URL is the standard `/msrc/bounty-ai` program, record the program range as **$250–$20,000** and classify the amount as `program_max_payout`, never `task_amount`.
- Do not apply the index's $30,000 figure to the standard program.
- If its URL is the expired `/msrc/bounty-m365-copilot` event, classify that event opportunity as expired / **NO-GO for new participation**; only historical event participants were eligible for its awards.
- Do not add any Microsoft figure to expected income or WorkBank first-payout EV. OWNEX's Reward Assurance policy gives program maxima zero individual-task reward credit.

**Research outcome:** external page reconciliation is complete. **Candidate-record reconciliation is not complete** because the original `microsoft_ai_0` record and URL are not present in the GitHub repository snapshot accessible in this session. Therefore the candidate remains `CONDITIONAL_GO`; no canonical JSON status or reward field was changed.

Sources:
- [Microsoft Copilot Bounty Program](https://www.microsoft.com/en-us/msrc/bounty-ai)
- [MSRC Bounty Programs index](https://www.microsoft.com/en-us/msrc/bounty-programs)
- [Microsoft 365 Copilot Bounty / Zero Day Quest event](https://www.microsoft.com/en-us/msrc/bounty-m365-copilot)

## 3. Argentina payout setup: platform documentation is not account-level proof

### HackerOne

HackerOne documents a sequence for receiving rewards: complete identity verification, configure a valid payment method, and have an approved tax form on file. Its payment documentation lists bank transfer, PayPal, and direct-to-wallet BTC or USDC.

HackerOne's identity-verification guidance uses Veriff and requires a physical supported government ID. Veriff's supported-document table lists Argentina for passport, national ID card and driver's license.

This confirms that an Argentine DNI is a supported *document type for Veriff's country coverage*. It does **not** prove that a specific researcher's verification has succeeded, nor that a specific bank or wallet route is enabled in that account.

### Bugcrowd

Bugcrowd documents bank transfer and PayPal as payout methods, with Bitcoin available to select researchers/programs. It requires a payout method and tax form before payout. Its non-US individual tax flow specifies a W-8BEN substitute form. Its bank-transfer guide states that the account holder name must match the recipient profile and that available fields depend on the selected country.

The public documentation does not, by itself, prove which exact bank fields, currency, intermediary fees or method will be offered to an Argentina-based account. There is no basis here to assert a Veriff requirement for standard Bugcrowd payout setup.

**Treatment for both platforms:** mark documentation review complete, but leave account-level payout readiness unverified until the researcher can see and successfully configure the supported method in the account UI. Do not infer that a USD or USDC route is available merely because the platform documents that method globally.

Sources:
- [HackerOne — Payment Preferences](https://docs.hackerone.com/en/articles/8395720-payment-preferences)
- [HackerOne — ID Verification](https://docs.hackerone.com/en/articles/8399430-id-verification)
- [HackerOne — Get Started as a Hacker](https://docs.hackerone.com/en/articles/18984387-get-started-as-a-hacker)
- [Veriff — supported countries and documents](https://www.veriff.com/wp-content/uploads/2025/05/supported-countries.pdf)
- [Bugcrowd — Setting Up Payment Methods](https://docs.bugcrowd.com/researchers/payments/setting-up-payment-methods/)
- [Bugcrowd — Setting Up Bank Transfer](https://docs.bugcrowd.com/researchers/payments/setting-up-payment-methods/setting-up-bank-transfer-payment-method/)
- [Bugcrowd — W-8BEN substitute for non-US individuals](https://docs.bugcrowd.com/researchers/payments/setting-up-payment-methods/submitting-tax-form-for-non-us-person-individual/)

## 4. Azure AI: identify the resource before deciding scope

The Azure bounty requires a vulnerability in an eligible in-scope Azure service, a qualifying severity, reproduction on the latest fully patched version, and a report with enough information for Microsoft to reproduce and fix the issue. The authoritative scope is the program's **Discover Services** list; the public page indicates that the scope view requires an Azure sign-in. Partner services, Marketplace services and services owned by another Microsoft bounty program must not be assumed in scope.

The product naming is changing:

- **Azure AI Services / Azure Cognitive Services** is now referred to as **Foundry Tools** in current Microsoft documentation.
- Foundry Tools continue to use the Azure resource type `Microsoft.CognitiveServices/accounts`; the `AIServices` kind covers relevant Foundry services and capabilities.
- **Azure AI Search** was renamed **Foundry IQ** in November 2026. Its resource provider/type remains `Microsoft.Search/searchServices`.

Therefore “Azure AI” is not a sufficiently precise scope label. Before upgrading `microsoft_ai_1`, record:
1. The exact service/product name shown in the candidate source.
2. The resource provider and resource type, where applicable.
3. The target hostname or endpoint.
4. The matching entry in the signed-in Azure bounty scope list.
5. The vulnerability class and qualifying impact.
6. Whether the service is covered by a different Microsoft program.

**Treatment for `microsoft_ai_1`:** remain `CONDITIONAL_GO` until those fields are attached to the candidate. Do not assume that Azure OpenAI, Foundry Tools, Foundry IQ and every service integrated into the Foundry portal share one bounty scope.

Sources:
- [Microsoft Azure Bounty Program](https://www.microsoft.com/en-us/msrc/bounty-microsoft-azure)
- [Microsoft Foundry — migrate from the classic portal / terminology mapping](https://learn.microsoft.com/en-us/azure/foundry/how-to/navigate-from-classic)
- [Microsoft Learn — Foundry IQ (formerly Azure AI Search) naming and resource provider](https://learn.microsoft.com/en-us/azure/search/whats-new)

## 5. Superteam Earn: shared pools and content campaigns are not individual bounties

The current public listings reviewed include examples that must not be ranked as fixed per-task bounty rewards:

### MultiHopper Build & Route Challenge

The listing is tagged **Global** and publishes a **$5,000 USDC total prize pool**, split across the top three places. Eligibility requires shipping a Solana product integrated with MultiHopper, completing production onboarding and generating at least **$100,000 of qualifying production volume per product** during the measurement window. The final allocation depends on verified qualifying volume and the eligible winners; the campaign terms also condition the initial pool on aggregate volume. This is a substantial product-and-adoption competition, not a small, individually payable bug bounty.

### TokenPocket Holiday Creator Challenge

The listing is tagged **Global** and offers a **$1,000 USDC shared pool across 30 winners**. Its stated submission deadline is **January 4, 2027 at 23:59 UTC+8**, equivalent to **January 4, 2027 at 12:59 in Buenos Aires (UTC−3)**. It requires original public content about wallet features and is judged partly on organic views and partly on quality. It is a content campaign, not a technical vulnerability bounty.

Neither example can be mapped to `superteam_ear_001` without the candidate's actual title and URL. The presence of a listing on an Argentina regional page would not, on its own, establish that the listing is exclusive to Argentina or that its sponsor can pay an Argentine researcher.

**Treatment for `superteam_ear_001`:** do not promote, downgrade or replace the record based on these examples. Match its exact URL first; then capture listing state, geography tag, deadline, award model, task requirements and payout terms. Keep shared pools separate from individual task amounts.

Sources:
- [MultiHopper Build & Route Challenge](https://superteam.fun/earn/listing/multihopper-build-and-route-challenge-up-to-dollar50000-revenue-share-1/)
- [TokenPocket Holiday Creator Challenge](https://superteam.fun/earn/listing/tokenpocket-holiday-creator-challenge/)

## Data-integrity and implementation boundary

At the time of this repository review, the default branch did not contain the Hermes artifacts `data/workbank.json`, `WORKBANK_INTEGRITY_REPORT.md` or `next_actions.txt`. This memo therefore does not claim to reproduce or verify the six GO reward amounts, the reported **$1,190** total, or the candidate-to-source mapping beyond the IDs explicitly provided in the task summary.

No WorkBank candidate status, payout value, account state or runtime record is changed by this memo. No report was submitted to a bounty program, no account was accessed, and no payment was recorded.

Before changing canonical WorkBank state, obtain the exact candidate records with their original URLs and match each to the evidence above. Advertised rewards remain research data; income remains **USD 0** until an external receipt is verified.


## 6. Latest Hermes-reported WorkBank snapshot (user-provided, not file-verified here)

A subsequent Hermes completion report supplied on 2026-12-30 states that the 13-candidate WorkBank audit is complete and that the generated local artifacts are internally consistent:

| Status | Count | Candidate IDs |
|---|---:|---|
| `GO` | 6 | `immunefi_0`, `immunefi_1`, `sherlock_0`, `sherlock_1`, `immunefi_2`, `gitcoin_1` |
| `CONDITIONAL_GO` | 4 | `microsoft_ai_0`, `openai_0`, `microsoft_ai_1`, `openai_1` |
| `NO-GO` | 3 | `algora_rudderstack_go`, `algora_appflowy_flutter`, `algora_trigger_dev` |
| **Total** | **13** | |

The same report states:

- Sum of the six `reward_go_actual` values: **USD 1,190**.
- Arithmetic mean: **USD 198.33 per GO candidate** (USD 1,190 ÷ 6 = USD 198.333…).
- The former USD 199,000 total was an arithmetic/data interpretation error and is superseded by the reported USD 1,190 figure.
- External income remains **USD 0** until an actual receipt is independently verified.

### Remaining candidate-level blockers

- `microsoft_ai_0`: keep `CONDITIONAL_GO` until the original Copilot URL is attached to the detailed standard-program terms; do not apply the expired M365 event maximum.
- `microsoft_ai_1`: keep `CONDITIONAL_GO` until the exact Azure AI / Foundry service and its eligible resource scope are identified.
- `openai_0` and `openai_1`: remain separate Security and Safety program records; no cross-program reward addition.
- `superteam_ear_001`: still cannot be matched to a specific listing without its original title and URL. The 13-item breakdown above does not list this ID, so it must not be silently counted as a fourteenth candidate or substituted for one of the named IDs.
- Argentina payout readiness on HackerOne and Bugcrowd remains account-level verification work, despite the public documentation review.

### Provenance limitation

This section records the latest Hermes report exactly as supplied by the user. At the time it was added, `data/workbank.json`, `WORKBANK_INTEGRITY_REPORT.md`, `next_actions.txt` and `timezones.yaml` were not present on the GitHub `main` branch or in this documentation branch. The underlying candidate records and six individual reward values therefore have **not** been independently re-read from GitHub in this update.

The USD 1,190 sum and 13 candidate states are consequently recorded as **Hermes-reported local results**, not as a GitHub-verified canonical WorkBank snapshot. Do not update candidate statuses or runtime data on the basis of this section alone. Once the JSON and report are published on a review branch, compare each ID, source URL, `reward_go_actual`, status and evidence timestamp before syncing any data.

No account, reward, eligibility or runtime WorkBank state was changed by this documentation update.
