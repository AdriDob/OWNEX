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
