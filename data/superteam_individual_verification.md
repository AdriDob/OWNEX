# Superteam Earn — individual verification record

**Review date:** 2026-12-30  
**Candidate under review:** `superteam_ear_001`  
**Repository:** `AdriDob/OWNEX`  
**Review type:** external evidence review; candidate source-record crosswalk remains blocked.

## 1. Executive verdict

**Candidate mapping: UNRESOLVED. Do not promote to `GO`.**

The Hermes-provided discovery summary reports `reward=5000`, `argentina_eligible=true`, and payment methods `USDC` / `PayPal`. The referenced file `data/discovery_new/discovery_20261230_142438.json` was not available in the local workspace mounted for this review and is not present in the accessible PR branch. The exact title and source URL therefore cannot be recovered from the canonical record during this pass.

A currently visible listing on Superteam Earn's Argentina page has a matching displayed prize figure of **5,000 USDC**:

- **Possible match only:** MultiHopper Build & Route Challenge | Up to $50,000 + Revenue Share
- **Official URL:** https://superteam.fun/earn/listing/multihopper-build-and-route-challenge-up-to-dollar50000-revenue-share-1/
- **Listing ID mapping:** not proven; do not fill the original URL into `superteam_ear_001` without the discovery JSON or another original record.

## 2. Possible listing: MultiHopper Build & Route Challenge

| Field | Public listing evidence |
|---|---|
| Sponsor | MultiHopper |
| Superteam listing type | Bounty |
| Geography | Global |
| Prize displayed | 5,000 USDC total prizes |
| Displayed distribution | 3,000 USDC (1st), 1,250 (2nd), 750 (3rd) |
| Winner announcement | January 25, 2027 |
| Submission deadline | Not stated as a definitive absolute date in the visible official listing text |
| Third-party deadline snapshot | January 11, 2027, 15:59 CST = January 11, 2027, 18:59 Buenos Aires (UTC−3); provisional only |
| Nature of work | Build, integrate, launch and grow a production Solana product |
| Reward model | Shared prize pool; volume-conditioned and proportionally allocated |
| Technical security bounty? | No. It is not a vulnerability-report bounty. |

### Prize-model caveat

The listing's headline describes a $5,000 pool and says $5,000 is guaranteed for winners, but the detailed terms conflict with that statement:

- The draft terms say the initial $5,000 award is conditional on **$2 million aggregate qualifying transaction volume**.
- The terms say fixed prize fields are placeholders and the intended formula is volume-proportional.
- The top three eligible products share the funded pool by verified qualifying volume.
- The pool can grow to $50,000 if aggregate qualifying transaction volume reaches $20 million across entrants.

Accordingly, the displayed 5,000 USDC is not an unconditional individual payment. Treat it as a shared and conditional campaign pool, with the precise award terms requiring sponsor confirmation.

### Participation requirements

A participant/team must:

1. Ship a working Solana product integrated with MultiHopper and complete production onboarding.
2. Generate at least **$100,000 of qualifying production volume per product** during the common measurement period.
3. Use the integrated product itself to generate qualifying volume; devnet volume does not count.
4. Pass functionality, security and genuine-usage review.
5. Provide the live product URL, demo, repository/review access, technical documentation, registered integration identifier and verifiable transaction evidence, plus a qualifying-volume summary and traction metrics.
6. Submit through Superteam Earn.

Ranking is based on verified fee-adjusted volume. The listing states that fewer than three eligible teams share the pool proportionally, and no eligible teams means no awards.

## 3. Superteam participation, identity and payment

Official Superteam Earn FAQ:

- A participant must sign up, verify email and create a talent profile before applying/submitting.
- For **Superteam / Solana-sponsored listings**, winners must complete KYC through the payment form; the FAQ says payment is expected within seven days after submitting the form.
- For **external sponsor listings**, rewards are generally paid to the wallet associated with the winner's Superteam Earn account. External sponsors may additionally request an invoice, KYC or other documentation.

The Terms of Use say partner-to-winner payments may be fiat or crypto/digital tokens as privately agreed. This is not a guarantee of a specific method for a particular listing.

MultiHopper is identified as the external sponsor. Thus the general external-sponsor payout path is relevant, but the available public evidence does not prove:
- that this sponsor will pay this particular award in USDC;
- that PayPal is available for this listing;
- that the sponsor waives KYC or invoice requirements;
- that either USDC or PayPal is enabled/configured on the candidate's individual account.

The Hermes-reported `['USDC', 'PayPal']` remains **unverified candidate metadata**, not account-level payment proof.

## 4. Argentina eligibility

The possible MultiHopper listing is tagged **Global** and is visible from Superteam Earn's Argentina region page. This is evidence of listing-level geographic availability from the Argentina feed, not an account-specific payout guarantee or proof of Argentina exclusivity.

The platform Terms exclude jurisdictions where use would be illegal and users subject to relevant sanctions. The public terms do not provide a full country-by-country payout eligibility table. No Argentina-specific restriction is stated on the possible listing.

**Decision:** Argentina compatibility is provisionally supported at listing/geography level; the account's payout readiness and the sponsor's acceptance of an Argentine winner/payment route remain unverified.

## 5. Candidate-state treatment

| Field | Decision |
|---|---|
| `superteam_ear_001` title | Unresolved until original source JSON is recovered |
| `superteam_ear_001` URL | Unresolved until original source JSON is recovered |
| `reward=5000` | Do not treat as an individual task amount; possible match is a shared pool |
| WorkBank state | No change; keep unresolved / conditional pending record crosswalk |
| Payment methods | Do not mark USDC or PayPal account-ready |
| Argentina eligibility | Provisional at public listing level only |
| First-payout EV | Do not credit the 5,000 USDC pool |
| Verified external income | USD 0; no receipt evidenced |

## 6. Required evidence to close the crosswalk

Recover the exact original `data/discovery_new/discovery_20261230_142438.json` from the local canonical repository/worktree or publish it to a dedicated review branch. Confirm the record's:
- exact `title`;
- exact `url` / `source_url`;
- sponsor, category and listing type;
- currency and whether `reward` is a pool or a per-winner amount;
- observed timestamp and deadline;
- original geography and payment metadata.

Then compare the recovered URL to the official Superteam page and check the logged-in account's available payout instructions. Until that evidence exists, the MultiHopper link remains a possible match, not a verified match.

## Sources

- Superteam Earn FAQ: https://docs.superteam.fun/the-superteam-handbook/community/faqs/superteam-earn-faq
- MultiHopper official listing: https://superteam.fun/earn/listing/multihopper-build-and-route-challenge-up-to-dollar50000-revenue-share-1/
- Superteam Earn Argentina: https://superteam.fun/earn/regions/argentina
- Superteam Earn Terms of Use (effective June 24, 2026): https://superteam.fun/earn/terms-of-use.pdf
- Third-party Superteam listing snapshot captured December 30, 2026 (deadline cross-check only): https://www.blockchainiq.co/x402/bounties?sort=newest&source=superteam-earn
