"""OWNEX conservative long-only Spot strategy powered by FreqAI.

This is a research/paper-trading baseline, not a profitable strategy guarantee.
The bot must be launched with --freqaimodel LightGBMRegressor.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

import talib.abstract as ta
from pandas import DataFrame

from freqtrade.strategy import IStrategy

from core.investment.freqai.risk import calculate_stake_amount, prediction_has_edge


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
        edge = dataframe["&-future_return"].apply(
            lambda value: prediction_has_edge(value, 1, minimum_edge=self.minimum_expected_edge)
        )
        valid_prediction = dataframe["do_predict"].fillna(0).astype(int) == 1
        enter = edge & valid_prediction & (dataframe["volume"] > 0)
        dataframe.loc[enter, ["enter_long", "enter_tag"]] = (1, "freqai_positive_net_edge")
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict[str, Any]) -> DataFrame:
        valid_prediction = dataframe["do_predict"].fillna(0).astype(int) == 1
        exit_long = valid_prediction & (dataframe["&-future_return"] <= 0.001)
        dataframe.loc[exit_long, ["exit_long", "exit_tag"]] = (1, "freqai_edge_lost")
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
        # Fail closed if wallet equity cannot be read.
        try:
            equity = float(self.wallets.get_total_stake_amount())
        except Exception:
            return 0.0

        decision = calculate_stake_amount(
            equity,
            proposed_stake,
            min_stake_usdt=min_stake,
            max_stake_usdt=max_stake,
            risk_per_trade_pct=self.risk_per_trade_pct,
            stop_loss_pct=abs(self.stoploss),
            fee_rate=self.assumed_fee_rate,
            slippage_rate=self.assumed_slippage_rate,
            max_position_pct=self.maximum_position_pct,
        )
        return decision.stake_amount if decision.approved else 0.0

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
