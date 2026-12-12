# OWNEX FreqAI pilot

This package adds a conservative, long-only Binance Spot research strategy to the
existing OWNEX Investment Hub. It is a paper-trading baseline, not a return
guarantee or a production-ready strategy.

## Runtime contract

- Freqtrade runs in its own environment/container with the FreqAI dependencies.
- The OWNEX Python environment is not upgraded or modified by this integration.
- The generated configuration is always Spot + dry-run, one open trade, BTC/USDT
  only, a 25 USDT simulated wallet and a 10 USDT stake ceiling by default.
- Live orders are blocked by `FreqtradeAdapter.start_bot()` in this pilot.
- The generated Freqtrade config is stored under OWNEX data and chmod'd to 0600
  on POSIX systems. Freqtrade API credentials are generated per config and bound
  to localhost. Exchange API keys are not copied into this config.
- Data download is opt-in through the adapter's `download_data: true` option;
  initialization does not silently download large historical datasets.

## Install Freqtrade with FreqAI

Use the official Freqtrade installation instructions and choose the FreqAI
dependencies. Freqtrade currently documents Python 3.12+ for its standard
installation. The adapter in this branch invokes a local `freqtrade` executable
from an isolated environment; Docker/container process orchestration is not
wired into this branch yet. See:

- https://www.freqtrade.io/en/stable/freqai/
- https://www.freqtrade.io/en/stable/docker_quickstart/
- https://www.freqtrade.io/en/latest/installation/
- https://www.freqtrade.io/en/2026.7/freqai-feature-engineering/

The Freqtrade executable must be available to the OWNEX backend process. The
strategy file is self-contained and does not import OWNEX's investment package;
the main backend passes the project path only for runtime tooling. Install
Freqtrade separately; do not add its dependency stack to OWNEX's main Python environment. The local API server binds to 127.0.0.1:8091 to avoid OWNEX/Kestra's 8080 port.

## Research and validation

The initial model is `LightGBMRegressor`. The strategy emits features using the
current FreqAI feature-engineering API, predicts a 12-candle forward return,
rejects invalid/outlier predictions, and requires a 0.5% predicted edge before
entering. Position sizing budgets 0.5% of equity for the stop distance plus
round-trip fees and slippage assumptions. If the exchange minimum exceeds this
risk budget, the trade is rejected.

Before any live mode is considered, run a walk-forward evaluation, Freqtrade
lookahead-analysis, backtesting with measured fees/slippage, and at least 30 days
of forward paper trading with a meaningful sample. The current pilot has no live
execution path.

## Risk controls and operational behavior

- Per-trade sizing targets 0.5% of equity at risk, with a 2% strategy stop,
  round-trip fee/slippage assumptions, and a 40% maximum position allocation.
- Freqtrade protections are immutable in the generated paper config:
  StoplossGuard, plus equity-based MaxDrawdown locks at 1.5% (1 day), 3% (7
  days), and 8% (30 days). These protections pause new entries after closed
  trades; they do not liquidate positions or kill the Freqtrade process.
- OWNEX's risk supervisor polls the authenticated Freqtrade `/daily`,
  `/weekly`, and `/status` endpoints every 30 seconds. It combines closed
  trade PnL from the daily/weekly windows with the current open-trade
  `profit_abs` from `/status`. Its day/week windows follow Freqtrade's UTC
  calendar. A combined daily loss of 1.5% or weekly loss
  of 3% requests Freqtrade `/stopbuy` (blocks new entries while existing
  positions continue to be managed by their exit rules) and creates a
  persistent `freqtrade.risk-lock.json`. The lock blocks adapter restarts
  until a human reviews the event and manually removes the lock file.
- The 30-day `MaxDrawdown` protection uses Freqtrade's closed-trade equity
  history; it does not include open-trade floating PnL. The daily/weekly
  supervisor does include open PnL, updated on each 30-second poll. The
  per-trade stoploss remains the fastest configured position-level guard.
  This is a software risk control, not an exchange-side guaranteed loss cap;
  fast market gaps and API/poll delays can exceed configured thresholds.
- If the risk API/authentication becomes unavailable for 10 consecutive
  30-second checks (after startup grace), OWNEX latches a monitor-unavailable
  risk lock and tries to stop trading. If the API stop fails, OWNEX terminates
  the process only when its persisted PID, process start time, and command line
  can be verified. An unverified PID is never signalled.
- Process identity is persisted in `freqtrade.pid.json` with restrictive
  permissions on POSIX and rechecked after OWNEX API restart. Automatic
  recovery of process identity currently relies on Linux `/proc`; other
  platforms fail closed rather than signal an unknown process.
- Atlas uses generated Freqtrade API credentials from the mode-0600 config
  (or explicit environment overrides), obtains JWT access/refresh tokens, and
  sends credentials only to loopback over HTTP or to a remote endpoint over
  HTTPS. Credentials and tokens are not logged.

These thresholds are conservative pilot defaults, not optimized strategy
parameters. Confirm their behavior in dry-run and inspect the risk-lock record
before any manual reset.
