"""OWNEX conservative long-only Spot strategy powered by FreqAI.

This is a research/paper-trading baseline, not a profitable strategy guarantee.
The bot must be launched with --freqaimodel LightGBMRegressor.
"""
from __future__ import annotations

import math
from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd
import talib.abstract as ta
from pandas import DataFrame

from freqtrade.strategy import IStrategy


class OwnexFreqAIStrategy(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = "5m"
    can_short = False
    process_only_new_candles = True
    startup_candle_count = 300
    use_exit_signal = True
    position_adjustment_enable = False
    stoploss = -0.02
    minimal_roi = {"0": 0.010, "60": 0.006, "180": 0.003, "360": 0.0}

    # Minimum expected net return after conservative round-trip fee/slippage estimates.
    minimum_expected_edge = 0.005
    risk_per_trade_pct = 0.005
    maximum_position_pct = 0.40
    assumed_fee_rate = 0.001
    assumed_slippage_rate = 0.001

    plot_config = {
        "main_plot": {},
        "subplots": {
            "FreqAI": {"do_predict": {"color": "blue"}},
            "Predicted return": {"&-future_return": {"color": "green"}},
        },
    }

    def feature_engineering_expand_all(
        self, dataframe: DataFrame, period: int, metadata: dict[str, Any], **kwargs: Any
    ) -> DataFrame:
        dataframe[f"%-rsi-{period}"] = ta.RSI(dataframe, timeperiod=period)
        dataframe[f"%-ema-{period}"] = ta.EMA(dataframe, timeperiod=period)
        dataframe[f"%-roc-{period}"] = ta.ROC(dataframe, timeperiod=period)
        return dataframe

    def feature_engineering_expand_basic(
        self, dataframe: DataFrame, metadata: dict[str, Any], **kwargs: Any
    ) -> DataFrame:
        dataframe["%-pct-change"] = dataframe["close"].pct_change()
        dataframe["%-volume-change"] = dataframe["volume"].pct_change()
        candle_range = (dataframe["high"] - dataframe["low"]) / dataframe["close"].replace(0, float("nan"))
        dataframe["%-candle-range"] = candle_range
        return dataframe

    def feature_engineering_standard(
        self, dataframe: DataFrame, metadata: dict[str, Any], **kwargs: Any
    ) -> DataFrame:
        dataframe["%-day-of-week"] = dataframe["date"].dt.day_of_week
        dataframe["%-hour-of-day"] = dataframe["date"].dt.hour
        return dataframe

    def set_freqai_targets(
        self, dataframe: DataFrame, metadata: dict[str, Any], **kwargs: Any
    ) -> DataFrame:
        horizon = int(self.freqai_info["feature_parameters"]["label_period_candles"])
        dataframe["&-future_return"] = dataframe["close"].shift(-horizon) / dataframe["close"] - 1.0
        return dataframe

    def populate_indicators(self, dataframe: DataFrame, metadata: dict[str, Any]) -> DataFrame:
        return self.freqai.start(dataframe, metadata, self)

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict[str, Any]) -> DataFrame:
        predicted_return = pd.to_numeric(dataframe["&-future_return"], errors="coerce")
        do_predict = pd.to_numeric(dataframe["do_predict"], errors="coerce")
        valid_prediction = np.isfinite(do_predict) & (do_predict == 1)
        finite_prediction = np.isfinite(predicted_return)
        round_trip_cost = 2 * (self.assumed_fee_rate + self.assumed_slippage_rate)
        minimum_gross_edge = self.minimum_expected_edge + round_trip_cost
        edge = finite_prediction & (predicted_return >= minimum_gross_edge)
        enter = edge & valid_prediction & (dataframe["volume"] > 0)
        dataframe.loc[enter, ["enter_long", "enter_tag"]] = (1, "freqai_positive_net_edge")
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict[str, Any]) -> DataFrame:
        predicted_return = pd.to_numeric(dataframe["&-future_return"], errors="coerce")
        do_predict = pd.to_numeric(dataframe["do_predict"], errors="coerce")
        valid_prediction = np.isfinite(do_predict) & (do_predict == 1)
        finite_prediction = np.isfinite(predicted_return)
        round_trip_cost = 2 * (self.assumed_fee_rate + self.assumed_slippage_rate)
        minimum_gross_edge = self.minimum_expected_edge + round_trip_cost
        # Exit on an invalid/outlier prediction rather than keeping exposure on unknown data.
        exit_long = ~(finite_prediction & valid_prediction) | (predicted_return <= minimum_gross_edge)
        dataframe.loc[exit_long, ["exit_long", "exit_tag"]] = (1, "freqai_edge_lost_or_invalid")
        return dataframe

    def custom_stake_amount(
        self,
        pair: str,
        current_time: datetime,
        current_rate: float,
        proposed_stake: float,
        min_stake: float | None,
        max_stake: float,
        leverage: float,
        entry_tag: str | None,
        side: str,
        **kwargs: Any,
    ) -> float:
        # Keep this strategy self-contained: Freqtrade runs in an isolated env.
        try:
            equity = float(self.wallets.get_total_stake_amount())
            proposed = float(proposed_stake)
            maximum = float(max_stake)
        except (AttributeError, TypeError, ValueError):
            return 0.0
        if not all(math.isfinite(value) for value in (equity, proposed, maximum)):
            return 0.0
        if equity <= 0 or proposed <= 0 or maximum <= 0:
            return 0.0

        risk_budget = equity * self.risk_per_trade_pct
        modeled_loss_fraction = (
            abs(self.stoploss) + 2 * self.assumed_fee_rate + 2 * self.assumed_slippage_rate
        )
        if modeled_loss_fraction <= 0:
            return 0.0
        stake = min(
            risk_budget / modeled_loss_fraction,
            equity * self.maximum_position_pct,
            proposed,
            maximum,
        )
        if min_stake is not None and stake + 1e-12 < float(min_stake):
            return 0.0
        if stake <= 0 or stake * modeled_loss_fraction > risk_budget + 1e-9:
            return 0.0
        return round(stake, 8)

    def confirm_trade_entry(
        self,
        pair: str,
        order_type: str,
        amount: float,
        rate: float,
        time_in_force: str,
        current_time: datetime,
        entry_tag: str | None,
        side: str,
        **kwargs: Any,
    ) -> bool:
        # Spot pilot only: reject short-side entries and stale/extended prices.
        if side != "long":
            return False
        dataframe, _ = self.dp.get_analyzed_dataframe(pair, self.timeframe)
        if dataframe.empty:
            return False
        last_close = float(dataframe.iloc[-1]["close"])
        return last_close > 0 and rate <= last_close * 1.0025
