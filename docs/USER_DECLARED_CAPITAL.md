# User-declared capital and budgeting

## Product rule

OWNEX does not need to know whether a payout landed in a bank account or wallet in
order to help with budgeting, capital allocation, risk analysis, runway or investment
planning. The user controls their money and declares the amounts to use in those
calculations.

## Inputs

The Capital page stores three user-declared values locally under
`~/.ownex/capital/user_budget.json` (or the path set by
`OWNEX_CAPITAL_BUDGET_PATH`):

- `available_capital_usd`: total money the user says is currently available.
- `investable_capital_usd`: the portion the user explicitly earmarks for investment.
- `monthly_budget_usd`: the monthly spending/budget figure used for runway analysis.

The investable amount cannot exceed the declared available amount. Values must be
finite and non-negative. The store is local and does not query a bank, exchange,
wallet, payout provider or income ledger.

## API

- `GET /api/capital/budget`: read the last declared amounts.
- `PUT /api/capital/budget`: save amounts supplied by the user.
- `GET /api/capital/runway`: calculate using declared available capital and monthly budget.
- `GET /api/capital/risk`: assess the declared investable amount.
- `GET /api/capital/allocation`: allocate only the declared investable amount; runway context
  uses available capital divided by monthly budget.
- `GET /api/capital/forecasting`: project only the declared investable amount.
- `GET /api/financial/dashboard` and `GET /api/financial/capital/snapshot`: expose the
  user-declared budget, not synced balances, expected payouts or inferred wealth.

## Separation of concerns

Opportunity discovery and bounty lifecycle data may continue to describe advertised,
pending or accepted rewards as work-pipeline information. Those values do not populate
the user's available capital, change the manually declared budget, or gate financial
planning. OWNEX does not automatically transfer, withdraw or invest funds. The user
remains responsible for account balances and investment decisions.
