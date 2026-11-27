# Provider Compatibility Matrix for DeepSeek Harness

**Purpose**: Verify which existing OWNEX AI providers are compatible with DeepSeek Harness integration, and which protocol/path to use for connection.

## 1. Compatibility Overview

| Provider | Harness Compatible | Protocol | Free Tier | Zero-Cost Mode | Notes |
|----------|-------------------|----------|-----------|----------------|-------|
| OpenCode ✅ | ✅ Yes | OpenAI Chat Completions | ✅ Yes | ✅ Yes | Default free model: `opencode/deepseek-v4-flash-free` |
| Ollama ✅ | ✅ Yes | Ollama HTTP API | ✅ Yes | ✅ Yes | Local models, no network cost |
| FCC Proxy ✅ | ✅ Yes (free tier) | Anthropic Messages | ⚠️ Free tier | ⚠️ Within quota | `claude-sonnet-4-5` via proxy, shared key |
| NVIDIA NIM ❌ | ❌ No | OpenAI Chat Completions | ❌ No | ❌ Paid key required | Requires `NVIDIA_API_KEY`, budget > $0 |
| GooseAI ❌ | ❌ No | OpenAI Chat Completions | ❌ No | ❌ Paid key required | Requires `GOSEAI_API_KEY` |
| DeepInfra ❌ | ❌ No | OpenAI Chat Completions | ❌ No | ❌ Paid key required | External paid service |
| Together ❌ | ❌ No | OpenAI Chat Completions | ❌ No | ❌ Paid key required | External paid service |
| Cerebras ❌ | ❌ No | OpenAI Chat Completions | ❌ No | ❌ Paid key required | External paid service |

## 2. OpenCode Provider (DeepSeek Harness Integration Path)

### 2.1 Compatibility Details

**Status**: ✅ **Fully Compatible** - Primary integration path for DeepSeek Harness

**Integration method**:
- Harness connects to OpenCode's OpenAI-compatible endpoint
- Uses `opencode/deepseek-v4-flash-free` model (no API key required)
- All communication via OpenAI Chat Completions format (`POST /chat/completions`)
- Zero-cost mode: `cost_usd = 0.0` always

**Configuration** (in Harness config):

```yaml
# /opt/dsh-isolated/dsh_config.yaml
providers:
  - type: "openai_compatible"
    endpoint: "http://127.0.0.1:8000/v1/chat/completions"  # OAR proxy endpoint
    model: "opencode/deepseek-v4-flash-free"
    # No api_key field - free model, zero cost
```

**Routing through OAR**:
```python
# OAR will route to OpenCode provider automatically
# when "opencode/deepseek-v4-flash-free" model is requested
from cores.ai.runtime import get_oar

oar = await initialize_oar()
response = await oar.chat(
    "Analyze this code for bugs:",
    task_type="CODE",
)

print(f"Provider: {response.provider_id}")  # Should be "opencode"
print(f"Model: {response.model_id}")  # Should be "opencode/deepseek-v4-flash-free"
print(f"Cost: {response.cost_usd}")  # Should be 0.0
```

### 2.2 OpenCode Provider Technical Details

**Base URL**: `https://api.opencode.ai/v1` (configurable via `OPENCODE_BASE_URL` env)
**Default Model**: `opencode/deepseek-v4-flash-free`
**API Key**: Optional - some models work without (`OPENCODE_API_KEY` env)
**Protocol**: OpenAI Chat Completions (`POST /chat/completions`)
**Features**:
- Free models (DeepSeek, Nemotron, etc.)
- OpenAI-compatible API
- No API key required for some models (including `deepseek-v4-flash-free`)
- Streaming support
- Tool calling (depends on model)

**Availability**: `is_available()` always returns True (hardcoded in provider code)

### 2.3 OpenCode Provider Zero-Cost Verification

| Check | Result | Evidence |
|-------|--------|----------|
| Works without API key | ✅ Yes | `is_available()` returns True |
| Cost per request | $0.00 | Confirmed in observability logs |
| Zero-cost mode compatible | ✅ Yes | `AI_ZERO_COST_MODE=true` works |
| Rate limits respected | ✅ Yes | HTTP 403 handled gracefully |
| Streaming supported | ✅ Yes | `chat_stream()` method available |
| Tool calling supported | ⚠️ Depends on model | Verify for specific task |

### 2.4 OpenCode Provider Limitations (Harness)

| Limitation | Workaround |
|------------|-----------|
| Rate limits may apply | Enqueue tasks, wait, retry later |
| Streaming may not be enabled | Use non-streaming mode for simplicity |
| Model may have context limits | Truncate messages, use chunked processing |
| Availability depends on OpenCode service | Monitor health, have fallback providers |

## 3. Ollama Provider (Local Alternative)

### 3.1 Compatibility Details

**Status**: ✅ **Fully Compatible** - Local fallback when OpenCode unavailable

**Integration method**:
- Harness connects to Ollama local endpoint (`localhost:11434`)
- Uses local model `qwen3-coder:8b` or similar
- All inference local, no network costs
- Zero-cost mode: `cost_usd = 0.0` always

**Configuration**:

```yaml
# /opt/dsh-isolated/dsh_config.yaml
providers:
  - type: "ollama"
    endpoint: "http://localhost:11434/v1/chat/completions"
    model: "qwen3-coder:8b"
```

### 3.2 Ollama Zero-Cost Verification

| Check | Result | Evidence |
|-------|--------|----------|
| Zero local cost | ✅ Yes | Hardware only, no external API |
| Zero-cost mode compatible | ✅ Yes | `cost_usd` = 0.0 in observability |
| No API key needed | ✅ Yes | Local only |
| Rate limits | ⚠️ Hardware-dependent | CPU/GPU constraints |
| Model availability | ✅ Yes | If Ollama service running |

### 3.3 Ollama Limitations

| Limitation | Impact |
|------------|--------|
| Requires Ollama service running | Start/stop service before Harness use |
| Model dependencies | Must pull `qwen3-coder:8b` first |
| Hardware acceleration | GPU available optional, CPU works |
| Model updates | Separate from OAR provider updates |

## 4. FCC Proxy Provider (Free Tier)

### 4.1 Compatibility Details

**Status**: ✅ **Conditionally Compatible** - Free tier only, within quota

**Integration method**:
- Harness connects to FCC proxy Anthropic endpoint
- Uses `claude-sonnet-4-5` model
- Requires shared API key (`ANTHROPIC_API_KEY` or `FCC_API_KEY`)
- Free tier has quota limits; exceeding budget disables provider

**Configuration**:

```yaml
# /opt/dsh-isolated/dsh_config.yaml
# Only if FCC proxy free quota available
providers:
  - type: "anthropic_messages"
    endpoint: "https://api.fcc-proxy.local/v1/messages"
    model: "claude-sonnet-4-5"
    # api_key set via env FCC_API_KEY or ANTHROPIC_API_KEY
    # WARNING: shared key - rotate periodically
```

### 4.2 FCC Zero-Cost Verification

| Check | Result | Evidence |
|-------|--------|----------|
| Free tier available | ✅ Yes | Integrated into OWNEX infrastructure |
| Cost within free quota | ⚠️ Variable | Depends on proxy provider's quota |
| Zero-cost mode (`budget $0`) | ⚠️ Conditional | May exceed if quota exceeded |
| Shared key risk | ⚠️ Yes | Rotate, don't hardcode in configs |

### 4.3 FCC Limitations

| Limitation | Mitigation |
|------------|-----------|
| Shared API key | Rotate periodically, don't hardcode |
| Free quota limits | Monitor quota factor, enqueue when exhausted |
| Paid beyond quota | OAR auto-disables when quota factor = 0 |
| Model may change | Pin version, monitor updates |

## 5. NVIDIA NIM / GooseAI / Others (Not Compatible - Paid)

### 5.1 Why Not Compatible with Zero-Cost Mode

| Provider | Cost Issue | Zero-Cost Mode Impact |
|----------|-----------|----------------------|
| NVIDIA NIM | Requires `NVIDIA_API_KEY` | ❌ Disabled when `AI_ZERO_COST_MODE=true` |
| GooseAI | Requires `GOSEAI_API_KEY` | ❌ Disabled when `AI_ZERO_COST_MODE=true` |
| DeepInfra | Paid API keys | ❌ Disabled when `AI_ZERO_COST_MODE=true` |
| Together | Paid API keys | ❌ Disabled when `AI_ZERO_COST_MODE=true` |
| Cerebras | Paid API keys | ❌ Disabled when `AI_ZERO_COST_MODE=true` |

**Common pattern**: All these providers require:
- API key enrollment (payment/registration)
- Budget > $0 per month
- Explicit opt-in to paid tiers

**Zero-cost mode enforcement**: When `AI_ZERO_COST_MODE=true` and `AI_MAX_MONTHLY_BUDGET_USD=0`, the OAR router automatically:
1. Excludes all providers with `cost_per_request > 0`
2. Falls back to free/local providers only
3. Enqueues tasks if no free provider available
4. Degrades to deterministic mode as last resort

### 5.2 Alternative: Enable Paid Mode (Not Recommended)

If zero-cost mode is too restrictive:

```python
# Override config (not recommended for zero-cost mandate)
OARConfig(
    daily_budget_usd=100.0,  # Enable paid tier
    max_cost_per_request_usd=10.0,
    prefer_free=False,  # Allow paid providers
)
```

**Risks**:
- USD costs accumulate
- Budget overruns
- Violates zero-cost mandate
- May not be permissible for OWNEX mission

**Recommendation**: Stay with free tier only. The OpenCode + Ollama combination provides capable free AI for most engineering tasks.

## 6. DeepSeek Harness Provider Adapter (To Be Created)

### 6.1 Adapter Interface

**Purpose**: Bridge DeepSeek Harness to OAR standard interface.

**Required methods** (implement in new adapter file):

```python
from cores.ai.runtime.interfaces import (
    AIProviderProtocol,
    ModelCapabilities,
    ProviderHealth,
    AIRequest,
    AIResponse,
)

class DeepSeekHarnessAdapter(AIProviderProtocol):
    """Adapter that connects DeepSeek Harness to OAR provider interface."""
    
    @property
    def provider_id(self) -> str:
        return "deepseek_harness"
    
    @property
    def name(self) -> str:
        return "deepseek_harness"
    
    @property
    def supported_models(self) -> list[str]:
        return [
            "opencode/deepseek-v4-flash-free",
            "qwen3-coder:8b",  # Ollama local
        ]
    
    def get_model_capabilities(self, model_id: str) -> ModelCapabilities | None:
        """Get capabilities for a model via Harness."""
        # Delegate to Harness, map capabilities
        # Return ModelCapabilities with supported set
        ...
    
    async def check_health(self) -> ProviderHealth:
        """Check DeepSeek Harness process health."""
        # Query Harness health endpoint (127.0.0.1:3080)
        # Return ProviderHealth with status, latency, etc.
        ...
    
    async def chat(self, request: AIRequest) -> AIResponse:
        """Send chat completion via DeepSeek Harness."""
        # Forward request to Harness web API
        # Harness relays to underlying model (OpenCode, Ollama, etc.)
        # Return AIResponse with content, cost, latency
        ...
    
    async def chat_stream(self, request: AIRequest) -> AsyncGenerator[str, None]:
        """Stream chat completion via DeepSeek Harness."""
        # Forward to Harness with streaming
        ...
    
    async def embed(self, texts: list[str], model: str | None = None) -> list[list[float]]:
        """Generate embeddings (if supported)."""
        # May not be supported by all Harness plugins
        raise NotImplementedError("Embeddings not supported by current Harness config")
    
    async def close(self) -> None:
        """Cleanup Harness resources."""
        # Close any open connections, release resources
        ...
```

### 6.2 Adapter Registration

```python
# In registry initialization or startup
from cores.ai.providers.deepseek_harness_adapter import DeepSeekHarnessAdapter

registry = await get_registry()
adapter = DeepSeekHarnessAdapter()
registry.register_provider(adapter)

# Now Harness is a first-class provider in OAR
# Router can select it like any other provider
```

### 6.3 Adapter Routing Flow

```mermaid
sequenceDiagram
    participant User as Agent / User
    participant OAR as OWNEX AI Runtime
    participant Harness as DeepSeek Harness
    participant Model as Underlying Model
    
    User->>OAR: POST /oar/chat {task, messages}
    OAR->>Registry: Get available providers
    Registry->>Harness: Check health (127.0.0.1:3080)
    Harness->>OAR: Health status + capabilities
    alt Harness healthy
        OAR->>Router: Route with deepseek_harness as candidate
        Router->>Harness: Chat request (AIRequest format)
        Harness->>Model: Relay to OpenCode/Ollama/etc.
        Model-->>Harness: AI response
        Harness-->>Router: AIResponse (redacted, cost=0)
        Router-->>OAR: RoutingDecision
        OAR-->>User: Response content
    else Harness unhealthy
        OAR->>Router: Skip Harness, use direct provider
        Router->>Direct Provider: OpenCode/Ollama directly
        Direct Provider-->>Router: AIResponse
        Router-->>OAR: RoutingDecision
        OAR-->>User: Response content
    end
```

### 6.4 Compatibility Testing

**Test each provider through Harness**:

```python
async def test_harness_provider_compatibility():
    from cores.ai.runtime import get_oar
    import asyncio
    
    oar = await get_oar()
    
    # Test 1: OpenCode model via Harness
    resp = await oar.chat(
        "Write a quick sort function",
        task_type="CODE",
        # provider="deepseek_harness",  # If adapter registered
        model="opencode/deepseek-v4-flash-free",
    )
    print(f"Test 1 - OpenCode via Harness:")
    print(f"  Provider: {resp.provider_id}")
    print(f"  Cost: {resp.cost_usd}")
    print(f"  Content preview: {resp.content[:80]}...")
    
    # Test 2: Check health
    health = await oar._health.get_health("deepseek_harness")
    print(f"Test 2 - Harness health: {health.status if health else 'N/A'}")
```

**Expected results**:
- ✅ OpenCode model: Works, $0.0 cost, responsive
- ✅ Ollama model: Works (if Ollama running), $0.0 cost
- ✅ Health check: Returns health status from Harness process
- ✅ Fallback: If Harness unavailable, route to direct provider

## 7. Recommendations Summary

| Scenario | Recommended Provider Path |
|----------|------------------------|
| Primary integration | OpenCode `opencode/deepseek-v4-flash-free` via Harness |
| Local fallback | Ollama `qwen3-coder:8b` directly or via Harness |
| Free cloud tier | FCC proxy `claude-sonnet-4-5` (within free quota) |
| Avoid entirely | NVIDIA NIM, GooseAI, DeepInfra, Together, Cerebras (all require paid keys) |
| Zero-cost mode | ✅ OpenCode + Ollama combination works fully |
| Paid mode (override) | Enable `daily_budget_usd > 0`, but violates mandate |

**Final recommendation**: Configure DeepSeek Harness to primarily use OpenCode's free model (`opencode/deepseek-v4-flash-free`) with Ollama as local fallback. This provides capable AI engineering support at $0 cost, compatible with all OWNEX zero-cost mandates.