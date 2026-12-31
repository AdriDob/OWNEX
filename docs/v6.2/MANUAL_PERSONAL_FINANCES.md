# User-declared personal finances

Status: **active product contract — V6.2**

## Decision

OWNEX does not determine whether money entered a personal bank account, wallet or exchange. It does not reconcile receipts, poll account balances, or wait for a bounty payout before enabling financial planning.

The user manages their own money and enters the figures that OWNEX should use. These figures are declarations for planning, not balances independently verified by OWNEX.

## Inputs

The local financial profile has two independent inputs:

- `budget`: amounts by currency or asset code, with a period of `weekly`, `monthly` or `yearly`.
- `available_to_invest`: the amount the user explicitly says is currently available for investment, by currency or asset code.

A budget does not automatically become investable capital. The user must declare an amount in `available_to_invest` before allocation analysis uses it.

Example:

```json
{
  "budget": {"ARS": 650000},
  "budget_period": "monthly",
  "available_to_invest": {"USD": 250, "USDC": 75}
}
```

## API

- `GET /api/economic/manual-finances` — read the current declaration.
- `PUT /api/economic/manual-finances` — replace the declaration.

The data is stored locally in `$OWNEX_DATA_DIR/manual_finances.json` (or `~/.ownex/manual_finances.json` when no data directory is configured).

## Orchestration contract

- `capital_available()` reads only `available_to_invest` from the manual profile.
- `propose_allocation()` uses that declared investment amount and remains proposal-only. It never moves money or submits an order.
- `economic_snapshot()` exposes the manual profile and labels capital as `user_declared`.
- The budget can support budgeting and planning, but is not silently treated as investment capital.
- Reward listings, WorkBank awards, payout claims, PaymentTrail and RevenueLedger data do not add to personal capital.
- The legacy `publish_capital_event()` compatibility function is disabled and cannot emit capital events from payout data.

## Boundary

Earning-opportunity progress remains separate from personal financial management. The user can track technical work and platform payout conditions without connecting those records to their personal cash position. OWNEX does not need proof of receipt to analyze a user-entered budget or investment amount.
