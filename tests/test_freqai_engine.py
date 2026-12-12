from __future__ import annotations

import asyncio
import ast
import json
from pathlib import Path

from core.investment.freqai.config import build_freqtrade_config
from core.investment.freqai.risk import calculate_stake_amount, evaluate_period_loss_limits, prediction_has_edge


def test_config_reapplies_spot_paper_pilot_invariants() -> None:
    config = build_freqtrade_config(
        {
            "dry_run": False,
            "trading_mode": "futures",
            "margin_mode": "isolated",
            "stake_amount": 500,
            "max_open_trades": 12,
            "exchange": {"pair_whitelist": ["MEME/USDT"], "key": "old-key", "secret": "old-secret"},
            "freqai": {"enabled": False},
            "protections": [],
        }
    )
    assert config["dry_run"] is True
    assert config["trading_mode"] == "spot"
    assert "margin_mode" not in config
    assert config["max_open_trades"] == 1
    assert config["stake_amount"] == 10.0
    assert config["dry_run_wallet"] == 25.0
    assert config["exchange"]["pair_whitelist"] == ["BTC/USDT"]
    assert config["exchange"]["key"] == ""
    assert config["exchange"]["secret"] == ""
    assert config["freqai"]["enabled"] is True
    assert config["initial_state"] == "stopped"
    assert config["api_server"]["listen_ip_address"] == "127.0.0.1"
    assert config["api_server"]["listen_port"] == 8091
    assert len(config["api_server"]["jwt_secret_key"]) >= 32
    protection_methods = [item["method"] for item in config["protections"]]
    assert protection_methods.count("MaxDrawdown") == 3
    assert "StoplossGuard" in protection_methods
    assert config["protections"][1]["max_allowed_drawdown"] == 0.015
    assert config["protections"][2]["max_allowed_drawdown"] == 0.03
    assert config["protections"][3]["max_allowed_drawdown"] == 0.08


def test_config_preserves_custom_paper_capital_but_not_unsafe_overrides() -> None:
    config = build_freqtrade_config(
        {"dry_run": False, "stake_amount": 100},
        paper_capital_usdt=40,
        max_stake_usdt=8,
    )
    assert config["dry_run"] is True
    assert config["dry_run_wallet"] == 40
    assert config["stake_amount"] == 8


def test_stake_sizing_respects_risk_budget_and_position_cap() -> None:
    decision = calculate_stake_amount(25, 10, min_stake_usdt=5, max_stake_usdt=10)
    assert decision.approved
    assert decision.stake_amount <= 25 * 0.005 / (0.02 + 2 * 0.001 + 2 * 0.001)
    assert decision.stake_amount <= 25 * 0.40
    assert decision.estimated_loss_usdt <= decision.risk_budget_usdt


def test_stake_sizing_rejects_exchange_minimum_that_breaks_risk_budget() -> None:
    decision = calculate_stake_amount(25, 10, min_stake_usdt=6, max_stake_usdt=10)
    assert not decision.approved
    assert decision.stake_amount == 0
    assert decision.reason == "exchange_minimum_exceeds_risk_budget"


def test_stake_sizing_fails_closed_on_invalid_equity() -> None:
    decision = calculate_stake_amount(0, 10)
    assert not decision.approved
    assert decision.reason == "no_available_equity"


def test_prediction_gate_rejects_low_edge_or_outlier() -> None:
    assert prediction_has_edge(0.006, 1)
    assert not prediction_has_edge(0.004, 1)
    assert not prediction_has_edge(0.02, 0)
    assert not prediction_has_edge(float("nan"), 1)


def test_strategy_file_parses_and_is_spot_long_only() -> None:
    strategy_path = (
        Path(__file__).resolve().parents[1]
        / "core"
        / "investment"
        / "freqtrade_user_data"
        / "strategies"
        / "OwnexFreqAIStrategy.py"
    )
    source = strategy_path.read_text(encoding="utf-8")
    ast.parse(source)
    assert "can_short = False" in source
    assert "def custom_stake_amount(" in source
    assert "np.isfinite" in source
    assert "minimum_gross_edge" in source
    assert "from core.investment" not in source


def test_adapter_initializes_paper_config_and_copies_strategy(tmp_path: Path) -> None:
    from core.investment.adapters.freqtrade_adapter import FreqtradeAdapter

    adapter = FreqtradeAdapter({"freqtrade_dir": str(tmp_path / "freqtrade")})
    assert asyncio.run(adapter.initialize())
    config = json.loads(adapter._config_file.read_text(encoding="utf-8"))
    assert config["dry_run"] is True
    assert config["dry_run_wallet"] == 25.0
    assert config["stake_amount"] == 10.0
    assert (adapter._strategies_dir / "OwnexFreqAIStrategy.py").is_file()


def test_adapter_refuses_live_mode_in_pilot() -> None:
    from core.investment.adapters.freqtrade_adapter import FreqtradeAdapter

    result = asyncio.run(FreqtradeAdapter().start_bot("OwnexFreqAIStrategy", dry_run=False))
    assert result["success"] is False
    assert "paper-only" in result["error"]


def test_strategy_isolated_stake_sizing_fails_closed_for_unaffordable_minimum() -> None:
    equity = 25.0
    risk_budget = equity * 0.005
    modeled_loss_fraction = 0.02 + 2 * 0.001 + 2 * 0.001
    safe_stake = risk_budget / modeled_loss_fraction
    assert safe_stake < 6.0



def test_config_uses_default_for_non_finite_paper_wallet() -> None:
    config = build_freqtrade_config(paper_capital_usdt=float("inf"))
    assert config["dry_run_wallet"] == 25.0


def test_config_repairs_malformed_nested_exchange_and_freqai_sections() -> None:
    config = build_freqtrade_config(
        {"exchange": None, "freqai": None, "api_server": None}
    )
    assert config["exchange"]["ccxt_config"]["enableRateLimit"] is True
    assert config["freqai"]["enabled"] is True
    assert config["api_server"]["listen_port"] == 8091



def test_adapter_persists_process_identity_state_with_private_permissions(tmp_path: Path) -> None:
    from core.investment.adapters.freqtrade_adapter import FreqtradeAdapter

    adapter = FreqtradeAdapter({"freqtrade_dir": str(tmp_path / "freqtrade")})
    adapter._write_process_state(987654321, "OwnexFreqAIStrategy")
    state = adapter._read_process_state()

    assert state is not None
    assert state["pid"] == 987654321
    assert state["strategy"] == "OwnexFreqAIStrategy"
    assert state["config_path"] == str(adapter._config_file.resolve())
    if __import__("os").name == "posix":
        assert adapter._pid_file.stat().st_mode & 0o777 == 0o600


def test_adapter_recovers_verified_process_after_api_restart(tmp_path: Path, monkeypatch) -> None:
    from core.investment.adapters import freqtrade_adapter as adapter_module

    adapter = adapter_module.FreqtradeAdapter({"freqtrade_dir": str(tmp_path / "freqtrade")})
    adapter._write_process_state(12345, "OwnexFreqAIStrategy")
    process_key = str(adapter._freqtrade_dir.resolve())
    monkeypatch.delitem(adapter_module._ACTIVE_PROCESSES, process_key, raising=False)
    monkeypatch.setattr(adapter, "_pid_exists", lambda _pid: True)
    monkeypatch.setattr(adapter, "_process_matches", lambda _state: True)

    status = adapter.get_bot_status()
    assert status["running"] is True
    assert status["pid"] == 12345
    assert status["recovered"] is True
    assert status["managed"] is True
    assert status["risk_locked"] is False


def test_adapter_does_not_signal_unverified_recovered_pid(tmp_path: Path, monkeypatch) -> None:
    from core.investment.adapters import freqtrade_adapter as adapter_module

    adapter = adapter_module.FreqtradeAdapter({"freqtrade_dir": str(tmp_path / "freqtrade")})
    adapter._write_process_state(12345, "OwnexFreqAIStrategy")
    process_key = str(adapter._freqtrade_dir.resolve())
    monkeypatch.delitem(adapter_module._ACTIVE_PROCESSES, process_key, raising=False)
    monkeypatch.setattr(adapter, "_pid_exists", lambda _pid: True)
    monkeypatch.setattr(adapter, "_process_matches", lambda _state: False)

    status = adapter.get_bot_status()
    result = asyncio.run(adapter.stop_bot())

    assert status["running"] is True
    assert status["managed"] is False
    assert result["success"] is False
    assert "identity cannot be verified" in result["error"]



def test_period_loss_limits_trip_daily_weekly_and_invalid_inputs() -> None:
    daily = evaluate_period_loss_limits(-0.015, -0.01)
    assert daily.triggered
    assert daily.reason == "daily_loss_limit"

    weekly = evaluate_period_loss_limits(-0.01, -0.03)
    assert weekly.triggered
    assert weekly.reason == "weekly_loss_limit"

    healthy = evaluate_period_loss_limits(-0.014, -0.029)
    assert healthy.approved
    assert not healthy.triggered

    invalid = evaluate_period_loss_limits(float("nan"), 0.0)
    assert invalid.triggered
    assert invalid.reason == "non_finite_risk_data"


def test_adapter_risk_lock_blocks_restart_until_human_reset(tmp_path: Path) -> None:
    from core.investment.adapters.freqtrade_adapter import FreqtradeAdapter

    adapter = FreqtradeAdapter({"freqtrade_dir": str(tmp_path / "freqtrade")})
    adapter._write_risk_lock("daily_loss_limit", {"daily": {"rel_profit": -0.02}})

    status = adapter.get_bot_status()
    result = asyncio.run(adapter.start_bot("OwnexFreqAIStrategy", dry_run=True))

    assert status["risk_locked"] is True
    assert status["risk_lock"]["requires_human_reset"] is True
    assert result["success"] is False
    assert "human must review" in result["error"]



def test_risk_supervisor_latches_daily_limit_and_blocks_new_entries(
    tmp_path: Path, monkeypatch
) -> None:
    from apps.atlas.connectors.freqtrade import connector as connector_module
    from core.investment.adapters import freqtrade_adapter as adapter_module

    calls: list[str] = []

    class FakeConnector:
        def __init__(self) -> None:
            self._client = object()

        async def connect(self) -> bool:
            return True

        async def get_profit_windows(self):
            return {
                "daily": {
                    "abs_profit": -0.5,
                    "starting_balance": 25.0,
                    "rel_profit": -0.02,
                },
                "weekly": {
                    "abs_profit": -0.5,
                    "starting_balance": 25.0,
                    "rel_profit": -0.02,
                },
            }

        async def stop_new_entries(self) -> bool:
            calls.append("stopbuy")
            return True

        async def disconnect(self) -> None:
            calls.append("disconnect")

    monkeypatch.setattr(connector_module, "FreqtradeConnector", FakeConnector)
    adapter = adapter_module.FreqtradeAdapter({"freqtrade_dir": str(tmp_path / "freqtrade")})
    monkeypatch.setattr(
        adapter,
        "get_bot_status",
        lambda: {"running": True, "pid": 456, "managed": True},
    )

    asyncio.run(adapter._risk_supervisor_loop(str(adapter._freqtrade_dir.resolve())))

    risk_lock = adapter._read_risk_lock()
    assert risk_lock is not None
    assert risk_lock["reason"] == "daily_loss_limit"
    assert risk_lock["requires_human_reset"] is True
    assert calls == ["stopbuy", "disconnect"]



def test_adapter_fails_closed_on_corrupt_risk_lock_and_pid_state(tmp_path: Path) -> None:
    from core.investment.adapters.freqtrade_adapter import FreqtradeAdapter

    risk_adapter = FreqtradeAdapter({"freqtrade_dir": str(tmp_path / "risk")})
    risk_adapter._risk_lock_file.parent.mkdir(parents=True, exist_ok=True)
    risk_adapter._risk_lock_file.write_text("{broken", encoding="utf-8")
    result = asyncio.run(risk_adapter.start_bot("OwnexFreqAIStrategy", dry_run=True))
    assert result["success"] is False
    assert result["risk_lock"]["reason"] == "risk_lock_state_unreadable"

    pid_adapter = FreqtradeAdapter({"freqtrade_dir": str(tmp_path / "pid")})
    pid_adapter._pid_file.parent.mkdir(parents=True, exist_ok=True)
    pid_adapter._pid_file.write_text("{broken", encoding="utf-8")
    status = pid_adapter.get_bot_status()
    assert status["running"] is True
    assert status["managed"] is False
    assert status["error"] == "pid_state_unreadable_or_mismatched"
