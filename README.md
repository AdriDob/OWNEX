# OWNEX

**Personal Autonomous Operating System · Economic Intelligence · AI-Assisted Execution**

OWNEX is a local-first personal technology platform designed to turn goals, information and opportunities into organized, verifiable work. It brings together opportunity discovery, software and security work, AI-assisted task execution, financial intelligence, investment research, automation and a unified control interface.

OWNEX is not just a bug-bounty tool, a trading dashboard, a chatbot or a job aggregator. It is an extensible operating environment that coordinates specialized engines and agents while keeping sensitive data, financial decisions and high-impact actions under explicit user control.

> **Core principle:** OWNEX should tell the user what matters now, what evidence supports it, what action is available, what remains uncertain and what requires a human decision.

---

## Product vision

OWNEX has two permanent economic pillars, supported by a shared intelligence and automation layer:

| Pillar | Mission |
|---|---|
| **Development & Earn** | Discover, evaluate, prepare and complete verifiable paid technical work. |
| **Investment & Wealth Management** | Research markets, understand risk, monitor portfolios and evaluate investment strategies. |
| **Intelligence & Automation** | Coordinate data sources, AI providers, agents, workflows, memory, evidence and approvals across both pillars. |

The goal is a coherent personal operating system: one place to understand opportunities, plan work, monitor capital, delegate bounded tasks to agents and decide what should happen next.

## What OWNEX brings together

### 1. Development & Earn — opportunity-to-payout engine

OWNEX is designed to identify and prioritize real, claimable opportunities across several categories:

- **Security research and bug bounties:** vulnerability disclosure programs, authorized security research, scope and eligibility checks, evidence preparation and report workflows.
- **Software development bounties:** funded GitHub issues, open-source tasks, developer rewards and project-based technical work.
- **AI evaluation and data work:** coding evaluation, model assessment, data and research tasks, subject to platform eligibility and onboarding.
- **Agent-native task markets:** tasks and bounties designed for autonomous or AI-assisted agents, including markets with explicit escrow or payment rules.

The intended workflow is:

`discover → verify → check eligibility → estimate value and effort → prepare → execute authorized work → review → deliver → acceptance → platform payout status`

OWNEX distinguishes opportunity rewards, eligible work, submitted deliverables, accepted rewards and platform payout status. It does not inspect bank or wallet receipts, determine whether personal funds arrived, or infer available capital. Personal financial planning uses only a budget and investable-capital amounts explicitly declared by the user; those values are planning inputs, not system-verified account balances.

### 2. Opportunity intelligence and WorkBank

The opportunity system aggregates and normalizes sources, deduplicates candidates, tracks evidence and organizes work into an actionable queue.

Its decision signals include:

- Reward basis: per-task amount, fixed reward schedule, shared prize pool, program maximum or unknown.
- Source quality, freshness and supporting evidence.
- Scope, eligibility, geography and experience barriers.
- Funding or escrow evidence and payout conditions.
- Time, difficulty, competition, acceptance uncertainty and expected value.
- Payment compatibility and withdrawal constraints.

**Reward Assurance** is intended to prevent headline maximums and shared prize pools from being mistaken for realistic per-task earnings. A source-backed fixed reward schedule receives stronger treatment only after explicit verification. The ranking and curation workflow continues to evolve.

### 3. Investment & Wealth Management

The Investment Hub is a first-class OWNEX pillar, not an accessory to the earning engine. Its intended scope includes:

- Multi-provider portfolio and account visibility.
- Market monitoring, alerts and financial research.
- Crypto, equities and broader investment analysis.
- Fundamental, technical, macroeconomic and quantitative research.
- Strategy development, backtesting and paper trading.
- Portfolio allocation, performance measurement and risk supervision.
- Trading automation behind explicit connection-level permissions.

The architecture is extensible across exchanges, brokers, market-data services and research tools. A connector appearing in the catalog does not mean that a user account is authenticated or operational.

**Capital safety:** read-only access, monitoring, paper trading and live-order authorization are separate permission levels. Live actions require explicit authorization. OWNEX does not grant itself permission to transfer or withdraw funds.

### 4. Prediction Intelligence

A multi-provider intelligence area researches prediction markets, event probabilities and forecasting quality without depending on a single trading venue. Its provider catalog and research inputs include:

- **Limitless, Predict.fun and Opinion.trade:** alternative prediction-market venues. Availability, account eligibility and permitted capabilities must be verified independently for each provider and jurisdiction before any integration is enabled.
- **Manifold Markets:** play-money forecasting using Mana; useful for probability research and calibration, not as real-money capital or realized profit.
- **Metaculus:** forecasting questions, tournaments and calibration research. API use, licensing and any prize conditions must be checked against the applicable terms.
- **Good Judgment Open:** forecasting practice and benchmark signals, not a real-money execution venue.
- **WagerLab Prediction Market API:** market-data infrastructure for research; it is not treated as a broker or execution layer.
- **OWNEX Forecast Engine:** a native provider-independent layer for probability estimation, model evaluation, calibration, historical analysis and strategy research.

The architecture keeps these capabilities separate:
- Public/read-only market information and historical data.
- Probability estimates, research, model evaluation and calibration.
- Play-money environments and their non-cash balances.
- Provider-specific execution, which remains disabled unless legal/geographic eligibility, provider permissions, risk controls and explicit user authorization are all independently established.

Argentina eligibility is a separate gate, not inferred from API availability or a provider appearing in the catalog. No provider is assumed to support live execution for an Argentine user. Prediction-market data, simulated positions and play-money balances are never automatically treated as investment holdings, withdrawable funds or financial-ledger transactions.

### 5. Security Research & Evidence Pipeline

OWNEX includes security-oriented workflows for authorized research:

- Target and attack-surface organization.
- Reconnaissance and endpoint discovery.
- Hypothesis generation and validation.
- Evidence collection and reproducible proof-of-concept preparation.
- Finding triage, report drafting and quality review.
- Scope, policy and disclosure workflow tracking.
- Learning from confirmed outcomes and rejected findings.

Automation must respect program scope, platform rules and authorization boundaries. Discovery or a technically plausible hypothesis is not proof of a valid, eligible or payable vulnerability.

### 6. AI Runtime and agent orchestration

OWNEX uses a shared AI runtime (OAR) to route tasks to available providers based on capability, health, quota and cost. The architecture supports local and external model providers, fallback behavior, budget controls and observability.

Specialized agents and workflows can support research, coding, analysis, planning, testing, review and operations. Agent execution is bounded by task permissions and human approval gates; the existence of an executor does not imply that every platform action is enabled.

### 7. Mission Control, applications and interfaces

The product direction is a unified control center for:

- Today's recommended actions and priorities.
- Opportunity and work queues.
- Active projects, agents and workflows.
- Earning-opportunity progress and user-declared budgets and investable capital.
- Investment research, portfolios and risk.
- System health, integrations, credentials and approvals.
- A contextual assistant for coordinating work.

The repository contains a Vue-based web frontend, Tauri desktop components and Android/Capacitor-related code. The exact completeness and operational status vary by module; see the project progress and architecture documents rather than assuming every interface or feature is production-ready.

---

## Architecture at a glance

```text
                         OWNEX
                           │
                  Mission Control / UI
                           │
          ┌────────────────┼─────────────────┐
          │                │                 │
   Development & Earn  Investment & Wealth  Prediction
          │                │                 │
   Opportunity Engine   Investment Hub   Market Intelligence
   Source Discovery     Portfolio/Risk    Provider Adapters
   WorkBank             Strategy Lab      Read-only / Paper
   Reward Assurance     Paper Trading     Execution Gates
   Delivery Pipeline    Trading Controls
          │                │                 │
          └────────────────┼─────────────────┘
                           │
                Shared Intelligence Layer
                           │
       AI Runtime · Agents · Scheduler · EventBus
       Memory · Evidence · Permissions · Audit Logs
                           │
              Local Data / External Providers
```

### Main repository areas

| Path | Responsibility |
|---|---|
| `api/` | FastAPI application and HTTP/WebSocket endpoints. |
| `cores/` | Main domain engines, opportunity workflows, AI runtime, connections and shared services. |
| `core/` | Additional and legacy-compatible core modules; consolidation is ongoing. |
| `frontend/` | Main Vue 3 + TypeScript web interface. |
| `frontend-next/` | Newer frontend work and experiments. |
| `desktop/`, `src-tauri/` | Desktop application and Tauri integration. |
| `android/` | Android/Capacitor application code. |
| `.ai/` | Product vision, architecture decisions, current-state notes, progress and operating context. |
| `.agents/` | Agent registry, task board and integration protocol. |
| `docs/` | Technical, operational, API, security and user documentation. |
| `tests/` | Automated tests and integration coverage. |
| `scripts/` | Development, maintenance, validation and operational utilities. |

The repository contains historical and transitional modules. Directory presence alone does not mean a component is active, canonical or integrated. Consult current architecture records and integration decisions before extending a subsystem.

## Technology

The primary stack includes:

- **Backend:** Python 3.11+, FastAPI, Uvicorn, SQLAlchemy and Alembic.
- **Frontend:** Vue 3, TypeScript, Vite and Tailwind CSS.
- **Desktop:** Tauri 2 / Rust and WebView.
- **Mobile:** Android and Capacitor-related components.
- **Data:** SQLite for local workflows and development; additional database integrations are evaluated per deployment.
- **AI:** local model runtimes and pluggable external providers through OAR.
- **Quality:** pytest, Ruff, MyPy and GitHub Actions.

Individual components may use additional technologies. Refer to `pyproject.toml`, `requirements.txt`, `package.json` and component-specific documentation for exact dependencies.

---

## Quick start — development environment

These steps describe the repository development setup, not a production deployment.

### Requirements

- Git
- Python 3.11 or newer
- Node.js and npm
- A supported operating system and a shell

Some desktop or native mobile workflows require additional platform-specific toolchains. See the installation guide before attempting those builds.

### 1. Clone and prepare Python

```bash
git clone https://github.com/AdriDob/OWNEX.git
cd OWNEX

python -m venv .venv

# Linux / macOS
source .venv/bin/activate

# Windows PowerShell
# .venv\Scripts\Activate.ps1

python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 2. Prepare the frontend

```bash
npm install
```

### 3. Configure local environment

Review `.env.example` and the relevant setup guides. Configure only the providers and credentials you intend to use. Do not commit secrets, wallet keys, API tokens, session files or personal financial data.

OWNEX should be explored in a safe local/read-only configuration first. External integrations may require separate credentials, permissions and provider-specific setup.

### 4. Start development services

From the repository root:

```bash
npm run dev
```

The root script starts the backend and frontend development processes. The configured scripts currently use the backend on port `8000`; the frontend development server uses its Vite configuration.

Useful individual commands:

```bash
npm run dev:backend
npm run dev:frontend
npm run build
npm run test:backend
npm run test
npm run lint
```

If a command fails, consult the relevant component guide and the current known-limitations document. Do not assume a successful frontend build proves that backend integrations or external accounts are operational.

### Installation guides

- [Windows Desktop installation](README-INSTALACION.md)
- [API setup](docs/API_SETUP_GUIDE.md)
- [Integration guide](docs/INTEGRATION_GUIDE.md)
- [Troubleshooting](docs/TROUBLESHOOTING.md)

---

## Security, privacy and financial safeguards

OWNEX is designed around local-first operation and explicit authority boundaries.

1. **Local-first data:** sensitive operational data should remain on the user's machine unless a configured integration requires otherwise.
2. **Credential isolation:** never commit API keys, passwords, private keys, recovery phrases, session cookies or personal account exports.
3. **Least privilege:** prefer read-only permissions; grant only the capabilities needed by a workflow.
4. **Human approval:** account registration, identity checks, bounty submissions, external messages, live orders and other consequential actions require the appropriate user authorization.
5. **No unauthorized security testing:** security workflows must remain within explicitly authorized scopes and program rules.
6. **Financial truth:** projections, estimates, paper PnL, pending rewards and internal ledger entries are not external payments.
7. **No automatic fund transfers:** OWNEX's investment permission model excludes withdrawal and fund-transfer capabilities.
8. **Evidence and auditability:** decisions should retain source, timestamp, status and supporting evidence where applicable.

For vulnerability disclosure, see [SECURITY.md](SECURITY.md) and the [Security Model](docs/SECURITY_MODEL.md).

## Project status and documentation

OWNEX is an actively evolving software project. Its repository includes implemented modules, partially integrated systems, experiments, legacy components and planned capabilities. Status labels must be read with their supporting evidence; a roadmap item or architecture proposal is not proof of a working feature.

Recommended starting points:

- [Current project context](.ai/PROJECT_CONTEXT.md)
- [Current architecture](.ai/ARCHITECTURE_CURRENT.md)
- [Progress ledger](.ai/PROGRESS.md)
- [Product vision charter](.ai/OWNEX_VISION_CHARTER.md)
- [Investment Hub charter](.ai/INVESTMENT_HUB_CHARTER.md)
- [Roadmap](.ai/ROADMAP.md)
- [Execution pipeline](.ai/OWNEX_EXECUTION_PIPELINE.md)
- [Documentation index](docs/README.md)
- [Known limitations](docs/KNOWN_LIMITATIONS.md)
- [API reference](docs/API_REFERENCE.md)
- [AI Runtime / OAR](docs/AI_RUNTIME.md)

## Development principles

- **Evidence before claims:** distinguish implemented, tested, integrated and externally verified behavior.
- **One coherent system:** reuse canonical services and contracts; avoid parallel engines that duplicate responsibilities.
- **Local-first and privacy-aware:** external access is explicit and minimized.
- **Human authority:** automation proposes and prepares; consequential actions remain permission-gated.
- **Honest economics:** show uncertainty, effort, fees, acceptance conditions and payout evidence.
- **Safety by default:** read-only and paper modes before live execution.
- **Incremental integration:** preserve existing work, test focused changes and document architectural decisions.

## License

See [LICENSE](LICENSE) for the repository's license terms.
