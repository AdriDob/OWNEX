"""Freqtrade Strategy Runner Adapter for OWNEX.

Integration with Freqtrade - the open-source crypto trading bot framework.
Based on: https://github.com/freqtrade/freqtrade
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

from core.investment._paths import adapter_dir
from core.investment.freqai.config import build_freqtrade_config

logger = logging.getLogger("orion.investment.freqtrade")

_ACTIVE_PROCESSES: dict[str, subprocess.Popen] = {}


class FreqtradeAdapter:
    """Freqtrade strategy runner and backtesting adapter.

    Provides:
    - Strategy execution (dry-run/live)
    - Backtesting engine
    - Hyperopt optimization
    - Performance analytics
    - Pair management
    """

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        self._config = config or {}
        configured_dir = self._config.get("freqtrade_dir")
        self._freqtrade_dir = Path(configured_dir) if configured_dir else adapter_dir("freqtrade_user")
        self._config_file = self._freqtrade_dir / "config.json"
        self._strategies_dir = self._freqtrade_dir / "strategies"
        self._data_dir = self._freqtrade_dir / "data"

    @property
    def name(self) -> str:
        return "freqtrade"

    def _ensure_dirs(self) -> None:
        """Ensure required directories exist."""
        self._freqtrade_dir.mkdir(parents=True, exist_ok=True)
        self._strategies_dir.mkdir(parents=True, exist_ok=True)
        self._data_dir.mkdir(parents=True, exist_ok=True)

    def _get_default_config(self) -> dict[str, Any]:
        """Return the immutable Spot/paper pilot config with FreqAI enabled."""
        return build_freqtrade_config(
            overrides=self._config.get("overrides", {}),
            paper_capital_usdt=self._config.get("paper_capital_usdt", 25.0),
            max_stake_usdt=self._config.get("max_stake_usdt", 10.0),
        )

    def _install_builtin_strategy(self) -> None:
        """Copy the versioned OWNEX strategy into Freqtrade's user_data folder."""
        source = (
            Path(__file__).resolve().parents[1]
            / "freqtrade_user_data"
            / "strategies"
            / "OwnexFreqAIStrategy.py"
        )
        if not source.is_file():
            raise FileNotFoundError(f"OWNEX FreqAI strategy missing: {source}")
        self._strategies_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, self._strategies_dir / source.name)

    def _freqtrade_env(self) -> dict[str, str]:
        """Make the OWNEX risk policy importable by the isolated Freqtrade process."""
        env = os.environ.copy()
        project_root = str(Path(__file__).resolve().parents[3])
        existing = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = os.pathsep.join(part for part in (project_root, existing) if part)
        return env

    async def initialize(self) -> bool:
        """Prepare a paper-only FreqAI user_data directory without network side effects."""
        try:
            self._ensure_dirs()
            existing: dict[str, Any] = {}
            if self._config_file.exists():
                try:
                    loaded = json.loads(self._config_file.read_text(encoding="utf-8"))
                    existing = loaded if isinstance(loaded, dict) else {}
                except (OSError, json.JSONDecodeError) as exc:
                    logger.error("Refusing to overwrite unreadable Freqtrade config: %s", exc)
                    return False

            config = build_freqtrade_config(
                existing,
                overrides=self._config.get("overrides", {}),
                paper_capital_usdt=self._config.get("paper_capital_usdt", 25.0),
                max_stake_usdt=self._config.get("max_stake_usdt", 10.0),
            )
            config["user_data_dir"] = str(self._freqtrade_dir)
            self._config_file.write_text(json.dumps(config, indent=2), encoding="utf-8")
            try:
                os.chmod(self._config_file, 0o600)
            except OSError:
                # Windows ACLs govern access there; POSIX mode bits may not apply.
                pass

            self._install_builtin_strategy()

            if self._config.get("download_data") is True:
                await self._download_data()

            logger.info("Freqtrade paper environment initialized at %s", self._freqtrade_dir)
            return True
        except Exception as exc:
            logger.error("Freqtrade initialization failed: %s", exc)
            return False

    async def _download_data(self) -> None:
        """Download historical data for backtesting."""
        try:
            import subprocess

            pairs = self._config.get("pairs", ["BTC/USDT"])
            timerange = self._config.get("timerange", "20240101-")

            for pair in pairs:
                cmd = [
                    "freqtrade",
                    "download-data",
                    "--pairs",
                    pair,
                    "--timerange",
                    timerange,
                    "--timeframe",
                    "5m",
                    "--config",
                    str(self._config_file),
                ]
                result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
                if result.returncode != 0:
                    logger.warning("Data download failed for %s: %s", pair, result.stderr)
        except Exception as e:
            logger.warning("Data download error: %s", e)

    async def run_backtest(
        self,
        strategy: str,
        pairs: list[str] | None = None,
        timerange: str | None = None,
        timeframe: str = "5m",
    ) -> dict[str, Any]:
        """Run backtest for a strategy."""
        try:
            import subprocess

            pairs = pairs or self._config.get("pairs", ["BTC/USDT"])
            timerange = timerange or self._config.get("timerange", "20240101-")

            cmd = [
                "freqtrade",
                "backtesting",
                "--strategy",
                strategy,
                "--config",
                str(self._config_file),
                "--pairs",
                *pairs,
                "--timerange",
                timerange,
                "--timeframe",
                timeframe,
                "--strategy-path",
                str(self._strategies_dir),
                "--enable-protections",
                "--freqaimodel",
                "LightGBMRegressor",
                "--export",
                "trades",
                "--export-filename",
                f"backtest_{strategy}",
            ]

            result = subprocess.run(cmd, capture_output=True, text=True, timeout=600)

            # Parse results
            return self._parse_backtest_result(result.stdout, result.stderr, result.returncode)
        except Exception as e:
            logger.error("Backtest failed: %s", e)
            return {"error": str(e)}

    def _parse_backtest_result(self, stdout: str, stderr: str, returncode: int) -> dict[str, Any]:
        """Parse backtest output."""
        if returncode != 0:
            return {"success": False, "error": stderr}

        # Try to extract key metrics from output
        result = {"success": True, "raw_output": stdout}

        # Look for summary table
        if "BACKTESTING REPORT" in stdout:
            lines = stdout.split("\n")
            for line in lines:
                if "Profit" in line and "%" in line:
                    result["profit_pct"] = line.strip()
                if "Total/Daily" in line:
                    result["daily_profit"] = line.strip()
                if "Max Drawdown" in line:
                    result["max_drawdown"] = line.strip()
                if "Sharpe" in line:
                    result["sharpe"] = line.strip()

        return result

    async def run_hyperopt(
        self,
        strategy: str,
        epochs: int = 100,
        spaces: list[str] | None = None,
    ) -> dict[str, Any]:
        """Run hyperopt optimization."""
        try:
            import subprocess

            spaces = spaces or ["buy", "sell", "roi", "stoploss", "trailing"]

            cmd = [
                "freqtrade",
                "hyperopt",
                "--strategy",
                strategy,
                "--config",
                str(self._config_file),
                "--epochs",
                str(epochs),
                "--spaces",
                *spaces,
                "--hyperopt-loss",
                "SharpeHyperOptLoss",
            ]

            result = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)

            return {
                "success": result.returncode == 0,
                "stdout": stdout if (stdout := result.stdout) else "",
                "stderr": result.stderr,
            }
        except Exception as e:
            logger.error("Hyperopt failed: %s", e)
            return {"error": str(e)}

    async def list_strategies(self) -> list[dict[str, Any]]:
        """List available strategies."""
        strategies = []
        for py_file in self._strategies_dir.glob("*.py"):
            if py_file.name.startswith("_"):
                continue
            strategies.append(
                {
                    "name": py_file.stem,
                    "file": py_file.name,
                    "path": str(py_file),
                }
            )
        return strategies

    async def create_strategy_template(self, name: str, template: str = "sample") -> bool:
        """Create a new strategy from template."""
        try:
            import subprocess

            cmd = [
                "freqtrade",
                "new-strategy",
                "--strategy",
                name,
                "--template",
                template,
            ]
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)

            if result.returncode == 0:
                # Move to our strategies dir
                src = Path(f"user_data/strategies/{name}.py")
                if src.exists():
                    dst = self._strategies_dir / f"{name}.py"
                    src.rename(dst)
            return result.returncode == 0
        except Exception as e:
            logger.error("Strategy creation failed: %s", e)
            return False

    async def get_performance(self) -> dict[str, Any]:
        """Get performance metrics from live/dry-run."""
        try:
            import subprocess

            cmd = [
                "freqtrade",
                "show-performance",
                "--config",
                str(self._config_file),
            ]
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)

            return {
                "success": result.returncode == 0,
                "output": result.stdout,
            }
        except Exception as e:
            logger.error("Performance fetch failed: %s", e)
            return {"error": str(e)}

    async def start_bot(self, strategy: str, dry_run: bool = True) -> dict[str, Any]:
        """Start the OWNEX FreqAI paper bot. Live mode is disabled in this pilot."""
        if not dry_run:
            return {"success": False, "error": "Live trading is disabled: this OWNEX FreqAI pilot is paper-only."}
        process_key = str(self._freqtrade_dir.resolve())
        current = self.get_bot_status()
        if current["running"]:
            return {"success": False, "error": "FreqAI paper bot is already running", "pid": current["pid"]}
        try:
            if not await self.initialize():
                return {"success": False, "error": "Freqtrade paper environment initialization failed"}
            config = json.loads(self._config_file.read_text(encoding="utf-8"))
            config["initial_state"] = "running"
            self._config_file.write_text(json.dumps(config, indent=2), encoding="utf-8")
            try:
                os.chmod(self._config_file, 0o600)
            except OSError:
                pass

            cmd = [
                "freqtrade",
                "trade",
                "--strategy",
                strategy,
                "--strategy-path",
                str(self._strategies_dir),
                "--freqaimodel",
                "LightGBMRegressor",
                "--config",
                str(self._config_file),
                "--dry-run",
            ]
            log_handle = (self._freqtrade_dir / "freqtrade.log").open("a", encoding="utf-8")
            try:
                process = subprocess.Popen(
                    cmd,
                    cwd=str(self._freqtrade_dir),
                    env=self._freqtrade_env(),
                    stdout=log_handle,
                    stderr=subprocess.STDOUT,
                )
            finally:
                log_handle.close()
            _ACTIVE_PROCESSES[process_key] = process
            return {
                "success": True,
                "pid": process.pid,
                "log_file": str(self._freqtrade_dir / "freqtrade.log"),
                "mode": "PAPER_TRADING",
                "strategy": strategy,
                "model": "LightGBMRegressor",
                "message": f"FreqAI paper bot started with strategy {strategy}",
            }
        except FileNotFoundError:
            return {"success": False, "error": "Freqtrade executable not found; install the isolated FreqAI runtime first"}
        except Exception as exc:
            logger.error("Freqtrade paper bot start failed: %s", exc)
            return {"success": False, "error": str(exc)}



    def get_bot_status(self) -> dict[str, Any]:
        """Return status for a paper process launched by this OWNEX API process."""
        process_key = str(self._freqtrade_dir.resolve())
        process = _ACTIVE_PROCESSES.get(process_key)
        if process is None:
            return {"running": False, "pid": None}
        return_code = process.poll()
        if return_code is not None:
            _ACTIVE_PROCESSES.pop(process_key, None)
            return {"running": False, "pid": None, "exit_code": return_code}
        return {"running": True, "pid": process.pid}

    async def stop_bot(self) -> dict[str, Any]:
        """Stop only the paper process created by this running OWNEX API process."""
        process_key = str(self._freqtrade_dir.resolve())
        process = _ACTIVE_PROCESSES.get(process_key)
        if process is None or process.poll() is not None:
            _ACTIVE_PROCESSES.pop(process_key, None)
            return {"success": False, "error": "No active FreqAI paper process managed by this API process"}
        try:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
            _ACTIVE_PROCESSES.pop(process_key, None)
            return {"success": True, "stopped": True, "pid": process.pid}
        except Exception as exc:
            logger.error("Freqtrade paper stop failed: %s", exc)
            return {"success": False, "error": str(exc)}

def build_freqtrade_adapter(config: dict[str, Any] | None = None) -> FreqtradeAdapter:
    """Factory function to create Freqtrade adapter."""
    return FreqtradeAdapter(config)
