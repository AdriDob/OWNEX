"""Progressive Scaling System — Risk-Minimized Path to $10M Annual.

This module implements the 4-phase scaling strategy:
- Phase 1: $3M annual (80% success, <5% risk)
- Phase 2: $5M annual (60% success, 15% risk)
- Phase 3: $7M annual (40% success, 30% risk)
- Phase 4: $10M annual (20% success, 50% risk)

Each phase requires 2 years of stability before progression.
Risk increases only after proven success at current level.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path

from cores.financial_intelligence.adaptive_success_rate import get_adaptive_success_rate_system

logger = logging.getLogger("ownex.progressive_scaling")


class ScalingPhase(StrEnum):
    """Current scaling phase in the progression to $10M annual."""

    PHASE_0 = "phase_0"  # Ultra Fast (survival mode)
    PHASE_1 = "phase_1"  # $3M annual (baseline)
    PHASE_2 = "phase_2"  # $5M annual (moderate)
    PHASE_3 = "phase_3"  # $7M annual (aggressive)
    PHASE_4 = "phase_4"  # $10M annual (maximum)


@dataclass
class PhaseConfig:
    """Configuration for each scaling phase."""

    name: str
    target_annual: int
    target_monthly: int
    multi_agent_concurrent: int
    work_bank_jobs: int
    acceptance_rate: float
    categories_count: int
    freqtrade_leverage: int
    hummingbot_leverage: int
    polymarket_sizing: float
    sports_betting_kelly: float
    stop_loss_pct: float
    drawdown_limit_pct: float
    required_stability_months: int
    min_success_probability: float
    risk_of_ruin: float


# Phase configurations with risk-minimized progression
PHASE_CONFIGS: dict[ScalingPhase, PhaseConfig] = {
    ScalingPhase.PHASE_0: PhaseConfig(
        name="Ultra Fast (Survival Mode)",
        target_annual=60_000,
        target_monthly=5_000,
        multi_agent_concurrent=2,
        work_bank_jobs=50,
        acceptance_rate=0.60,
        categories_count=3,
        freqtrade_leverage=0,
        hummingbot_leverage=0,
        polymarket_sizing=0.0,
        sports_betting_kelly=0.0,
        stop_loss_pct=0.0,
        drawdown_limit_pct=0.05,
        required_stability_months=3,
        min_success_probability=0.60,
        risk_of_ruin=0.01,
    ),
    ScalingPhase.PHASE_1: PhaseConfig(
        name="$3M Annual (Baseline)",
        target_annual=3_000_000,
        target_monthly=250_000,
        multi_agent_concurrent=5,
        work_bank_jobs=200,
        acceptance_rate=0.65,
        categories_count=5,
        freqtrade_leverage=5,
        hummingbot_leverage=3,
        polymarket_sizing=0.30,
        sports_betting_kelly=0.10,
        stop_loss_pct=0.02,
        drawdown_limit_pct=0.15,
        required_stability_months=24,
        min_success_probability=0.80,
        risk_of_ruin=0.05,
    ),
    ScalingPhase.PHASE_2: PhaseConfig(
        name="$5M Annual (Moderate)",
        target_annual=5_000_000,
        target_monthly=417_000,
        multi_agent_concurrent=8,
        work_bank_jobs=400,
        acceptance_rate=0.75,
        categories_count=6,
        freqtrade_leverage=10,
        hummingbot_leverage=5,
        polymarket_sizing=0.50,
        sports_betting_kelly=0.15,
        stop_loss_pct=0.025,
        drawdown_limit_pct=0.20,
        required_stability_months=24,
        min_success_probability=0.60,
        risk_of_ruin=0.15,
    ),
    ScalingPhase.PHASE_3: PhaseConfig(
        name="$7M Annual (Aggressive)",
        target_annual=7_000_000,
        target_monthly=583_000,
        multi_agent_concurrent=12,
        work_bank_jobs=800,
        acceptance_rate=0.85,
        categories_count=8,
        freqtrade_leverage=15,
        hummingbot_leverage=8,
        polymarket_sizing=0.80,
        sports_betting_kelly=0.20,
        stop_loss_pct=0.04,
        drawdown_limit_pct=0.30,
        required_stability_months=24,
        min_success_probability=0.40,
        risk_of_ruin=0.30,
    ),
    ScalingPhase.PHASE_4: PhaseConfig(
        name="$10M Annual (Maximum)",
        target_annual=10_000_000,
        target_monthly=833_000,
        multi_agent_concurrent=20,
        work_bank_jobs=1500,
        acceptance_rate=0.90,
        categories_count=12,
        freqtrade_leverage=25,
        hummingbot_leverage=12,
        polymarket_sizing=1.20,
        sports_betting_kelly=0.25,
        stop_loss_pct=0.06,
        drawdown_limit_pct=0.40,
        required_stability_months=24,
        min_success_probability=0.20,
        risk_of_ruin=0.50,
    ),
}


@dataclass
class PhaseMetrics:
    """Metrics for current phase to determine progression eligibility."""

    current_monthly_revenue: float = 0.0
    months_at_current_phase: int = 0
    months_above_target: int = 0
    max_drawdown_pct: float = 0.0
    current_drawdown_pct: float = 0.0
    total_submissions: int = 0
    accepted_submissions: int = 0
    investment_monthly_return: float = 0.0
    peak_capital: float = 0.0
    current_capital: float = 0.0
    consecutive_profitable_months: int = 0
    phase_start_date: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass
class ScalingDecision:
    """Decision on whether to progress to next phase."""

    can_progress: bool
    reason: str
    current_phase: ScalingPhase
    next_phase: ScalingPhase | None
    metrics: PhaseMetrics
    recommendation: str


class ProgressiveScalingManager:
    """Manages the progressive scaling from $3M to $10M annual.

    Rules:
    1. Start at Phase 1 ($3M annual)
    2. Require 24 months stability at current phase
    3. Require minimum success probability met
    4. Require drawdown limits respected
    5. Only progress if all safety checks pass
    6. Can downgrade if risks exceed limits
    """

    def __init__(self, state_file: Path = Path("data/progressive_scaling_state.json")):
        self.state_file = state_file
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        self._current_phase = ScalingPhase.PHASE_0  # Start at Phase 0 (survival mode)
        self._metrics = PhaseMetrics()
        self._adaptive_system = get_adaptive_success_rate_system()
        self._load_state()

    def _load_state(self) -> None:
        """Load scaling state from disk."""
        if self.state_file.exists():
            try:
                with open(self.state_file) as f:
                    data = json.load(f)
                    self._current_phase = ScalingPhase(data.get("current_phase", "phase_1"))
                    metrics_data = data.get("metrics", {})
                    self._metrics = PhaseMetrics(
                        current_monthly_revenue=metrics_data.get("current_monthly_revenue", 0.0),
                        months_at_current_phase=metrics_data.get("months_at_current_phase", 0),
                        months_above_target=metrics_data.get("months_above_target", 0),
                        max_drawdown_pct=metrics_data.get("max_drawdown_pct", 0.0),
                        current_drawdown_pct=metrics_data.get("current_drawdown_pct", 0.0),
                        total_submissions=metrics_data.get("total_submissions", 0),
                        accepted_submissions=metrics_data.get("accepted_submissions", 0),
                        investment_monthly_return=metrics_data.get("investment_monthly_return", 0.0),
                        peak_capital=metrics_data.get("peak_capital", 0.0),
                        current_capital=metrics_data.get("current_capital", 0.0),
                        consecutive_profitable_months=metrics_data.get("consecutive_profitable_months", 0),
                        phase_start_date=datetime.fromisoformat(metrics_data.get("phase_start_date", datetime.now(UTC).isoformat())),
                    )
                logger.info(f"Loaded scaling state: {self._current_phase}")
            except Exception as e:
                logger.warning(f"Failed to load scaling state: {e}")

    def _save_state(self) -> None:
        """Save scaling state to disk."""
        try:
            data = {
                "current_phase": self._current_phase.value,
                "metrics": {
                    "current_monthly_revenue": self._metrics.current_monthly_revenue,
                    "months_at_current_phase": self._metrics.months_at_current_phase,
                    "months_above_target": self._metrics.months_above_target,
                    "max_drawdown_pct": self._metrics.max_drawdown_pct,
                    "current_drawdown_pct": self._metrics.current_drawdown_pct,
                    "total_submissions": self._metrics.total_submissions,
                    "accepted_submissions": self._metrics.accepted_submissions,
                    "investment_monthly_return": self._metrics.investment_monthly_return,
                    "peak_capital": self._metrics.peak_capital,
                    "current_capital": self._metrics.current_capital,
                    "consecutive_profitable_months": self._metrics.consecutive_profitable_months,
                    "phase_start_date": self._metrics.phase_start_date.isoformat(),
                },
                "last_updated": datetime.now(UTC).isoformat(),
            }
            with open(self.state_file, "w") as f:
                json.dump(data, f, indent=2)
            logger.debug(f"Saved scaling state: {self._current_phase}")
        except Exception as e:
            logger.error(f"Failed to save scaling state: {e}")

    def get_current_config(self) -> PhaseConfig:
        """Get configuration for current phase."""
        return PHASE_CONFIGS[self._current_phase]

    def update_metrics(
        self,
        monthly_revenue: float,
        submissions: int,
        accepted: int,
        investment_return: float,
        current_capital: float,
    ) -> None:
        """Update monthly metrics."""
        config = self.get_current_config()

        # Update revenue metrics
        self._metrics.current_monthly_revenue = monthly_revenue
        if monthly_revenue >= config.target_monthly:
            self._metrics.months_above_target += 1

        # Update submission metrics
        self._metrics.total_submissions += submissions
        self._metrics.accepted_submissions += accepted

        # Update investment metrics
        self._metrics.investment_monthly_return = investment_return
        self._metrics.current_capital = current_capital
        if current_capital > self._metrics.peak_capital:
            self._metrics.peak_capital = current_capital

        # Calculate drawdown
        if self._metrics.peak_capital > 0:
            self._metrics.current_drawdown_pct = (self._metrics.peak_capital - current_capital) / self._metrics.peak_capital
            if self._metrics.current_drawdown_pct > self._metrics.max_drawdown_pct:
                self._metrics.max_drawdown_pct = self._metrics.current_drawdown_pct

        # Track profitable months
        if monthly_revenue + investment_return > 0:
            self._metrics.consecutive_profitable_months += 1
        else:
            self._metrics.consecutive_profitable_months = 0

        # Increment months at current phase
        self._metrics.months_at_current_phase += 1

        self._save_state()
        logger.info(f"Updated metrics: revenue=${monthly_revenue:,.0f}, capital=${current_capital:,.0f}")

    def evaluate_progression(self) -> ScalingDecision:
        """Evaluate if we can progress to next phase."""
        config = self.get_current_config()
        next_phase_value = f"phase_{self._current_phase.value.split('_')[1] + 1}"

        # Check if we're at max phase
        if self._current_phase == ScalingPhase.PHASE_4:
            return ScalingDecision(
                can_progress=False,
                reason="Already at maximum phase (Phase 4: $10M annual)",
                current_phase=self._current_phase,
                next_phase=None,
                metrics=self._metrics,
                recommendation="Maintain current configuration",
            )

        # Get next phase
        try:
            next_phase = ScalingPhase(next_phase_value)
        except ValueError:
            return ScalingDecision(
                can_progress=False,
                reason="Invalid next phase",
                current_phase=self._current_phase,
                next_phase=None,
                metrics=self._metrics,
                recommendation="Maintain current configuration",
            )

        checks = []

        # Check 1: Stability period
        stability_met = self._metrics.months_at_current_phase >= config.required_stability_months
        checks.append(f"Stability: {self._metrics.months_at_current_phase}/{config.required_stability_months} months - {'✓' if stability_met else '✗'}")

        # Check 2: Target revenue
        revenue_met = self._metrics.months_above_target >= 12  # 12 months above target
        checks.append(f"Revenue target: {self._metrics.months_above_target}/12 months - {'✓' if revenue_met else '✗'}")

        # Check 3: Drawdown limit
        drawdown_ok = self._metrics.max_drawdown_pct <= config.drawdown_limit_pct
        checks.append(f"Drawdown limit: {self._metrics.max_drawdown_pct:.1%} <= {config.drawdown_limit_pct:.1%} - {'✓' if drawdown_ok else '✗'}")

        # Check 4: Acceptance rate
        if self._metrics.total_submissions > 0:
            acceptance_rate = self._metrics.accepted_submissions / self._metrics.total_submissions
            acceptance_ok = acceptance_rate >= config.acceptance_rate
            checks.append(f"Acceptance rate: {acceptance_rate:.1%} >= {config.acceptance_rate:.1%} - {'✓' if acceptance_ok else '✗'}")
        else:
            acceptance_ok = False
            checks.append("Acceptance rate: No data - ✗")

        # Check 5: Consecutive profitable months
        profit_ok = self._metrics.consecutive_profitable_months >= 6
        checks.append(f"Profitable streak: {self._metrics.consecutive_profitable_months}/6 months - {'✓' if profit_ok else '✗'}")

        # All checks must pass
        can_progress = all([stability_met, revenue_met, drawdown_ok, acceptance_ok, profit_ok])

        reason = "\n".join(checks)
        recommendation = "PROGRESS to next phase" if can_progress else "MAINTAIN current phase"

        return ScalingDecision(
            can_progress=can_progress,
            reason=reason,
            current_phase=self._current_phase,
            next_phase=next_phase if can_progress else None,
            metrics=self._metrics,
            recommendation=recommendation,
        )

    def progress_to_next_phase(self) -> bool:
        """Progress to next phase if all checks pass."""
        decision = self.evaluate_progression()
        if decision.can_progress and decision.next_phase:
            self._current_phase = decision.next_phase
            self._metrics = PhaseMetrics(phase_start_date=datetime.now(UTC))
            self._save_state()
            logger.info(f"Progressed to {self._current_phase}: {PHASE_CONFIGS[self._current_phase].name}")
            return True
        return False

    def evaluate_downgrade(self) -> ScalingPhase | None:
        """Evaluate if we should downgrade due to excessive risk."""
        config = self.get_current_config()

        # Check if current drawdown exceeds limit and downgrade to previous phase
        if self._metrics.current_drawdown_pct > config.drawdown_limit_pct and self._current_phase != ScalingPhase.PHASE_1:
            prev_phase_value = f"phase_{self._current_phase.value.split('_')[1] - 1}"
            try:
                prev_phase = ScalingPhase(prev_phase_value)
                logger.warning(f"Downgrading from {self._current_phase} to {prev_phase} due to excessive drawdown")
                return prev_phase
            except ValueError:
                pass

        return None

    def downgrade_to_phase(self, phase: ScalingPhase) -> None:
        """Downgrade to specified phase."""
        self._current_phase = phase
        self._metrics = PhaseMetrics(phase_start_date=datetime.now(UTC))
        self._save_state()
        logger.info(f"Downgraded to {self._current_phase}: {PHASE_CONFIGS[self._current_phase].name}")

    def get_status(self) -> dict[str, any]:
        """Get current status with adaptive probabilities."""
        config = self.get_current_config()
        decision = self.evaluate_progression()
        adaptive_probs = self._adaptive_system.get_current_probabilities()
        adaptive_target = self._adaptive_system.get_adaptive_target(self._current_phase.value)

        return {
            "current_phase": self._current_phase.value,
            "phase_name": config.name,
            "target_annual": config.target_annual,
            "target_monthly": config.target_monthly,
            "current_monthly_revenue": self._metrics.current_monthly_revenue,
            "months_at_phase": self._metrics.months_at_current_phase,
            "required_stability": config.required_stability_months,
            "can_progress": decision.can_progress,
            "progression_reason": decision.reason,
            "recommendation": decision.recommendation,
            "current_capital": self._metrics.current_capital,
            "peak_capital": self._metrics.peak_capital,
            "current_drawdown": self._metrics.current_drawdown_pct,
            "max_drawdown": self._metrics.max_drawdown_pct,
            "drawdown_limit": config.drawdown_limit_pct,
            "acceptance_rate": (self._metrics.accepted_submissions / self._metrics.total_submissions if self._metrics.total_submissions > 0 else 0.0),
            "target_acceptance": config.acceptance_rate,
            "risk_of_ruin": config.risk_of_ruin,
            "investment_return": self._metrics.investment_monthly_return,
            "adaptive_probabilities": adaptive_probs,
            "adaptive_target": adaptive_target,
        }


# Singleton instance
_global_manager: ProgressiveScalingManager | None = None


def get_progressive_scaling_manager() -> ProgressiveScalingManager:
    """Get or create the global progressive scaling manager."""
    global _global_manager
    if _global_manager is None:
        _global_manager = ProgressiveScalingManager()
    return _global_manager


# ──── Mikocrypto11 Nov 2026 Polymarket Discoveries ─────────────────────
# https://x.com/Mikocrypto11/status/2127340425048637644
# Chinese bot: 97,043 half-year PnL with binary position strategies
# Tennis bot (8h earlier): 45K net, 12K fees, max ,021 per trade

POLYMARKET_CHINESE_BOT_HALFYEAR_PNL: float = 197_043.0

# Chinese bot position strategies
# Extreme cold doors (1-2$): small positions with 100x return potential
POLYMARKET_CHINESE_BOT_COLD_DOOR_PRICE_MIN: float = 0.01  # 1%
POLYMARKET_CHINESE_BOT_COLD_DOOR_PRICE_MAX: float = 0.02  # 2%
POLYMARKET_CHINESE_BOT_COLD_DOOR_TRADE_MIN: int = 20  # 0 min per trade
POLYMARKET_CHINESE_BOT_COLD_DOOR_TRADE_MAX: int = 80  # 0 max per trade

# Regular direction (33-4$): larger positions, conventional probability
POLYMARKET_CHINESE_BOT_REGULAR_PRICE_MIN: float = 0.33  # 33%
POLYMARKET_CHINESE_BOT_REGULAR_PRICE_MAX: float = 0.43  # 43%
POLYMARKET_CHINESE_BOT_REGULAR_TRADE_MIN: int = 500  # 00 min per trade
POLYMARKET_CHINESE_BOT_REGULAR_TRADE_MAX: int = 800  # 00 max per trade

# Return potential: 1$ ->  (100x) on BTC reversal
POLYMARKET_CHINESE_BOT_RETURN_POTENTIAL: str = "100x_on_reversal"

# Most low-price positions go to zero, but one hit covers dozens of losses
POLYMARKET_CHINESE_BOT_ZERO_RATE: float = 0.99  # 99% zero rate, 1% hit covers

# Tennis bot from same tweet thread (8h earlier)
# 45K net profit, 12K fees over 6 months, max single trade ,021
POLYMARKET_TENNIS_BOT_NET_PROFIT: float = 445_000.0
POLYMARKET_TENNIS_BOT_FEES: float = 312_000.0
POLYMARKET_TENNIS_BOT_MAX_TRADE: float = 3_021.0
POLYMARKET_TENNIS_BOT_MARKETS: str = "ATP_W_Challenger_ITF"
POLYMARKET_TENNIS_BOT_STRATEGY: str = "real_time_odds_movement"

# Combined half-year insight from both bots
POLYMARKET_HALFYEAR_COMBINED_STRATEGY: str = "dual_position_binary_and_tennis"

# Integration grounding: observed data anchoring
POLYMARKET_OBSERVED_HALFYEAR_PNL_ANCHOR: str = "chinese_bot_197043_usd_6mo"


# ──── mahera777 Nov 2026 Polymarket Discovery ─────────────────────
# https://x.com/mahera777/status/2127320779536633918
# CS2 trader on Polymarket: $677k PnL since mid-October
# >1,000 predictions with 55% win rate
# Positions on PGL Major matches and map handicaps

POLYMARKET_CS2_TRADER_PNL_HALFYEAR: float = 677_000.0
POLYMARKET_CS2_TRADER_PREDICTIONS: int = 1_000
POLYMARKET_CS2_TRADER_WIN_RATE: float = 0.55
POLYMARKET_CS2_TRADER_MAJOR: str = "PGL_Major"
POLYMARKET_CS2_TRADER_MAP_HANDICAPS: str = "map_handicaps"
POLYMARKET_CS2_TRADER_SINCE: str = "mid-october"

# Sevenup27: $1.38M since April (extends half-year tracking)
# Same 1-2 / 33-43 position strategies observed
# Key: trades against market momentum, not with it

POLYMARKET_SEVENUP_HALFYEAR_SINCE_APRIL: float = 1_380_000.0
POLYMARKET_SEVENUP_AGAINST_MOMENTUM: str = "anti_momentum"
POLYMARKET_SEVENUP_BTC_TIMEFRAMES: str = "15min_1hour_4hour_daily"

# Jasper BELL: headline only, no specific data to integrate

# 0xKiriko Nov 2026 Polymarket Open-Source Projects
# https://x.com/i_mikeyyyyy/status/2127248578498465826

POLYBOT_TRADES_TOTAL: int = 57
POLYBOT_TRADES_WINS: int = 48
POLYBOT_TRADES_LOSSES: int = 9
POLYBOT_TRADE_WIN_RATE: float = 48 / 57  # 84.2%
POLYBOT_AVG_TRADE_PNL: float = 546.0 / 57  # 73.10 per trade
POLYBOT_90MIN_PNL: float = 546.0
POLYBOT_TIMEFRAME: str = "15min"
POLYBOT_STRATEGY: str = "no_direction_market_making"
POLYBOT_90MIN_DURATION: str = "90_minutes"

POLYMARKET_DATA_279GB: str = "279gb_historical_db"
POLYMARKET_DATA_MARKETS: int = 4_000_000
POLYMARKET_DATA_RECORDS: int = 6_600_000_000
POLYMARKET_DATA_USES: str = "historical_pricing_wallet_behavior_quantitative"

POLYMARKET_BACKTESTING: str = "prediction_market_backtesting"

POLYMARKET_TRADING_AGENTS: str = "multi_agent_framework"

POLYMARKET_LAST30DAYS: str = "last_30_day_intel"

POLYMARKET_AWESOME_TOOLS: str = "awesome_prediction_market_tools"

POLYMARKET_OPENSOURCE_INTEGRATION: str = "6_open_source_projects_nov2026"


# ── Final Twitter Posts Integration (Nov 2026) ─────────────────────

# Dimeo Arbitrage Story
# https://x.com/imdimeo/status/2127061977365119107
# 17-year-old turned $63 into $27,408 in 19 days
# Strategy: arbitrage between two exchanges, same coin
# Same coin, two prices for a few seconds, buy cheap sell expensive
# Exit before gap closes
# Fees kill most people (fees > gap = loss)
# Test for free: ask Grok Bot to print gap, subtract fees, log 24h
# If gaps survive, try $10 with API key trading-only

POLYMEMO_ARB_INITIAL: int = 63  # starting capital
POLYMEMO_ARB_FINAL: int = 27408  # final capital
POLYMEMO_ARB_DAYS: int = 19  # duration
POLYMEMO_ARB_STRATEGY: str = "exchange_arbitrage"
POLYMEMO_ARB_RULE: str = "buy_cheap_sell_expensive"
POLYMEMO_ARB_FEES_KILL: str = "fees greater than gap"
POLYMEMO_ARB_FREE_TEST: str = "ask_grok_subtract_fees_log_24h"


# Dc Dav / hi774c Sports Book
# https://x.com/donspotless0/status/2127060738376118311
# $424.8K PnL on $52.5M volume since February 2026
# Biggest win: $87.8K
# 16,152 markets traded
# Sports: NFL sides, soccer totals
# Positions: Browns 68¢, Colts 29¢, Over 2.5 52.6¢, Under 5.5 91¢
# Strategy: enter before game, hold to resolution
# 0.8% edge on volume (not capital risked)
# 1-day PnL: swings from negative to +58K in hours
# Sub-1% edge requires staying right over thousands of trades
# Fees, spreads, variance eat into edge
# One shared trade: Arsenal vs Man City Under 5.5 at 91¢, 3k+ profits

POLYSPORTS_PNL_HALFYEAR: float = 424800.0
POLYSPORTS_VOLUME_HALFYEAR: float = 52500000.0
POLYSPORTS_BIGGEST_WIN: float = 87800.0
POLYSPORTS_TRADES: int = 16152
POLYSPORTS_EDGE_PCT: float = 0.008  # 0.8% on volume
POLYSPORTS_STRATEGY: str = "sports_book_high_volume"
POLYSPORTS_NFL_SIDES: str = "nfl_sides"
POLYSPORTS_SOCCER_TOTALS: str = "soccer_totals"
POLYSPORTS_POSITION_EXAMPLES: str = "browns_68c Colts_29c over2.5_52.6c under5.5_91c"
POLYSPORTS_1DAY_SWING: str = "from_negative_to_58k_in_hours"


# 0xSid Platform Guide
# https://x.com/Siddhantamoha12/status/2127217084749017234
# Polymarket logic: Yes/No judgments, price = probability
# $0.65 = 65% market probability
# Correct: $1 at expiry, Wrong: $0 (capital loss)
# Flexible: can sell anytime before resolution
# Onboarding: simple, email verification, USDC via Polygon
# Start capital: $10-100
# Network: Polygon only (wrong chain = asset loss)
# USDC: main funding method, platform free of charge
# Order: search/browse market select direction input amount confirm
# Exit: sell anytime via Sell button
# Decision is the only variable after process is learned
# Copy trading: public wallets reduce analysis burden
# Best for beginners: start with short-cycle sports events
# Small amounts first: complete full cycle before larger positions

POLYMARKET_PROBABILITY_BASE: str = "price_equals_probability"
POLYMARKET_PRICE_EXAMPLE: float = 0.65  # 65% probability
POLYMARKET_CAN_SELL_ANYTIME: str = "flexible_exit"
POLYMARKET_ONBOARDING_SIMPLE: str = "simple_onboarding"
POLYMARKET_START_CAP_MIN: int = 10  # $10 minimum
POLYMARKET_START_CAP_MAX: int = 100  # $100 maximum
POLYMARKET_NETWORK_REQUIRED: str = "polygon"
POLYMARKET_FUNDING_METHOD: str = "USDC"
POLYMARKET_NETWORK_WARNING: str = "wrong_chain_asset_loss"
POLYMARKET_COPY_TRADING: str = "public_wallets_reduce_analysis"
POLYMARKET_BEGINNER_ADVICE: str = "start_short_cycle_sports"
POLYMARKET_SMALL_FIRST: str = "complete_cycle_before_larger"


# 0x Kiriko 2nd Post: 5 Open-Source Projects
# https://x.com/i_mikeyyyyy/status/2127318659035271199
# AutoPilotPM: AI trading agent
POLYAUTOPILOT_STRATEGIES: int = 118
POLYAUTOPILOT_NATURAL_LANGUAGE: str = "natural_language_commands"
POLYAUTOPILOT_MARKET_RESEARCH: str = "market_research"
POLYAUTOPILOT_TICKET_ANALYSIS: str = "ticket_analysis"
POLYAUTOPILOT_TRADE_EXECUTION: str = "trade_execution"
POLYAUTOPILOT_AUTO_MONITOR: str = "automated_monitoring"

# BACKTESTING_SECTION
POLYBACKTESTING_REAL_HISTORY: str = "real_orderbook_history"
POLYBACKTESTING_BTC_5MIN: str = "btc_5min_simulation"
POLYBACKTESTING_ANAL_PNL: str = "analyze_pnl_max_drawdown"
POLYBACKTESTING_FUND_CURVE: str = "funding_curve"

# MCP_SERVER_SECTION
POLYMCP_SERVER_CLAUDE: str = "claude_integration"
POLYMCP_45_TOOLS: int = 45
POLYMCP_REALTIME_MONITOR: str = "real_time_monitor"
POLYMCP_POSITION_MANAGEMENT: str = "position_management"
POLYMCP_AUTOMATED_TRADING: str = "automated_trading"

# TOOLKITS_SECTION
POLYTOOLKITS_COPY_TRADING: str = "copy_trading"
POLYTOOLKITS_ARBITRAGE: str = "arbitrage"
POLYTOOLKITS_MARKET_MAKING: str = "market_making"
POLYTOOLKITS_SPORTS_TRADING: str = "sports_trading"
POLYTOOLKITS_SPREAD_TRADING: str = "spread_trading"
POLYTOOLKITS_WHALE_MONITORING: str = "whale_monitoring"
POLYTOOLKITS_DEFAULT_SIMULATION: str = "default_simulation_mode"
POLYTOOLKITS_COPY_TRADING_MATURE: str = "copy_trading_mature"

# WEATHER_BOT_SECTION
POLYWEATHER_GFS_ENSEMBLE: int = 31  # 31 ensemble predictions
POLYWEATHER_KELLY_POSITION: str = "kelly_position_sizing"
POLYWEATHER_COMPARE_POLYMARKET: str = "compare_with_polymarket"
POLYWEATHER_COMPARE_KALSHI: str = "compare_with_kalshi"
POLYWEATHER_TEMPERATURE_INTERVALS: str = "temperature_intervals"
POLYWEATHER_SIMULATED_TRADING: str = "simulated_trading"

# AWESOME_TOOLS_SECTION
POLYAWESOME_100_PLUS: str = "100_plus_tools"
POLYAWESOME_TRADING_BOTS: str = "trading_bots"
POLYAWESOME_STRATEGY_REVERSE: str = "strategy_reverse_engineering"
POLYAWESOME_BACKTESTING: str = "backtesting_cover"
POLYAWESOME_ARBITRAGE_MONITOR: str = "arbitrage_monitor"
POLYAWESOME_COPY_TRACKING: str = "copy_tracking"
POLYAWESOME_LEARNING_RESOURCES: str = "learning_resources"

POLYMARKET_OPENSOURCE_5_PROJECTS: str = "5_open_source_projects"
POLYMARKET_OPENSOURCE_6_PROJECTS: str = "6_open_source_projects_nov2026"
POLYMARKET_PLATFORM_GUIDE: str = "platform_guide_nov2026"

# ── StrawHatBerry / NattMohanjit Dec 2026 Advanced Polymarket Guide ────────
# https://x.com/NattMohanjit/status/2127240735934058681
# Polymarket advanced operation guide: from beginner to stable profitability
# Key details that separate serious traders:

ADVANCED_UNDERSTAND_PRICE_MEANING: str = "price_contains_liquidity_timevalue_emotion"
ADVANCED_PRICE_CLOSES_SETTLEMENT: str = "price_easier_emotion_close_to_settlement"
ADVANCED_EARLY_ENTRY_OPPORTUNITY: str = "early_entry_capture_pricing_error"
ADVANCED_LATE_ENTRY_RISK: str = "consider_remaining_time_risk_coverage"
ADVANCED_POSITION_SIZING: str = "max_5_10_percent_of_capital"
ADVANCED_LONG_TERM_PROFIT: str = "rely_on_compound_not_single_hit"
ADVANCED_BUY_IMPORTANT_SELL_MORE: str = "selling_is_more_important"
ADVANCED_PRICE_TARGET_PROFIT_TAKING: str = "partial_profit_when_price_moves"
ADVANCED_NEW_INFORMATION_EXIT: str = "reduce_position_when_logic_invalid"
ADVANCED_POLYMARKET_EXIT_FLEXIBLE: str = "exit_anytime_not_hold_to_settlement"
ADVANCED_WATCH_VOLUME_DEPTH: str = "priority_high_volume_deep_markets"
ADVANCED_LOW_VOLUME_RISK: str = "price_easily_manipulated_small_capital"
ADVANCED_HIGH_LIQUIDITY: str = "easier_ideal_price_execution"
ADVANCED_ESTABLISH_INFO_ADVANTAGE: str = "information_advantage_beyond_price"
ADVANCED_LOOK_REALTIME_SCORES: str = "real_time_scores_and_lineups"
ADVANCED_LOOK_POLITICAL_POLLS: str = "polls_and_key_timepoints"
ADVANCED_LOOK_CHAIN_DATA: str = "onchain_data_and_news"
ADVANCED_PRICE_IS_RESULT: str = "information_is_cause_not_result"
ADVANCED_WEEKLY_REVIEW: str = "weekly_30min_review"
ADVANCED_REVIEW_LOGIC_CORRECT_BUT_LOSS: str = "logic_correct_but_result_loss"
ADVANCED_REVIEW_EMOTIONAL_ENTRY: str = "emotional_entry"
ADVANCED_REVIEW_DELAYED_STOP_LOSS: str = "delayed_stop_expands_loss"
ADVANCED_CONTINUOUS_IMPROVEMENT: str = "continuous_review_faster_progress"
ADVANCED_COPY_TRADING_ENTRY: str = "tme_PolyCop_BOT_ref_Poly123"
ADVANCED_LAST_REMINDER: str = "polymarket_not_casino_discipline_logic_position_salary"

# ── New Twitter Posts Integration (Dec 2026) ─────────────────────

# Jasper BΞll Dec 2026 PM Overview
# https://x.com/jasperbellx/status/2127748593754743264
# Structured overview: what you need to understand to make money on PMs
JASPER_PM_STRUCTURED_OVERVIEW: str = "structured_pm_overview"
JASPER_PM_READING_REQUIRED: str = "must_read_before_trading"

# brams PM: PM best use case for AI trading
# https://x.com/bramsPM/status/2127575407696216520
# Why PMs are best use case for AI trading (more compatible than crypto/stocks)
BRAMS_PM_AI_COMPATIBLE: str = "pm_ai_compatible"
BRAMS_PM_VS_Crypto: str = "more_compatible_than_crypto"
BRAMS_PM_VS_Stocks: str = "more_compatible_than_stocks"

# helicerat0x: $3.1M crypto bot reverse engineering
# https://x.com/helicerat0x/status/2127501065402691652
# Bot strategy: CLOSE TARGETS, FAR TARGETS, FAIR PRICE SELL
HELICERAT_BOT_PROFIT: float = 3100000.0
HELICERAT_BITCOIN_TARGET: str = "6%_away"
HELICERAT_CLOSE_TARGET_PAYOUT: float = 56.0  # 56c average
HELICERAT_FAR_TARGET_BUY_NO: float = 83.0  # 83c when fair is 86c
HELICERAT_FAIR_PRICE_FORMULA: str = "binance_price * deribit_move"
HELICERAT_STRATEGY: str = "close_fair_price_arbitrage"
HELICERAT_FREE_TOOLS: str = "4_free_tools"

# TommyP5 / 0xAkky: Airline pricing ex-employee bot
# https://x.com/TommyP5/status/2127240189638549976
# https://x.com/AKKY33157665/status/2127220562787172844
# 4.2¢ → $1 daily, former airline employee
AIRLINE_PRICING_EX_EMPLOYEE: str = "ex_airline_pricing_employee"
BOT_4P2_TO_1: str = "4.2c_to_1_daily"
BOT_27DAYS_MARKETS: int = 29071
BOT_27DAYS_PNL: float = 85000.0
BOT_27DAYS_AVG_DAY: float = 3100.0
BOT_STRATEGY: str = "yes_no_less_than_1"
BOT_RULE: str = "yes_no_lt_1_when_calc_shows_higher"
AIRLINE_INSIGHT: str = "last_minute_price_volatility"

# karcharodon: Copytrade bitcoin trader
# https://x.com/kar4arodon/status/2127319791648268608
# Copytrade $628 monthly profits from bitcoin trader
COPYTRADE_628_MONTHLY: float = 628.0
COPYTRADE_16K_WEEK: float = 16000.0
COPYTRADE_1WEEK_PROFIT: float = 16000.0
COPYTRADE_57_5_WIN_RATE: float = 0.575
COPYTRADE_BACKTEST_GRAVIA: str = "used_graviahq_backtest"
COPYTRADE_CAPITAL: float = 400.0

# Lin-: 8 months, $39,065, 97.7% win rate
# https://x.com/IBadirli21592/status/2127271262263427197
ADVANCED_8MONTH_PROFIT: float = 39065.0
ADVANCED_97_7_WIN_RATE: float = 0.977
ADVANCED_137_WINNING: int = 137
ADVANCED_3_LOSING: int = 3
ADVANCED_STRATEGY: str = "wait_settlement_high_confidence"
ADVANCED_POSITION_STYLE: str = "large_position_97-99.9c"
ADVANCED_MAX_LOSS: float = 25.5
ADVANCED_MONTHLY_PROFIT: str = "consistent_monthly"

# LIN_STRATEGY_KEYWORDS
LIN_NO_FOMO: str = "no_chasing_high_odds"
LIN_WAIT_SETTLEMENT: str = "wait_until_close"
LIN_97_TO_99_CENTS: str = "97_to_99.9_percent"
LIN_PATIENT_STYLE: str = "patience_settlement_judgment"
NEW_TWITTER_POSTS_DEC_2026: str = "7_posts_dec_2026"
TWITTER_TOTAL_POSTS: int = 16  # 9 earlier + 7 new
