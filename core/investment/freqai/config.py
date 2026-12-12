"""Safe, reproducible Freqtrade/FreqAI configuration for the OWNEX pilot.

The pilot is Spot-only and paper-only. Live execution is deliberately not
configurable through this module.
"""
from __future__ import annotations

import math
from copy import deepcopy
from secrets import token_urlsafe
from typing import Any

from core.investment.freqai.risk import (
    DEFAULT_DAILY_LOSS_LIMIT_PCT,
    DEFAULT_MAX_DRAWDOWN_30D_PCT,
    DEFAULT_WEEKLY_LOSS_LIMIT_PCT,
)


DEFAULT_PAPER_CAPITAL_USDT = 25.0
DEFAULT_MAX_STAKE_USDT = 10.0

# 5-minute candles: 288/day, 2,016/week, 8,640/30 days.
# MaxDrawdown evaluates closed trades; these protections lock new entries.
DEFAULT_PAPER_PROTECTIONS: list[dict[str, Any]] = [
    {
        "method": "StoplossGuard",
        "lookback_period_candles": 48,
        "trade_limit": 2,
        "stop_duration_candles": 48,
        "required_profit": 0.0,
        "only_per_pair": False,
    },
    {
        "method": "MaxDrawdown",
        "calculation_mode": "equity",
        "lookback_period_candles": 288,
        "trade_limit": 1,
        "stop_duration_candles": 288,
        "max_allowed_drawdown": DEFAULT_DAILY_LOSS_LIMIT_PCT,
    },
    {
        "method": "MaxDrawdown",
        "calculation_mode": "equity",
        "lookback_period_candles": 2016,
        "trade_limit": 1,
        "stop_duration_candles": 2016,
        "max_allowed_drawdown": DEFAULT_WEEKLY_LOSS_LIMIT_PCT,
    },
    {
        "method": "MaxDrawdown",
        "calculation_mode": "equity",
        "lookback_period_candles": 8640,
        "trade_limit": 1,
        "stop_duration_candles": 8640,
        "max_allowed_drawdown": DEFAULT_MAX_DRAWDOWN_30D_PCT,
    },
]


def _deep_merge(target: dict[str, Any], source: dict[str, Any]) -> dict[str, Any]:
    for key, value in source.items():
        if isinstance(target.get(key), dict) and isinstance(value, dict):
            _deep_merge(target[key], value)
        else:
            target[key] = deepcopy(value)
    return target


def _positive_float(value: Any, default: float) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) and parsed > 0 else default


def build_freqtrade_config(
    existing: dict[str, Any] | None = None,
    *,
    overrides: dict[str, Any] | None = None,
    paper_capital_usdt: float = DEFAULT_PAPER_CAPITAL_USDT,
    max_stake_usdt: float = DEFAULT_MAX_STAKE_USDT,
) -> dict[str, Any]:
    """Build a config while re-applying hard safety invariants.

    Existing non-sensitive settings can be retained, but the caller cannot
    turn off dry-run, switch to futures, increase concurrency, add markets, or
    raise the pilot stake ceiling via an override.
    """
    config: dict[str, Any] = {
        "$schema": "https://schema.freqtrade.io/schema.json",
        "trading_mode": "spot",
        "max_open_trades": 1,
        "stake_currency": "USDT",
        "stake_amount": DEFAULT_MAX_STAKE_USDT,
        "tradable_balance_ratio": 0.80,
        "fiat_display_currency": "USD",
        "dry_run": True,
        "dry_run_wallet": DEFAULT_PAPER_CAPITAL_USDT,
        "fee": 0.001,
        "timeframe": "5m",
        "cancel_open_orders_on_exit": True,
        "unfilledtimeout": {"entry": 10, "exit": 30, "unit": "minutes"},
        "exchange": {
            "name": "binance",
            "key": "",
            "secret": "",
            "ccxt_config": {"enableRateLimit": True},
            "ccxt_async_config": {"enableRateLimit": True},
            "pair_whitelist": ["BTC/USDT"],
            "pair_blacklist": [],
        },
        "entry_pricing": {
            "price_side": "same",
            "use_order_book": True,
            "order_book_top": 1,
            "price_last_balance": 0.0,
        },
        "exit_pricing": {
            "price_side": "other",
            "use_order_book": True,
            "order_book_top": 1,
        },
        "pairlists": [{"method": "StaticPairList"}],
        "freqai": {
            "enabled": True,
            "purge_old_models": 2,
            "train_period_days": 90,
            "backtest_period_days": 7,
            "save_backtest_models": False,
            "live_retrain_hours": 24,
            "identifier": "ownex-freqai-spot-v1",
            "feature_parameters": {
                "include_timeframes": ["5m", "15m", "1h"],
                "label_period_candles": 12,
                "include_shifted_candles": 2,
                "DI_threshold": 1.0,
                "principal_component_analysis": False,
                "use_SVM_to_remove_outliers": False,
                "indicator_periods_candles": [10, 14, 20, 30],
                "plot_feature_importances": 0,
            },
            "data_split_parameters": {"test_size": 0.2, "random_state": 42},
            "model_training_parameters": {"verbosity": -1},
        },
        "api_server": {
            "enabled": True,
            "listen_ip_address": "127.0.0.1",
            "listen_port": 8091,
            "verbosity": "error",
            "enable_openapi": False,
            "username": "",
            "password": "",
            "jwt_secret_key": "",
            "ws_token": "",
        },
        "bot_name": "ownex-freqai-paper",
        "initial_state": "stopped",
        "force_entry_enable": False,
        "internals": {"process_throttle_secs": 5},
    }

    if existing:
        _deep_merge(config, existing)
    if overrides:
        _deep_merge(config, overrides)

    # Immutable pilot invariants — intentionally applied after all merges.
    config["trading_mode"] = "spot"
    config.pop("margin_mode", None)
    config["max_open_trades"] = 1
    config["stake_currency"] = "USDT"
    config["dry_run"] = True
    config["dry_run_wallet"] = _positive_float(paper_capital_usdt, DEFAULT_PAPER_CAPITAL_USDT)
    config["tradable_balance_ratio"] = 0.80
    config["timeframe"] = "5m"
    config["fee"] = 0.001
    config["initial_state"] = "stopped"
    config["force_entry_enable"] = False

    stake_ceiling = min(_positive_float(max_stake_usdt, DEFAULT_MAX_STAKE_USDT), DEFAULT_MAX_STAKE_USDT)
    config["stake_amount"] = stake_ceiling
    config["exchange"] = config.get("exchange")
    if not isinstance(config["exchange"], dict):
        config["exchange"] = {}
    config["exchange"]["name"] = "binance"
    # No exchange credentials are written to Freqtrade's config in this pilot.
    config["exchange"]["key"] = ""
    config["exchange"]["secret"] = ""
    config["exchange"]["pair_whitelist"] = ["BTC/USDT"]
    config["exchange"]["pair_blacklist"] = []
    for field in ("ccxt_config", "ccxt_async_config"):
        if not isinstance(config["exchange"].get(field), dict):
            config["exchange"][field] = {}
        config["exchange"][field]["enableRateLimit"] = True
    config["pairlists"] = [{"method": "StaticPairList"}]
    # Safety policy is immutable for the paper pilot; caller overrides cannot disable it.
    config["protections"] = deepcopy(DEFAULT_PAPER_PROTECTIONS)

    config["freqai"] = config.get("freqai")
    if not isinstance(config["freqai"], dict):
        config["freqai"] = {}
    config["freqai"]["enabled"] = True
    config["freqai"].setdefault("purge_old_models", 2)
    config["freqai"].setdefault("train_period_days", 90)
    config["freqai"].setdefault("backtest_period_days", 7)
    config["freqai"].setdefault("save_backtest_models", False)
    config["freqai"].setdefault("live_retrain_hours", 24)
    config["freqai"].setdefault("identifier", "ownex-freqai-spot-v1")
    config["freqai"].setdefault(
        "feature_parameters",
        {
            "include_timeframes": ["5m", "15m", "1h"],
            "label_period_candles": 12,
            "include_shifted_candles": 2,
            "DI_threshold": 1.0,
            "principal_component_analysis": False,
            "use_SVM_to_remove_outliers": False,
            "indicator_periods_candles": [10, 14, 20, 30],
            "plot_feature_importances": 0,
        },
    )
    config["freqai"].setdefault("data_split_parameters", {"test_size": 0.2, "random_state": 42})
    config["freqai"].setdefault("model_training_parameters", {"verbosity": -1})

    api_server = config.get("api_server")
    if not isinstance(api_server, dict):
        api_server = {}
    api_server["enabled"] = True
    api_server["listen_ip_address"] = "127.0.0.1"
    api_server["listen_port"] = 8091
    api_server["enable_openapi"] = False
    for field in ("username", "password", "jwt_secret_key", "ws_token"):
        if not api_server.get(field) or str(api_server[field]).lower() in {"somethingrandom", "change-me", "password"}:
            api_server[field] = token_urlsafe(32)
    config["api_server"] = api_server
    return config
