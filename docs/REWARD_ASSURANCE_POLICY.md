# OWNEX — Reward Assurance & Prioritization Policy

Status: implemented as a conservative ranking contract; source-level extraction and independent verification remain incremental.

## Objective

Prioritize public, actionable opportunities with a concrete reward amount or a published fixed reward schedule. Do not let large headline numbers dominate the queue when they are only program ceilings or shared contest pools.

## Canonical reward bases

| Basis | Meaning | Ranking treatment |
|---|---|---|
| `task_amount` | A concrete amount attached to one issue/task | May enter per-task EV and reward/hour calculations |
| `fixed_reward_schedule` | A public per-finding schedule with independently source-verified terms and a representative `typical_reward_usd` | Uses the representative amount, never the program maximum |
| `program_max_payout` | Maximum payout advertised for an entire security program | Display as advertised ceiling; excluded from per-task EV and reward/hour |
| `shared_prize_pool` | Total contest/audit prize pool shared across findings or winners | Display as pool; receives zero task-ranking credit unless an individual award is independently established |
| `unknown` | Amount or reward basis cannot be established | No per-task EV credit |
| `not_task_reward` | Sponsorship, employment, freelance or other out-of-scope compensation | Excluded from reward-task prioritization |

## Verification contract for fixed program schedules

A program is classified as `fixed_reward_schedule` only when the canonical curated `LiveOpportunity.reward_terms` field contains:

- `reward_terms.basis = "fixed_reward_schedule"`
- `reward_terms.verification_status = "source_verified"`
- a well-formed HTTPS `reward_terms.evidence_url` with a hostname and no embedded user credentials, pointing to the public program policy
- a finite, positive numeric `reward_terms.typical_reward_usd` representing a typical published finding tier, not the maximum

Malformed URLs, non-HTTPS URLs, non-finite values (`NaN` / infinities), booleans, non-numeric values, and non-positive amounts fail closed to `program_max_payout`.

A reported amount, generic funded badge, platform name, program maximum, or unverified scrape is insufficient. Missing/invalid evidence remains `program_max_payout`.

## Currency normalization and USD ranking

- Nominal reward amount and currency are retained separately.
- Only amounts natively denominated in USD receive USD reward-ranking credit in this implementation.
- EUR, SOL, USDC, USDT and other non-USD currencies remain visible as nominal amounts with `reward_value_status=UNCONVERTED_CURRENCY`; they receive zero USD reward-ranking credit.
- OWNEX does not infer a 1:1 USD peg for stablecoins or invent an FX conversion. A future conversion layer must provide a dated rate, source and evidence independently of the task reward.
- When a task reward is unconverted, USD gross/net-per-hour and profitability status remain unknown (`null`), not a fabricated USD loss or gain.

## Economic and operational safeguards

- Advertised amounts are not accepted rewards, payouts, or verified external income.
- Escrow is a separate funding-evidence dimension; this change does not infer escrow from a published reward schedule.
- Argentina eligibility and payout-rail verification remain independent gates.
- Account/KYC, experience, interview, assessment, scope, program activity, and competition checks remain independent.
- Security-program discovery does not authorize live-target testing. Human approval remains required for testing, submission, and any external action.
- A contest's total prize pool must never be attributed to one researcher or one finding.
- If no calibrated acceptance probability exists, the score is a conservative prioritization heuristic, not a claim of expected cash.

## Data contract for adapters / manual verification

Only a trusted verification step may populate `LiveOpportunity.reward_terms`; raw adapter payloads must not self-assert `source_verified`. The field is persisted separately from untrusted feed text. Until independent verification is recorded, security program listings remain `program_max_payout` and do not receive task-level reward credit.

Example:

```json
{
  "reward_terms": {
    "basis": "fixed_reward_schedule",
    "verification_status": "source_verified",
    "evidence_url": "https://example.org/security/policy",
    "typical_reward_usd": 250
  }
}
```

This policy does not mark funds as escrowed, payouts as guaranteed, or revenue as earned. Unrecognized reward-basis values fail closed and receive zero task-ranking credit. Non-USD rewards are preserved as nominal amounts but are not converted into USD ranking or profitability metrics without a separately evidenced FX mechanism.


## Argentina payout-readiness gate

Reward assurance and payout readiness are separate dimensions. A source-backed reward schedule does not prove that a researcher in Argentina can receive payment. Only independently curated payout_terms are trusted; adapter payloads and scraped metadata cannot self-assert source verification.

- VERIFIED: Argentina is explicitly supported and method, currency, network when relevant, KYC requirement, minimum payout, fee disclosure, HTTPS policy evidence and verification timestamp are present.
- CONDITIONAL: Argentina is listed but one or more payout details are missing or not source-verified. Verification timestamps must include an explicit UTC offset; timezone-naive timestamps are insufficient.
- INELIGIBLE: Argentina is explicitly excluded or absent from an authoritative supported-country list.
- UNKNOWN: country support itself has not been verified.

Missing KYC information is not equivalent to no KYC. A USDC reward is not proof that USDC payout is supported. The gate is an evidence label, not a payout guarantee, and it does not initiate account creation, KYC, payment, wallet connection or submission. Reverify terms when policies change.
