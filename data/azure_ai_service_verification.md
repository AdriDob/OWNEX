# Azure AI service verification — `microsoft_ai_1`

**Verified:** 2026-12-30  
**Repository context:** OWNEX / WorkBank integrity audit  
**Evidence status:** external product taxonomy verified; candidate-specific bounty-scope evidence unavailable.

## Decision

`microsoft_ai_1` remains **`CONDITIONAL_GO`**.

The label “Azure AI Services” is too broad to identify one target. Microsoft has renamed the portfolio to **Foundry Tools**, while **Microsoft Foundry** is the platform name and **Foundry IQ** is a separate search product. A shared product-family name is not proof that a specific service, resource or hostname is eligible for the Microsoft Azure Bounty Program.

## 1. Current product and resource mapping

| Service / product | Provider and resource type | Kind / notes | Endpoint pattern |
|---|---|---|---|
| Microsoft Foundry resource | `Microsoft.CognitiveServices/accounts` | `AIServices`; supports agents, evaluations, Azure OpenAI, Speech, Vision, Language and Content Understanding | `https://<resource>.services.ai.azure.com/api/projects/<project>` |
| Foundry project | `Microsoft.CognitiveServices/accounts/projects` | Child resource of a Foundry `AIServices` account | Project endpoint above |
| Standalone Azure OpenAI | `Microsoft.CognitiveServices/accounts` | `OpenAI` in Microsoft's resource-abbreviation reference | `https://<resource>.openai.azure.com/openai/v1` |
| Foundry Tools multi-service account | `Microsoft.CognitiveServices/accounts` | `CognitiveServices` in Microsoft's resource-abbreviation reference | `https://<resource>.cognitiveservices.azure.com/` |
| Foundry Tools services | `Microsoft.CognitiveServices/accounts` | Service-specific; product portfolio includes Computer Vision, Content Safety, Document Intelligence, Language, Translation, Speech and related tools. Read actual ARM `kind`. | Usually a service/resource-specific Cognitive Services endpoint |
| Foundry IQ (formerly Azure AI Search) | `Microsoft.Search/searchServices` | Separate resource provider and governance boundary; do not classify as a Cognitive Services account | `https://{service-name}.search.windows.net` |
| Legacy Foundry hub/project | `Microsoft.MachineLearningServices/workspaces` | Legacy `Hub` / `Project` kind architecture; not the current `AIServices` Foundry resource | Workspace-specific |

**Important detail:** current Microsoft docs identify the resource provider and resource type, but the `kind` label differs across individual products and documentation views. Microsoft describes the ARM `kind` field as a string rather than a universal fixed enum. Capture the exact live ARM resource JSON. Do not infer a kind from a family name.

## 2. Azure Bounty Program eligibility

The current [Microsoft Azure Bounty Program](https://www.microsoft.com/en-us/msrc/bounty-microsoft-azure) states:

- Awards: **USD 300–40,000**, subject to category, severity and report completeness.
- Eligible severity: **Critical or Important**.
- The service must be listed in the program's **Discover services – Microsoft Azure** scope list.
- The issue must be previously unknown, reproducible on the latest fully patched version, and demonstrate qualifying security impact on the specified service.
- Submit through the MSRC Researcher Portal, following the Rules of Engagement.
- Partner services, Marketplace services and services covered by another program are excluded.

The Discover Services URL opens the Azure portal and requires an authenticated Azure account. Public product documentation cannot substitute for checking the actual signed-in scope list.

MSRC's November 30, 2026 clarification explicitly states that the presence of a service in the Azure portal alone does not make a finding bounty-eligible. The specific bounty program scope, exclusions and demonstrated impact must be checked.

## 3. Award guidance (not an individual reward)

Current complete-report table examples:

| Root-cause category | Critical | Important |
|---|---:|---:|
| Deserialization of untrusted data | USD 40,000 | USD 20,000 |
| Code injection | USD 40,000 | USD 20,000 |
| Authentication issues | USD 30,000 | USD 15,000 |
| SQL / command injection | USD 20,000 | USD 10,000 |
| Improper access control | USD 12,000 | USD 7,500 |
| SSRF | USD 12,000 | USD 7,500 |
| Information disclosure | USD 12,000 | USD 7,500 |
| Other listed categories, e.g. input validation / XSS / CSRF | USD 6,000 | USD 3,000 |

Not-complete reports receive smaller values; Moderate and Low are listed as USD 0 in the Azure schedule. These figures are conditional program guidance, not fixed task amounts. WorkBank must classify a program-wide ceiling as `program_max_payout`, never `task_amount`.

## 4. Current candidate-level evidence

| Required field | Evidence currently available | Status |
|---|---|---|
| Original `microsoft_ai_1` source URL | Not present in the GitHub snapshot inspected | Missing |
| Exact Foundry / Azure AI service | Only generic “Azure AI Services” family label | Missing |
| Target hostname / API endpoint | Not supplied | Missing |
| ARM resource ID and type | Not supplied | Missing |
| Exact ARM `kind` | Not supplied | Missing |
| Discover Services scope-list match | Requires Azure sign-in; not available in public page | Unverified |
| Partner / Marketplace / other-program exclusion | Cannot decide without exact target | Unverified |
| Vulnerability root cause and qualifying impact | Not supplied | Missing |

### Candidate verdict

**Keep `microsoft_ai_1` as `CONDITIONAL_GO`.**

Do not promote it because Foundry Tools is part of the Azure AI product family. Do not classify a Foundry IQ target as a Cognitive Services target. Do not assign a vulnerability category or expected reward before the exact asset and issue are identified.

## 5. Minimum evidence to close the gate

1. Original candidate source URL and exact product/service name.
2. Target hostname and affected endpoint.
3. Redacted ARM metadata: resource type, provider namespace, `kind`, and relevant child resource.
4. Evidence that the exact service is present in the signed-in MSRC Discover Services list.
5. Confirmation that the target is not a partner/Marketplace service or owned by another bounty program.
6. Vulnerability root cause, Critical/Important severity, latest-patch reproduction and qualifying security impact.

Do not share subscription IDs, tenant IDs, resource names, secrets, API keys or customer data in public reports. Redact account-specific identifiers before attaching evidence to repository documentation.

## Sources

- [Microsoft Azure Bounty Program](https://www.microsoft.com/en-us/msrc/bounty-microsoft-azure)
- [MSRC — Evolving the Azure and Identity Bounty Programs, November 30, 2026](https://www.microsoft.com/en-us/msrc/blog/2026/11/evolving-the-microsoft-azure-identity-bounty-programs)
- [Microsoft Foundry architecture](https://learn.microsoft.com/en-us/azure/foundry/concepts/architecture)
- [Microsoft Foundry migration terminology](https://learn.microsoft.com/en-us/azure/foundry/how-to/navigate-from-classic)
- [Foundry SDKs and endpoints](https://learn.microsoft.com/en-us/azure/foundry/how-to/develop/sdk-overview)
- [Azure resource abbreviation / provider mapping](https://learn.microsoft.com/en-us/azure/cloud-adoption-framework/ready/azure-best-practices/resource-abbreviations)
- [Foundry IQ / Azure AI Search change](https://learn.microsoft.com/en-us/azure/search/whats-new)

## Implementation boundary

This report records external program and product documentation only. No Azure account was accessed, no Azure resource was queried, no candidate status or WorkBank runtime record was changed, and no vulnerability testing or submission was performed.
