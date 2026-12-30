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

## 4. Azure AI / Foundry: service taxonomy verified, bounty membership still conditional

### What Microsoft has renamed

Microsoft's current terminology separates the platform from the individual tools:

- **Microsoft Foundry** is the current AI platform name (formerly Azure AI Foundry / Azure AI Studio).
- **Foundry Tools** is the current portfolio name for the former Azure Cognitive Services / Azure AI Services family.
- **Foundry IQ** is the November 2026 name for Azure AI Search. It remains a separate Azure service and resource provider; it is not merely another Foundry Tools name.

### Exact Azure resource/provider distinctions

| Product / workload | Azure resource provider and type | Kind / technical identifier | Notes |
|---|---|---|---|
| Microsoft Foundry resource | `Microsoft.CognitiveServices/accounts` | `AIServices` | Platform resource; Microsoft documents Agents, Evaluations, Azure OpenAI, Speech, Vision, Language and Content Understanding capabilities. |
| Foundry project | `Microsoft.CognitiveServices/accounts/projects` | Child resource of `AIServices` | Subresource under a Foundry account, not a separate top-level account. |
| Standalone Azure OpenAI | `Microsoft.CognitiveServices/accounts` | `OpenAI` in Microsoft's resource abbreviation guidance | Separate deployment shape from a Foundry project endpoint; endpoint pattern `https://<resource>.openai.azure.com/openai/v1`. |
| Foundry Tools multi-service account | `Microsoft.CognitiveServices/accounts` | `CognitiveServices` in Microsoft's resource abbreviation guidance | Can expose multiple prebuilt AI tools through a Cognitive Services endpoint. |
| Foundry Tools individual services | `Microsoft.CognitiveServices/accounts` | Service-specific; examples in current docs include Speech, Language and Vision | Product-specific services include Vision, Speech, Language, Content Safety, Document Intelligence and Translation. The exact ARM `kind` must be read from the actual resource, not inferred from the marketing family name. |
| Foundry IQ (formerly Azure AI Search) | `Microsoft.Search/searchServices` | Search service resource | Separate provider and governance boundary. Endpoint remains `https://{service-name}.search.windows.net`. |
| Legacy Foundry hub / project | `Microsoft.MachineLearningServices/workspaces` | `Hub` / `Project` | Older hub-based architecture; do not confuse with current `AIServices` Foundry resource. |

Microsoft's current Foundry architecture documentation maps `Microsoft.CognitiveServices` to Foundry, Azure OpenAI, Speech, Language and Vision, and `Microsoft.Search` to Foundry IQ. The current portal/SDK reference identifies service endpoint families:
- Foundry project: `https://<resource-name>.services.ai.azure.com/api/projects/<project-name>`
- Azure OpenAI: `https://<resource-name>.openai.azure.com/openai/v1`
- Foundry Tools: `https://<resource-name>.cognitiveservices.azure.com/`

The same `Microsoft.CognitiveServices/accounts` type can represent different services and kinds. The current architecture article and resource-abbreviation guidance do not use identical kind labels for every individual tool; consequently, the resource ID, exact `kind`, endpoint host and service-specific API are required evidence. Do not normalize every Azure AI candidate to `AIServices`.

### What the Azure bounty actually covers

The current [Microsoft Azure Bounty Program](https://www.microsoft.com/en-us/msrc/bounty-microsoft-azure) states awards of **$300–$40,000 USD**. A bounty submission must:
1. Affect a service included in the program's **Discover services – Microsoft Azure** scope list.
2. Be a previously unknown vulnerability of **Critical or Important** severity.
3. Reproduce on the latest fully patched version.
4. Demonstrate qualifying security impact on the specified service and include enough information for Microsoft to reproduce and fix it.
5. Be submitted through the MSRC Researcher Portal and comply with Microsoft's Rules of Engagement.

The Discover Services link opens the Azure portal and requires an authenticated Azure account to view the actual service list. This public audit session cannot authenticate into the user's portal or inspect that private scope list.

The November 30, 2026 MSRC scope update adds an important distinction: **a service appearing in the Azure portal does not, by itself, make the finding eligible for an Azure bounty**. The researcher must check the Azure bounty page's scope and exclusions and prove qualifying impact on that specified service. Partner services, Marketplace services and services covered by another program are excluded from the Azure program. Microsoft Entra ID, for example, belongs to the Identity Program.

### Award schedule is not an opportunity amount

The current Azure bounty table is organized by vulnerability root cause, severity and report completeness. Examples for a complete report:

| Vulnerability category | Critical | Important |
|---|---:|---:|
| Deserialization of untrusted data | $40,000 | $20,000 |
| Code injection | $40,000 | $20,000 |
| Authentication issues | $30,000 | $15,000 |
| SQL / command injection | $20,000 | $10,000 |
| Improper access control | $12,000 | $7,500 |
| SSRF | $12,000 | $7,500 |
| Information disclosure | $12,000 | $7,500 |
| Other listed categories (e.g. input validation, XSS, CSRF, path traversal) | $6,000 | $3,000 |

Not-complete reports receive lower amounts in the table; Moderate and Low are $0 in this Azure bounty schedule. These are conditional program award values, not a fixed task payment or expected income. A WorkBank record must treat the headline program ceiling as `program_max_payout`, not `task_amount`.

### Candidate decision: `microsoft_ai_1`

**External taxonomy research: complete. Candidate-level bounty scope verification: blocked / not complete.**

The Hermes record currently provides only the broad label “Azure AI Services” / Foundry Tools. It does not provide the original source URL, exact service, target hostname, Azure ARM resource ID/type/kind or a matching entry from the authenticated Discover Services list.

Therefore:
- Keep `microsoft_ai_1` as **`CONDITIONAL_GO`**.
- Do not promote it based solely on Foundry Tools being part of the Microsoft AI family.
- Do not merge Foundry IQ / `Microsoft.Search` or legacy `Microsoft.MachineLearningServices/workspaces` into a generic Cognitive Services target.
- Do not set a vulnerability category or bounty amount until a target-specific issue class and qualifying impact are established.
- No candidate state or WorkBank payout figure was changed by this research.

**Evidence required to close the candidate gate:**
1. Original WorkBank source URL and exact service/product name.
2. Target host / endpoint and any affected API path.
3. Azure ARM resource ID, `type`, `kind`, provider namespace and relevant child resource (redact subscription/resource identifiers before sharing outside the account).
4. Proof that the exact service appears in the signed-in MSRC Discover Services scope list.
5. Confirmation it is not partner/Marketplace scope or owned by a different bounty program.
6. Vulnerability root cause, Critical/Important severity, reproducibility on the latest fully patched service and demonstrable security impact.

Sources:
- [Microsoft Azure Bounty Program](https://www.microsoft.com/en-us/msrc/bounty-microsoft-azure)
- [MSRC: Evolving the Azure and Identity Bounty Programs — November 30, 2026](https://www.microsoft.com/en-us/msrc/blog/2026/11/evolving-the-microsoft-azure-identity-bounty-programs)
- [Microsoft Foundry architecture and Azure resource providers](https://learn.microsoft.com/en-us/azure/foundry/concepts/architecture)
- [Microsoft Foundry terminology migration: Azure AI Services → Foundry Tools](https://learn.microsoft.com/en-us/azure/foundry/how-to/navigate-from-classic)
- [Microsoft Foundry SDKs and endpoints](https://learn.microsoft.com/en-us/azure/foundry/how-to/develop/sdk-overview)
- [Azure resource abbreviations and resource-provider mappings](https://learn.microsoft.com/en-us/azure/cloud-adoption-framework/ready/azure-best-practices/resource-abbreviations)
- [Foundry IQ / Azure AI Search rename and resource type](https://learn.microsoft.com/en-us/azure/search/whats-new)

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
