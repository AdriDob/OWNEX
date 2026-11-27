# OWNEX V5 — INTEGRATION CONTRACTS (canonical, as-built)

Contracts that already exist in code and MUST be respected by all fronts. Status column = verified state.

## Economic events (`cores/economy/events.py`)

```python
EconomicEvent: id, ts, type, source, entity, payload(dict, versioned), correlation_id, idempotency_key, evidence, status
record_event(...) -> deduped by idempotency_key; unregistered types flagged
emit_payment_confirmed(...)  # requires payment evidence — NEVER for advertised/simulated
emit_capital_available(...)  # requires reconciliation first
```
Rules: no event triggers transfers; PAYMENT_CONFIRMED needs real evidence; CAPITAL_AVAILABLE needs reconciliation.

## Opportunity pipeline (`cores/opportunity/live_pipeline.py`)

```python
LiveOpportunity{platform,url,title,description,reward,currency,status,raw}
autonomous_task_queue() -> entries{kind, reward_class, reward_basis, autonomy_score, queue_category,
    eligibility, eligibility_reasons, competition, rank_score, economics?}
   - eligibility ∈ FULLY_ELIGIBLE|CONDITIONAL|UNKNOWN|INELIGIBLE|HUMAN_ONBOARDING_REQUIRED
   - INELIGIBLE/HUMAN_ONBOARDING_REQUIRED hard-excluded from ranked queue
   - rank_score = autonomy_score × reward × eligibility_factor × competition_multiplier
   - audit_contest: economics{total_prize_pool_usd, individual_reward_range_usd=None,
     entry_fee_usd, ev_status="EV_UNKNOWN"} — pool ≠ individual reward
prepare_execution(opp, clone=True) -> workspace dir + PLAN.md + opportunity.json + raw["execution"]
```

## Permissions / execution gate (`cores/connections/permissions.py`) — SSOT for ALL real-order paths

```python
permissions.require(provider, Capability.LIVE_ORDER)  # deny-by-default
providers: alpaca, ibkr, ccxt, binance, iol, ppi, revenue_crypto, forex, polymarket
LIVE_ORDER only via PermissionMode.LIVE_TRADING_AUTHORIZED (human acknowledge_risk, contiguous ladder, audited jsonl)
```
Enforced at: investment.py `_order_gate` (alpaca/ibkr), revenue_multiplier `_live_mode_gate` + crypto_trader `_live_execute`, ccxt_adapter `_order_blocked` (testnet exempt), futures_adapter `_order_permission`, global_arbitrage `execute_trade` (both venues), forex_adapter `place_order` (practice exempt), polymarket_clob `place_order`.

## Trading modes (`cores/trading/config.py`)

`TradingConfig.from_env()` — TRADING_MODE=dry_run|paper_trading|real; default DRY_RUN. API router now honors env. Paper wallet path under OWNEX_DATA_DIR (fix in progress by infra agent).

## Persistence convention

`OWNEX_DATA_DIR` canonical → `core/investment/_paths.py` pattern: env → legacy ~/.orion with one-shot migration. Stores: investment/, trading/, connections/permissions*.jsonl.

## Task classification vocabulary (`cores/opportunity/task_classifier.py`)

kind: oss_issue_bounty|audit_contest|security_program|out_of_scope
reward_class: SPECIFIC_REWARD_TASK|CONTEST|PROGRAM_LISTING|NOT_A_REWARD
queue_category: AUTONOMOUS_READY|READY_FOR_AGENT|LOW_HUMAN_INTERVENTION|NEEDS_EXTERNAL_ACCESS|HUMAN_ONBOARDING_REQUIRED|INELIGIBLE|UNKNOWN|BLOCKED
_ONBOARDING_GATED = {taskmarket, agent_hansa, agentics, synack}
