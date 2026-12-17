# OWNEX Canonical Components — Single Source of Truth (v1.0)

Verified against code on 2026-11-09. When two implementations exist, this table says which is canonical. Update on any architecture change.

| Responsibility | Canonical implementation | Compatibility / twin | State |
|---|---|---|---|
| API surface | `api/main.py` + `api/routers/*` | — | VERIFIED |
| Connection framework | `api/routers/connection_manager.py` + `cores/connections/` (catalog, snapshots, sync_history, importer, financial_normalizer, portfolio_view, mcp_consent) | — | VERIFIED (unit) |
| Broker clients | `cores/brokers/{iol_client,iol_stream,ppi_client,binance_client}.py` | — | IMPLEMENTED (mocks only) |
| Identity/secrets vault | `cores/identity_vault.py` | `core/credentials/vault.py` (legacy) | CANONICAL = cores |
| External portfolio read-model | `cores/connections/portfolio_view.py` | — | VERIFIED |
| Income ledger | `cores/ledger/__init__.py` (`record_event`, `LedgerEvent`) | — | VERIFIED |
| Income candidates bridge | `POST /api/connection-manager/portfolio/income-candidates/import` | — | VERIFIED |
| OWNEX MCP server (for Perch/agents) | `core/mcp_ownex_server.py` | `core/mcp_rastro.py` (untracked WIP, NOT canonical) | VERIFIED |
| Remote job matcher | `cores/opportunity/remote_job_matcher.py` | — | VERIFIED |
| Job feeds (real) | `cores/opportunity/job_feeds.py` (Remotive, Arbeitnow, RemoteOK, Jobicy, WeWorkRemotely RSS) | `core/opportunity/adapters/jobs/*` = MOCK, unregistered, NOT canonical | VERIFIED |
| Job tracker (application pipeline) | `cores/opportunity/job_tracker.py` | — | VERIFIED |
| Application drafter | `cores/opportunity/application_drafter.py` | — | VERIFIED |
| User profile (matcher/drafter) | `cores/opportunity/user_profile.py` + `GET/PUT /api/opportunities/profile` | — | VERIFIED |
| Work Platform enum | `cores/direct_work_engine/models.py::WorkPlatform` | `core/` twin | CANONICAL = cores |
| Adapter registry | `core/opportunity/adapters/__init__.py` (`_seed_defaults`) | `cores/opportunity/` twins exist | CANONICAL = core |
| TaskMarket discovery | `core/opportunity/adapters/agent_markets.py::TaskmarketAdapter` (api.taskmarket.dev — live verified 2026-11-23) | dead twins `adapters/taskmarket.py` + `development_rewards/` + `dev_bounty_factory.py` DELETED (pointed at dead api.taskmarket.xyz) | CANONICAL = core |
| TaskMarket write actions | `core/opportunity/agent_market_actions.py::TaskmarketActions` + `core/opportunity/executors/taskmarket_executor.py` (queue-routed, approval-gated) | — | CANONICAL = core |
| Zero-barrier eligibility | `cores/zero_barrier_eligibility.py` | — | IMPLEMENTED |
| Mercenary scorer | `core/opportunity/mercenary_filter.py` | — | IMPLEMENTED |
| Scheduler runtime | `core/scheduler/jobs.py` (`cores/` has NO scheduler pkg) | `cores/` copy is STALE | CANONICAL = core |
| Twin-tree ownership map | `docs/architecture/TWIN_TREE_AUDIT.md` — 421 common paths, 115 divergent, runtime split verified | — | AUDITED |
| Frontend | `frontend/` (Vue3+Vite+Tailwind4) | — | VERIFIED (build green) |
| Trading adapters | `core/investment/adapters/*` (Freqtrade, Hummingbot, Polymarket CLOB, quant research, etc.) | — | PARTIAL; consult `_capabilities.py` for per-adapter evidence and write gates |
| Capital engines | `cores/capital/*` (runway, risk, allocation…) | `core/investment/*` | PARTIAL — not wired to external portfolio (FX decision pending) |
| Crypto data | `cores/crypto/*` (coingecko, evm, solana, tron…) | — | PARTIAL |
| Quant strategies / Income Lab | `core/quant/contracts.py`, `core/quant/evaluation.py` (F1 contracts + evaluation gate; thresholds in `config/income_lab_gates.json`), `core/quant/capital.py`, `core/quant/runtime.py` (F4 core: CapitalPolicy + durable LabRun lifecycle; SQLite), `core/quant/strategy_catalog.py` + `config/income_lab_strategies/` (declarative StrategySpec drafts, e.g. TSMOM Binance Spot long/flat), `core/quant/data_lab.py` (F2.1: public Binance Spot klines, immutable JSONL datasets + SHA-256 manifests; F2.2: atomic publish, bounded retries, request logs), `core/quant/backtest_tsmom.py` (deterministic TSMOM long/flat backtest over Data Lab datasets; provisional costs; simulation only; Parquet/DuckDB pending; specs: `docs/architecture/OWNEX_INCOME_LAB_SPEC.md` + `docs/architecture/OWNEX_INCOME_LAB_UX_SPEC.md` + `docs/architecture/OWNEX_INCOME_LAB_STRATEGY_SHORTLIST.md`) | `core/investment/adapters/quant_research_adapter.py` supplies existing VectorBT/Backtrader wrappers | F1 GATE IMPLEMENTED (simulation-only, tests green); F4 CORE IMPLEMENTED PARTIAL (lifecycle/leases/heartbeat/recovery; workers+paper sessions NOT IMPLEMENTED); F2/F3/F5/F6/F7 NOT IMPLEMENTED |

## Explicitly NOT canonical / do not use

- `work/ownex-economy-active-earn/` — parallel copy, ignore.
- `.quarantine/` — archived duplicates, ignore.
- `core/opportunity/adapters/jobs/*.py` — mock data, unregistered; never wire without real feeds.
- `api/routers/opportunity.py` — dead router (not in `main.py`, broken import); use `opportunities.py`.
- Upwork — excluded (`platform_connectors` enabled=False; enum kept for history only).
