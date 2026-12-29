# OWNEX Prediction Bot Lab — paper-only release

**State:** isolated paper calculators implemented; automated venue feeds and real execution are not enabled.

## Purpose

This module hosts two research strategies previously studied for prediction markets:

1. **Complete-Set Arbitrage:** compare independent YES and NO ask books, model independent fills, include fee and gas assumptions, and estimate payout only for matched complete sets.
2. **Market Making:** estimate round-trip spread capture after maker fees, verified rebates, adverse-selection markout, and gas/cost assumptions.

The calculators accept caller-supplied snapshots. No source is silently queried and missing data is not fabricated.

## Capital boundary

- Default scenario budget: **USD 2.00**.
- Hard maximum per scenario: **USD 5.00**.
- These values are virtual simulation limits. They are not deposits, wallets, balances, or authorization to spend.
- Scenarios are stored in OWNEX_DATA_DIR/prediction_intelligence/paper_scenarios.jsonl, separate from the real financial ledger.
- Simulation results do not update Financial Truth, verified income, or external asset balances.

## Execution boundary

LIVE_ORDER_ENABLED, FUNDS_TRANSFER_ENABLED, and WITHDRAW_ENABLED are hard-coded false in this module. The API exposes status, scenario history, and paper-calculation endpoints only. It does not expose start-order, sign, submit, cancel, deposit, transfer, or withdrawal routes.

Polymarket is archive-only in this module. Kalshi, Limitless, Predict.fun, and Opinion remain pending eligibility/legal review and have no active market-data adapter here. Manifold is play-money research only. Metaculus is forecasting-only; OWNEX's existing public connector does not submit predictions.

The generic connection permission ladder remains a separate system. This module does not request or grant LIVE_TRADING_AUTHORIZED and must not be connected to any venue live-order adapter.

## Evidence requirements

### Complete-set arbitrage

- Snapshot timestamp must be timezone-aware and no older than five minutes.
- YES and NO asks are consumed independently.
- The caller supplies independent fill ratios; they are assumptions, not guarantees.
- Any unmatched leg is reported as unhedged inventory and receives zero recovery value in the conservative net calculation.
- The API has no trusted fee/gas oracle yet; it forcibly marks both cost sources unverified even if a client tries to submit verification flags. No API-generated scenario can qualify for paper backtesting in this release.
- Redemption at USD 1 per matched set is an explicit model assumption, not proof that a venue permits or supports redemption.

### Market making

- Caller supplies filled notional, round-trip spread, total fees, rebates, adverse-selection markout, and gas.
- An ASSUMPTION can produce an estimate but never qualify as observed paper performance.
- A caller-supplied REPLAY_OBSERVED flag or text reference is not accepted as proof. This release labels it REPLAY_REFERENCE_UNVERIFIED and never qualifies it for paper backtesting.
- The API forcibly marks fee, rebate and gas sources unverified. A future replay verifier must validate immutable raw fills, timestamps, venue/source, fee/rebate schedules and markout before any sample can qualify.
- No queue position, fill probability, incentives, or rebate is invented by the engine.

## API

- GET /api/prediction-intelligence/status
- GET /api/prediction-intelligence/scenarios?limit=50
- POST /api/prediction-intelligence/simulate/complete-set
- POST /api/prediction-intelligence/simulate/market-making

## Not complete yet

This release is a deterministic research and paper-calculation slice, not a continuously running trading bot. Remaining work before an unattended paper pilot:

1. Independently verify a provider is legally accessible from Argentina and document its terms.
2. Implement a public-data-only adapter for that provider and prove timestamps, order-book depth, and fee metadata.
3. Add a replay collector with durable raw snapshots and source provenance.
4. Add a scheduler with leases, pause/resume, stale-feed shutdown, and restart recovery.
5. Run out-of-sample replay/backtests with partial fills, queue position, fees, gas, rebates, adverse selection, and drawdown.
6. Only then evaluate whether a separate, explicit real-money approval workflow is appropriate.

No projected APY, win rate, or capital-multiplication promise is made.


## Approved-read-only adapter scaffold: Limitless

**Implementation state:** adapter and snapshot persistence are present; connection remains disabled by default.

The official Limitless developer docs describe public active-market discovery and public CLOB orderbook reads. The connector only calls those GET endpoints. It filters discovery results to CLOB markets, converts position-token sizes from raw six-decimal units to shares, and derives the complementary NO book by inverting YES prices. A single YES book contains the displayed liquidity for both outcomes after the documented conversion.

### Mandatory activation gates

Both controls must be true before the API can contact Limitless:

1. Server environment flag: `OWNEX_PREDICTION_LIMITLESS_LEGAL_REVIEW_APPROVED=1`. This is an operator attestation that the Argentina-specific legal/eligibility review has been completed; it is not set by this PR.
2. OWNEX connection permission for provider `limitless`: `READ_ONLY` or higher, granting `PUBLIC_DATA_READ`. The permission ladder remains deny-by-default.

If either gate is absent, provider status remains `READ_ONLY_PENDING_REVIEW` and market-data endpoints return HTTP 403 without contacting Limitless.

The Limitless Terms of Service (last updated September 15, 2026) list certain unavailable jurisdictions and separately require the user to ensure use is permitted by applicable local law. Argentina is not named in the enumerated country list, but that absence does not establish that prediction-market use is lawful or permitted for a particular person in Argentina. The legal gate therefore remains closed until separately reviewed.

### Snapshot caveats

- The orderbook endpoint returns the current live GTC book for one exact active CLOB market. AMM markets do not have an orderbook.
- The endpoint does not provide a source timestamp or a historical orderbook. OWNEX records local response-received time, sets `source_timestamp=null`, and labels source freshness `UNKNOWN`.
- The raw provider response is stored append-only in `OWNEX_DATA_DIR/prediction_intelligence/market_snapshots.jsonl`, separate from scenarios and Financial Truth. Its SHA-256 is recorded for integrity checking; it is not a provider signature.
- The documentation says one share is 1,000,000 raw position-token units (six decimals). The adapter normalizes sizes to shares before presenting YES/NO books.
- Since there is no historical orderbook endpoint, a replay dataset must be collected over time. A one-off snapshot cannot establish fill probability, queue priority, realized market-making spread, or durable arbitrage.
- Limitless documentation states that the platform has no sandbox/testnet and integrations run against production with real USDC. OWNEX therefore does not implement any write, signing, wallet, or trading endpoint in this connector.

### Additional API routes

- `GET /api/prediction-intelligence/providers/limitless/markets?limit=10&page=1` — read-only active CLOB metadata.
- `POST /api/prediction-intelligence/providers/limitless/capture/{slug}` — capture one orderbook, store the raw response and return its normalized snapshot.
- `GET /api/prediction-intelligence/providers/limitless/snapshots?limit=25` — read local snapshot history only; no provider request is made. Raw provider payloads remain on disk and are excluded from the API response.

No automatic polling is active. The frontend shows the provider gate and exposes read-only actions only after both activation gates pass.
