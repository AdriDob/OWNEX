"""Freqtrade Strategy Runner Adapter for OWNEX.

Integration with Freqtrade - the open-source crypto trading bot framework.
Based on: https://github.com/freqtrade/freqtrade
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import signal
import subprocess
import time
from pathlib import Path
from typing import Any

from core.investment._paths import adapter_dir
from core.investment.freqai.config import build_freqtrade_config
from core.investment.freqai.risk import (
    DEFAULT_DAILY_LOSS_LIMIT_PCT,
    DEFAULT_WEEKLY_LOSS_LIMIT_PCT,
    evaluate_period_loss_limits,
)

logger = logging.getLogger("orion.investment.freqtrade")

_ACTIVE_PROCESSES: dict[str, subprocess.Popen] = {}
_RISK_SUPERVISOR_TASKS: dict[str, asyncio.Task[Any]] = {}
_RISK_POLL_INTERVAL_SECONDS = 30
_RISK_MONITOR_FAILURE_LIMIT = 10  # 5-minute startup/network grace at a 30-second poll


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
        self._pid_file = self._freqtrade_dir / "freqtrade.pid.json"
        self._risk_lock_file = self._freqtrade_dir / "freqtrade.risk-lock.json"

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

    def _read_risk_lock(self) -> dict[str, Any] | None:
        if not self._risk_lock_file.exists():
            return None
        try:
            payload = json.loads(self._risk_lock_file.read_text(encoding="utf-8"))
            if isinstance(payload, dict) and payload.get("locked") is True:
                return payload
        except (OSError, json.JSONDecodeError):
            pass
        # A present but unreadable/invalid lock must never silently unlock trading.
        return {
            "locked": True,
            "reason": "risk_lock_state_unreadable",
            "requires_human_reset": True,
        }

    def _write_risk_lock(self, reason: str, metrics: dict[str, Any] | None = None) -> None:
        payload = {
            "locked": True,
            "reason": reason,
            "created_at": time.time(),
            "metrics": metrics or {},
            "requires_human_reset": True,
        }
        self._risk_lock_file.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._risk_lock_file.with_suffix(".tmp")
        temporary.write_text(json.dumps(payload, indent=2, allow_nan=False), encoding="utf-8")
        try:
            os.chmod(temporary, 0o600)
        except OSError:
            pass
        temporary.replace(self._risk_lock_file)

    async def ensure_risk_supervisor(self) -> bool:
        """Start or recover the persisted paper-trading risk watchdog."""
        process_key = str(self._freqtrade_dir.resolve())
        if self._read_risk_lock():
            return False
        status = self.get_bot_status()
        if not status.get("running") or status.get("managed") is False:
            return False
        task = _RISK_SUPERVISOR_TASKS.get(process_key)
        if task is None or task.done():
            _RISK_SUPERVISOR_TASKS[process_key] = asyncio.create_task(
                self._risk_supervisor_loop(process_key),
                name=f"ownex-freqtrade-risk-{status.get('pid')}",
            )
        return True

    async def _risk_supervisor_loop(self, process_key: str) -> None:
        """Monitor realized daily/weekly PnL and latch a graceful Freqtrade stop-entry lock."""
        from apps.atlas.connectors.freqtrade.connector import FreqtradeConnector

        connector = FreqtradeConnector()
        consecutive_failures = 0
        try:
            while True:
                if self._read_risk_lock():
                    return
                process_status = self.get_bot_status()
                if not process_status.get("running"):
                    return
                if process_status.get("managed") is False:
                    logger.error("Freqtrade PID identity is unverified; risk supervisor cannot safely attach")
                    return

                try:
                    if connector._client is None and not await connector.connect():
                        raise RuntimeError("freqtrade_api_auth_unavailable")
                    windows = await connector.get_profit_windows()
                    if windows is None:
                        raise RuntimeError("freqtrade_pnl_unavailable")

                    decision = evaluate_period_loss_limits(
                        windows["daily"]["rel_profit"],
                        windows["weekly"]["rel_profit"],
                    )
                    if decision.triggered:
                        self._write_risk_lock(
                            decision.reason,
                            {
                                "daily": windows["daily"],
                                "weekly": windows["weekly"],
                                "daily_limit_pct": DEFAULT_DAILY_LOSS_LIMIT_PCT,
                                "weekly_limit_pct": DEFAULT_WEEKLY_LOSS_LIMIT_PCT,
                            },
                        )
                        stopped = await connector.stop_new_entries()
                        if not stopped:
                            # API stop failed; terminate only the PID whose identity
                            # is verified by the persisted PID record.
                            await self.stop_bot()
                        logger.critical(
                            "OWNEX FreqAI risk lock triggered: %s; new entries blocked; manual reset required",
                            decision.reason,
                        )
                        return
                    consecutive_failures = 0
                except Exception as exc:
                    consecutive_failures += 1
                    logger.warning(
                        "FreqAI risk monitor failure %s/%s: %s",
                        consecutive_failures,
                        _RISK_MONITOR_FAILURE_LIMIT,
                        type(exc).__name__,
                    )
                    if consecutive_failures >= _RISK_MONITOR_FAILURE_LIMIT:
                        self._write_risk_lock(
                            "risk_monitor_unavailable",
                            {"consecutive_failures": consecutive_failures},
                        )
                        stopped = await connector.stop_new_entries()
                        if not stopped:
                            await self.stop_bot()
                        logger.critical("FreqAI new entries locked because its risk monitor became unavailable")
                        return

                await asyncio.sleep(_RISK_POLL_INTERVAL_SECONDS)
        except asyncio.CancelledError:
            raise
        finally:
            await connector.disconnect()
            current = _RISK_SUPERVISOR_TASKS.get(process_key)
            if current is asyncio.current_task():
                _RISK_SUPERVISOR_TASKS.pop(process_key, None)

    def _read_process_state(self) -> dict[str, Any] | None:
        try:
            state = json.loads(self._pid_file.read_text(encoding="utf-8"))
            if not isinstance(state, dict):
                return None
            pid = int(state.get("pid", 0))
            if pid <= 0 or state.get("config_path") != str(self._config_file.resolve()):
                return None
            return state
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            return None

    def _write_process_state(self, pid: int, strategy: str) -> None:
        state: dict[str, Any] = {
            "pid": int(pid),
            "strategy": strategy,
            "config_path": str(self._config_file.resolve()),
            "started_at": time.time(),
            "process_start_ticks": self._read_proc_start_ticks(pid),
        }
        self._pid_file.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._pid_file.with_suffix(".tmp")
        temporary.write_text(json.dumps(state, indent=2), encoding="utf-8")
        try:
            os.chmod(temporary, 0o600)
        except OSError:
            pass
        temporary.replace(self._pid_file)

    def _remove_process_state(self) -> None:
        try:
            self._pid_file.unlink(missing_ok=True)
        except OSError as exc:
            logger.warning("Could not remove Freqtrade PID state: %s", type(exc).__name__)

    @staticmethod
    def _pid_exists(pid: int) -> bool:
        try:
            os.kill(pid, 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        except OSError:
            return False

    @staticmethod
    def _read_proc_start_ticks(pid: int) -> str | None:
        """Read Linux process start ticks to protect against PID reuse."""
        try:
            stat_text = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
            tail = stat_text[stat_text.rfind(")") + 2 :].split()
            return tail[19] if len(tail) > 19 else None
        except (OSError, IndexError):
            return None

    def _process_matches(self, state: dict[str, Any]) -> bool:
        """Fail closed unless the persisted PID still belongs to this Freqtrade bot."""
        try:
            pid = int(state["pid"])
            if not self._pid_exists(pid):
                return False
            expected_start = state.get("process_start_ticks")
            current_start = self._read_proc_start_ticks(pid)
            if not expected_start or not current_start or str(expected_start) != current_start:
                return False
            cmdline = Path(f"/proc/{pid}/cmdline").read_bytes().decode("utf-8", errors="replace")
            arguments = [arg for arg in cmdline.split("\0") if arg]
            return (
                "freqtrade" in cmdline.lower()
                and "trade" in arguments
                and str(self._config_file.resolve()) in arguments
            )
        except (OSError, KeyError, TypeError, ValueError):
            return False

    async def start_bot(self, strategy: str, dry_run: bool = True) -> dict[str, Any]:
        """Start the OWNEX FreqAI paper bot. Live mode is disabled in this pilot."""
        if not dry_run:
            return {"success": False, "error": "Live trading is disabled: this OWNEX FreqAI pilot is paper-only."}
        risk_lock = self._read_risk_lock()
        if risk_lock:
            return {
                "success": False,
                "error": "FreqAI risk lock is active; a human must review the loss event and reset the lock manually.",
                "risk_lock": risk_lock,
            }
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
                str(self._config_file.resolve()),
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
                    start_new_session=(os.name == "posix"),
                )
            finally:
                log_handle.close()
            try:
                self._write_process_state(process.pid, strategy)
            except Exception:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
                raise
            _ACTIVE_PROCESSES[process_key] = process
            await self.ensure_risk_supervisor()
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
        """Recover paper-process status and expose any persistent risk lockout."""
        process_key = str(self._freqtrade_dir.resolve())
        risk_lock = self._read_risk_lock()
        lock_fields = {"risk_locked": bool(risk_lock), "risk_lock": risk_lock}
        process = _ACTIVE_PROCESSES.get(process_key)
        if process is not None:
            return_code = process.poll()
            if return_code is None:
                return {"running": True, "pid": process.pid, "recovered": False, "managed": True, **lock_fields}
            _ACTIVE_PROCESSES.pop(process_key, None)
            self._remove_process_state()
            return {"running": False, "pid": None, "exit_code": return_code, **lock_fields}

        state = self._read_process_state()
        if state is None:
            if self._pid_file.exists():
                return {
                    "running": True,
                    "pid": None,
                    "recovered": False,
                    "managed": False,
                    "error": "pid_state_unreadable_or_mismatched",
                    **lock_fields,
                }
            return {"running": False, "pid": None, **lock_fields}
        pid = int(state["pid"])
        if not self._pid_exists(pid):
            self._remove_process_state()
            return {"running": False, "pid": None, **lock_fields}
        if not self._process_matches(state):
            return {
                "running": True,
                "pid": pid,
                "recovered": False,
                "managed": False,
                "error": "pid_identity_unverified",
                **lock_fields,
            }
        return {"running": True, "pid": pid, "recovered": True, "managed": True, **lock_fields}

    async def stop_bot(self) -> dict[str, Any]:
        """Stop only the verified paper process, including after API restarts."""
        process_key = str(self._freqtrade_dir.resolve())
        status = self.get_bot_status()
        if not status.get("running"):
            return {"success": False, "error": "No active FreqAI paper process found"}
        if status.get("managed") is False:
            return {
                "success": False,
                "error": "Process is alive but its identity cannot be verified; refusing to terminate it",
                "pid": status.get("pid"),
            }

        process = _ACTIVE_PROCESSES.get(process_key)
        pid = int(status["pid"])
        try:
            if process is not None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
            else:
                state = self._read_process_state()
                if state is None or not self._process_matches(state):
                    return {
                        "success": False,
                        "error": "Persisted process identity changed; refusing to signal it",
                        "pid": pid,
                    }
                os.kill(pid, signal.SIGTERM)
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline and self._process_matches(state):
                    await asyncio.sleep(0.1)
                if self._process_matches(state):
                    os.kill(pid, signal.SIGKILL)
                    deadline = time.monotonic() + 5
                    while time.monotonic() < deadline and self._process_matches(state):
                        await asyncio.sleep(0.1)
                    if self._process_matches(state):
                        return {"success": False, "error": "Freqtrade process did not stop", "pid": pid}

            _ACTIVE_PROCESSES.pop(process_key, None)
            self._remove_process_state()
            return {"success": True, "stopped": True, "pid": pid}
        except (OSError, subprocess.TimeoutExpired) as exc:
            logger.error("Freqtrade paper stop failed: %s", type(exc).__name__)
            return {"success": False, "error": "Freqtrade paper process could not be stopped safely", "pid": pid}
        except Exception as exc:
            logger.error("Freqtrade paper stop failed: %s", type(exc).__name__)
            return {"success": False, "error": "Unexpected error while stopping Freqtrade paper process"}

def build_freqtrade_adapter(config: dict[str, Any] | None = None) -> FreqtradeAdapter:
    """Factory function to create Freqtrade adapter."""
    return FreqtradeAdapter(config)
