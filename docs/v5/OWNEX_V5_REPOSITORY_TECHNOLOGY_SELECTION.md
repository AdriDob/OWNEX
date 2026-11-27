# OWNEX V5 — REPOSITORY TECHNOLOGY SELECTION

Evaluation vs existing stack (no new deps added blindly). Criteria: activity, license, maturity, integration cost, concrete benefit.

## KEEP (already in stack, verified)
- FastAPI + Pydantic + SQLAlchemy + httpx — backend core. No change.
- Vue 3 + TS + Tailwind v4 + Vite + vue-router — frontend. No React introduction.
- pytest + ruff (+ mypy configured) — quality gates already enforced.
- Foundry 1.10.0 + solc 0.8.37 + slither 0.11.6 — NOW INSTALLED for audit work (`~/.foundry`, pipx). Reusable for future contest audits.
- ccxt — already a dep; exchange abstraction kept.

## EVALUATE LATER (not installed — need demonstrated need)
- vectorbt/vectorbtpro — quant adapter exists but deps absent; only install if backtesting becomes a priority path.
- backtrader — same; redundant with vectorbt — pick ONE if needed.
- freqtrade/hummingbot — external binaries; treat as optional integrations, not core deps.
- LangGraph/Autogen/CrewAI — OWNEX agent orchestration is file/session-based today; evaluate only if subagent coordination needs durable state/checkpointing. Current run_subagent mechanism suffices for now.
- Prefect/Temporal/Dagster — scheduler exists (core/scheduler); no evidence current scheduler is insufficient. DO NOT add.
- NATS/Redis — EventBus is in-process; only adopt if multi-process workers become real.
- Mythril/Echidna — slither+forge covered this audit; add only if a contest demands symbolic execution.
- yfinance — for equities data if IAL/BYMA path opens; not now.

## DECISION RULE
A repo enters the stack only with: license compatible, maintenance <6mo stale, concrete OWNEX use-case, isolated install, tests. References are evaluated, never auto-executed.
