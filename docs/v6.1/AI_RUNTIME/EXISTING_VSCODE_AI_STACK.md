# Existing VS Code AI Stack Inventory

**Purpose**: Document the AI infrastructure already in use from VS Code and development environment, to avoid duplication and enable reuse for DeepSeek Harness integration.

## 1. Extensions Installed

| Extension | Provider/Model | Protocol | Free/Paid | Notes |
|-----------|---------------|----------|-----------|-------|
| OpenCode Zen | opencode/deepseek-v4-flash-free | OpenAI Chat Completions | Free | Default free model in OWNEX |
| FCC Proxy | fcc/claude-sonnet-4-5 | Anthropic Messages via FCC Proxy | Free (via proxy) | Requires ANTHROPIC_API_KEY or FCC_API_KEY |
| NVIDIA NIM | nvidia_nim/meta/llama-3.1-8b-instruct | OpenAI Chat Completions | Paid (requires API key) | NVIDIA platform |
| GooseAI | gooseai/gpt-neo-1.3b | OpenAI Chat Completions | Paid (requires API key) | NLP-as-a-Service |
| Ollama | ollama/qwen3-coder:8b | Local HTTP API | Free (local) | Local models |
| LM Studio | lmstudio/* | Local HTTP API | Free (local) | Local models |
| Freebuff | freebuff/* | Unknown gateway | Unknown | Needs verification |

## 2. Provider Configurations

### OpenCode Provider (`cores/ai/providers/opencode_provider.py`)
- **Base URL**: `https://api.opencode.ai/v1` (via env `OPENCODE_BASE_URL`)
- **Default Model**: `opencode/deepseek-v4-flash-free`
- **API Key**: `OPENCODE_API_KEY` env var (optional - some models work without)
- **Protocol**: OpenAI Chat Completions (`POST /chat/completions`)
- **Features**: Free models, OpenAI-compatible API, no key required for some models
- **Availability**: Always tries (`is_available` returns True)

### FCC Provider (`cores/ai/providers/fcc_provider.py`)
- **Base URL**: `https://api.fcc-proxy.local/v1` (via env `FCC_API_BASE`)
- **Default Model**: `claude-sonnet-4-5`
- **API Key**: `ANTHROPIC_API_KEY` or `FCC_API_KEY` env vars
- **Protocol**: Anthropic Messages format, OpenAI-compatible endpoint
- **Features**: Claude models via proxy, automatic failover
- **Availability**: Requires API key

### NVIDIA NIM Provider (`cores/ai/providers/nvidia_nim_provider.py`)
- **Base URL**: `https://integrate.api.nvidia.com/v1` (via env `NIM_API_KEY` or `NVIDIA_API_KEY`)
- **Default Model**: `meta/llama-3.1-8b-instruct`
- **API Key**: `NVIDIA_API_KEY` or `NIM_API_KEY` env vars
- **Protocol**: OpenAI Chat Completions
- **Features**: NVIDIA optimized models
- **Availability**: Requires API key

### GooseAI Provider (`cores/ai/providers/gooseai_provider.py`)
- **Base URL**: `https://api.goose.ai/v1` (via env `GOSEAI_API_BASE`)
- **Default Model**: `gooseai/gpt-neo-1.3b`
- **API Key**: `GOSEAI_API_KEY` env var
- **Protocol**: OpenAI Chat Completions
- **Features**: 30% cost of competitors
- **Availability**: Requires API key

### Ollama Provider
- **Base URL**: Local (`http://localhost:11434`)
- **Models**: Local models (qwen3-coder, etc.)
- **Protocol**: Ollama HTTP API
- **Features**: Fully local, no API key needed
- **Availability**: Always available if Ollama service running

## 3. Agent Runtimes

| Runtime | Role | Protocol | Integration |
|---------|------|----------|-------------|
| OpenCode | Engineering agent | OpenAI Chat Completions | Built-in, free models |
| Hermes | Orchestration agent | Custom | V6.1 phase integration |
| Devin | Product execution | Custom | V6.1 Fase 2 execution engine |

## 4. Gateways and Routers

- **SmartRouter** (`cores/ai/runtime/router.py`): Weighted scoring based on health, capabilities, quota, cost
- **ProviderRegistry** (`cores/ai/runtime/registry.py`: Manages provider lifecycle, capability negotiation
- **FailoverEngine** (`cores/ai/runtime/failover.py`): Circuit breaker with threshold + cooldown + recovery
- **QuotaTracker** (`cores/ai/runtime/resilience.py`): Request/min + tokens/day; UNKNOWN → factor 0.85
- **HealthMonitor** (`cores/ai/runtime/health.py`): Provider health tracking and status

## 5. API Endpoints

| Endpoint | Description |
|----------|-------------|
| `GET /oar/status` | Providers, health, costs, cache, learning, resilience |
| `GET /oar/doctor` | Complete diagnostics |
| `POST /oar/chat` | Chat with automatic routing |
| `POST /oar/route` | Routing decision without executing |

## 6. Key Observations

1. **Free tier providers**: OpenCode (default), Ollama (local), FCC (via proxy) are the primary free options
2. **All paid tiers** (CHEP, PREMIUM, ENTERPRISE) require explicit API keys and budget > $0
3. **Default daily budget**: `$0.0` - paid tiers disabled by default
4. **Fallback chain**: Cache → deterministic rules → LOCAL → FREE → FREE fallback → Paid → Degraded mode
5. **No DeepSeek Harness currently integrated**: The harness is not yet installed or connected to the existing infrastructure
6. **Provider protocol uniformity**: All providers use OpenAI Chat Completions format (`POST /chat/completions`), which is the target compatibility for DeepSeek Harness

## 7. Missing Components for Harness Integration

- DeepSeek Harness adapter/plugin for OpenAI-compatible providers
- Harness configuration to route to existing free providers
- Health monitoring integration with OAR's HealthMonitorProtocol
- Routing extension to include DeepSeek Harness as a routing option
- Task queue integration for Harness session management