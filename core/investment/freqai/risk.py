"""Conservative position sizing and prediction gates for OWNEX FreqAI."""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass

DEFAULT_DAILY_LOSS_LIMIT_PCT = 0.015
DEFAULT_WEEKLY_LOSS_LIMIT_PCT = 0.03
DEFAULT_MAX_DRAWDOWN_30D_PCT = 0.08


@dataclass(frozen=True)
class StakeBudgetDecision:
    approved: bool
    stake_amount: float
    risk_budget_usdt: float
    estimated_loss_usdt: float
    effective_loss_fraction: float
    reason: str

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def calculate_stake_amount(
    equity_usdt: float,
    proposed_stake_usdt: float,
    *,
    min_stake_usdt: float | None = None,
    max_stake_usdt: float | None = None,
    risk_per_trade_pct: float = 0.005,
    stop_loss_pct: float = 0.02,
    fee_rate: float = 0.001,
    slippage_rate: float = 0.001,
    max_position_pct: float = 0.40,
) -> StakeBudgetDecision:
    """Size a position so estimated stop + round-trip costs fit the risk budget.

    Rates are fractions (0.001 = 0.1%). Slippage and fees are charged on both
    entry and exit. The result is capped by both proposed stake and portfolio
    concentration. If exchange minimums cannot be met safely, reject the trade.
    """
    values = (
        equity_usdt,
        proposed_stake_usdt,
        risk_per_trade_pct,
        stop_loss_pct,
        fee_rate,
        slippage_rate,
        max_position_pct,
    )
    if any(not math.isfinite(float(value)) for value in values):
        return StakeBudgetDecision(False, 0.0, 0.0, 0.0, 0.0, "non_finite_input")
    if equity_usdt <= 0 or proposed_stake_usdt <= 0:
        return StakeBudgetDecision(False, 0.0, 0.0, 0.0, 0.0, "no_available_equity")
    if not 0 < risk_per_trade_pct <= 0.01 or not 0 < max_position_pct <= 1:
        return StakeBudgetDecision(False, 0.0, 0.0, 0.0, 0.0, "invalid_risk_policy")
    if stop_loss_pct <= 0 or fee_rate < 0 or slippage_rate < 0:
        return StakeBudgetDecision(False, 0.0, 0.0, 0.0, 0.0, "invalid_cost_assumptions")

    effective_loss_fraction = stop_loss_pct + 2 * fee_rate + 2 * slippage_rate
    risk_budget = equity_usdt * risk_per_trade_pct
    stake_from_risk = risk_budget / effective_loss_fraction
    stake_cap = min(proposed_stake_usdt, equity_usdt * max_position_pct)
    if max_stake_usdt is not None:
        if not math.isfinite(float(max_stake_usdt)) or max_stake_usdt <= 0:
            return StakeBudgetDecision(False, 0.0, risk_budget, 0.0, effective_loss_fraction, "invalid_max_stake")
        stake_cap = min(stake_cap, max_stake_usdt)

    stake = min(stake_from_risk, stake_cap)
    if min_stake_usdt is not None:
        if not math.isfinite(float(min_stake_usdt)) or min_stake_usdt < 0:
            return StakeBudgetDecision(False, 0.0, risk_budget, 0.0, effective_loss_fraction, "invalid_min_stake")
        if stake + 1e-12 < min_stake_usdt:
            return StakeBudgetDecision(
                False, 0.0, risk_budget, 0.0, effective_loss_fraction, "exchange_minimum_exceeds_risk_budget"
            )
    if stake <= 0:
        return StakeBudgetDecision(False, 0.0, risk_budget, 0.0, effective_loss_fraction, "zero_stake")

    estimated_loss = stake * effective_loss_fraction
    if estimated_loss > risk_budget + 1e-9:
        return StakeBudgetDecision(False, 0.0, risk_budget, estimated_loss, effective_loss_fraction, "risk_budget_exceeded")

    return StakeBudgetDecision(True, round(stake, 8), round(risk_budget, 8), round(estimated_loss, 8),
                               effective_loss_fraction, "within_risk_budget")


def prediction_has_edge(predicted_return: float, do_predict: int | float, *, minimum_edge: float = 0.005) -> bool:
    """Only accept an in-distribution prediction with a positive net-edge buffer."""
    try:
        prediction = float(predicted_return)
        gate = int(do_predict)
    except (TypeError, ValueError, OverflowError):
        return False
    return gate == 1 and math.isfinite(prediction) and prediction >= minimum_edge


@dataclass(frozen=True)
class PeriodLossDecision:
    """Result of the paper bot's daily/weekly mark-to-market loss circuit breaker."""

    approved: bool
    triggered: bool
    reason: str
    daily_relative_profit: float
    weekly_relative_profit: float


def evaluate_period_loss_limits(
    daily_relative_profit: float,
    weekly_relative_profit: float,
    *,
    daily_loss_limit_pct: float = DEFAULT_DAILY_LOSS_LIMIT_PCT,
    weekly_loss_limit_pct: float = DEFAULT_WEEKLY_LOSS_LIMIT_PCT,
) -> PeriodLossDecision:
    """Trigger a stop-entry lock when daily/weekly mark-to-market PnL breaches a cap.

    PnL inputs are relative returns in decimal form (e.g. -0.015 = -1.5%).
    The caller combines Freqtrade /daily and /weekly realized PnL with open
    trade PnL from /status. Non-finite or invalid policy data fails closed.
    """
    values = (
        daily_relative_profit,
        weekly_relative_profit,
        daily_loss_limit_pct,
        weekly_loss_limit_pct,
    )
    try:
        numeric = tuple(float(value) for value in values)
    except (TypeError, ValueError, OverflowError):
        return PeriodLossDecision(False, True, "invalid_risk_data", 0.0, 0.0)
    daily, weekly, daily_limit, weekly_limit = numeric
    if not all(math.isfinite(value) for value in numeric):
        return PeriodLossDecision(False, True, "non_finite_risk_data", daily, weekly)
    if not 0 < daily_limit <= 0.05 or not 0 < weekly_limit <= 0.10:
        return PeriodLossDecision(False, True, "invalid_loss_policy", daily, weekly)
    if daily <= -daily_limit:
        return PeriodLossDecision(False, True, "daily_loss_limit", daily, weekly)
    if weekly <= -weekly_limit:
        return PeriodLossDecision(False, True, "weekly_loss_limit", daily, weekly)
    return PeriodLossDecision(True, False, "within_period_loss_limits", daily, weekly)
