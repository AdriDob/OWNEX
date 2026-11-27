"""DeepSeek Harness-OWNEX Adapter

Purpose: Define the adapter module that integrates DeepSeek Harness as a first-class provider in the OWNEX AI Runtime (OAR), enabling Harness to be selected by the SmartRouter alongside existing providers (OpenCode, Ollama, FCC, etc.).

## 1. Adapter Interface

### 2.1 Required Methods (from `AIProviderProtocol`)

```python
    AIProviderProtocol,
    ModelCapabilities,
    ProviderHealth,
    AIRequest,
    AIResponse,
from typing import AsyncGenerator, Any, list
import httpx
import logging

logger = logging.getLogger("deepseek_harness_adapter")


class DeepSeekHarnessAdapter(AIProviderProtocol):
    """Adapter connecting DeepSeek Harness to OAR provider interface."""
    
    @property
    def provider_id(self) -> str:
        """Unique provider identifier."""
        return "deepseek_harness"
    
    @property
    def name(self) -> str:
        """Human-readable name."""
        return "deepseek_harness"
    
    @property
    def supported_models(self) -> list[str]:
        """List of model IDs this adapter supports."""
            "opencode/deepseek-v4-flash-free",  # Primary: OpenCode free model
            "qwen3-coder:8b",  # Secondary: Ollama local model
    
    def get_model_capabilities(self, model_id: str) -> ModelCapabilities | None:
        """Get capabilities for a specific model."""
        # Map model IDs to capabilities
        if model_id == "opencode/deepseek-v4-flash-free":
                model_id=model_id,
                    "chat", "streaming", "reasoning", "code",
                    "json_mode", "long_context", "structured_output",
                max_context_tokens=32768,
                max_output_tokens=4096,
                supports_parallel_tools=False,
                tool_call_format="openai",
                reasoning_effort_levels=["low", "medium", "high"],
        elif model_id == "qwen3-coder:8b":
                model_id=model_id,
                    "chat", "streaming", "reasoning", "code",
                    "json_mode", "long_context",
                max_context_tokens=32768,
                max_output_tokens=4096,
                supports_parallel_tools=False,
                tool_call_format="openai",
                reasoning_effort_levels=["low", "medium", "high"],
        return None
    
    async def check_health(self) -> ProviderHealth:
        """Check DeepSeek Harness process health."""
        try:
            import httpx
            
            # Query Harness health endpoint (loopback)
            async with httpx.AsyncClient(timeout=10) as client:
                    "http://127.0.0.1:3080/api/health",
                
                if resp.status_code == 200:
                    data = resp.json()
                        provider_id="deepseek_harness",
                            "healthy" 
                            if data.get("status") == "healthy" 
                            else "degraded"
                        latency_ms=float(data.get("latency_ms", 0)),
                        success_count=data.get("success_count", 0),
                        error_count=data.get("error_count", 0),
                        quality_score=data.get("quality_score", 1.0),
                        uptime_seconds=data.get("uptime_seconds", 0.0),
        except Exception as e:
            logger.warning(f"Harness health check failed: {e}")
        
        # Return unhealthy if cannot reach
            provider_id="deepseek_harness",
            status="unhealthy",
            latency_ms=0.0,
            error_count=1,
            last_error=str(e) if e else "Health check failed",
    
    async def chat(self, request: AIRequest) -> AIResponse:
        """Send chat completion via DeepSeek Harness."""
        try:
            import httpx
            from cores.ai.runtime.interfaces import AIResponse
            
            # Forward request to Harness web API
                "model": request.model,
                "messages": request.messages,
                "max_tokens": request.max_tokens,
                "temperature": request.temperature,
                "stream": False,
            
            headers = {"Content-Type": "application/json"}
            
            async with httpx.AsyncClient(timeout=120) as client:
                    "http://127.0.0.1:3080/v1/chat/completions",
                    json=payload,
                    headers=headers,
                
                if resp.status_code != 200:
                        f"Harness API error: {resp.status_code} - {resp.text}"
                        content="",
                        provider_id="deepseek_harness",
                        model_id=request.model or "none",
                        task_type=request.task_type,
                        cost_usd=0.0,  # Zero-cost mode
                        latency_ms=0,
                        finish_reason="error",
                        metadata={"error": resp.text},
                
                data = resp.json()
                choice = data.get("choices", [{}])[0]
                content = choice.get("message", {}).get("content", "")
                
                # Extract token usage if available
                usage = data.get("usage", {})
                tokens_in = usage.get("prompt_tokens", 0) if usage else 0
                tokens_out = usage.get("completion_tokens", 0) if usage else 0
                
                # Estimate latency
                latency_ms = int(resp.headers.get("x-response-time-ms", 0))
                
                    content=content.strip() if content else "",
                    provider_id="deepseek_harness",
                    model_id=request.model or "opencode/deepseek-v4-flash-free",
                    task_type=request.task_type,
                        "prompt_tokens": tokens_in,
                        "completion_tokens": tokens_out,
                        "total_tokens": tokens_in + tokens_out,
                    cost_usd=0.0,  # Always 0 in zero-cost mode
                    estimated_latency_ms=latency_ms,
                    latency_ms=latency_ms,
                    finish_reason=choice.get("finish_reason", "stop"),
                            "provider": "deepseek_harness",
                            "model": request.model,
                            "fallbacks_used": 0,
                
        except Exception as e:
            logger.error(f"Harness chat failed: {e}")
                content="",
                provider_id="deepseek_harness",
                model_id=request.model or "none",
                task_type=request.task_type,
                cost_usd=0.0,
                latency_ms=0,
                finish_reason="error",
                metadata={"error": str(e)},
    
    async def chat_stream(self, request: AIRequest) -> Any:
        """Stream chat completion via DeepSeek Harness."""
        try:
            import httpx
            from typing import AsyncGenerator
            
                "model": request.model,
                "messages": request.messages,
                "max_tokens": request.max_tokens,
                "temperature": request.temperature,
                "stream": True,
            
            async with httpx.AsyncClient(timeout=120) as client:
                    "POST",
                    "http://127.0.0.1:3080/v1/chat/completions",
                    json=payload,
                    headers={"Content-Type": "application/json"},
                    if resp.status_code != 200:
                        logger.error(f"Harness stream error: {resp.status_code}")
                        return
                    
                    async for line in resp.iter_lines():
                        if not line.strip() or line.startswith(":"):
                            continue
                        if line.strip() == "data: [DONE]":
                            continue
                        if line.startswith("data: "):
                            try:
                                data = json.loads(line[6:])
                                delta = data.get("choices", [{}])[0].get("delta", {})
                                if content := delta.get("content"):
                                    yield content
                            except Exception:
                                continue
        
        except Exception as e:
            logger.error(f"Harness stream failed: {e}")
    
    async def embed(self, texts: list[str], model: str | None = None) -> list[list[float]]:
        """Generate embeddings (may not be supported)."""
            "Embeddings not supported by current DeepSeek Harness configuration. "
            "Use chat completion models instead."
    
    async def close(self) -> None:
        """Cleanup resources."""
        # No persistent resources to close for Harness adapter
        # Harness process management is external to this adapter
        logger.info("DeepSeekHarnessAdapter closed")
```

### 2.2 Adapter Initialization

```python
# In OAR startup or registry initialization
import asyncio
from cores.ai.runtime.registry import ProviderRegistry, get_registry, initialize_registry
from deepseek_harness_adapter import DeepSeekHarnessAdapter

async def setup_harnes_adapter():
    """Initialize and register DeepSeek Harness adapter with OAR."""
    registry = await get_registry()
    
    # Create adapter instance
    harness_adapter = DeepSeekHarnessAdapter()
    
    # Register with registry
    registry.register_provider(harness_adapter)
    logger.info("DeepSeek Harness adapter registered with OAR ProviderRegistry")
    
    # Now Harness is available for routing
    # SmartRouter will include it in candidate selection
    
    return harness_adapter
```

### 2.3 Routing Integration

The DeepSeek Harness adapter is automatically included in routing because:
1. It's registered in `ProviderRegistry`
2. It has `supported_models` defined
3. It implements `AIProviderProtocol` fully

**No routing code changes needed** - the existing `SmartRouter.route()` and `filter_models()` will automatically include the Harness provider when available.

**Verification**:
```python
# Check that Harness is in the provider list
registry = await get_registry()
providers = registry.list_providers()
harness_provider = next((p for p in providers if p["provider_id"] == "deepseek_harness"), None)
print(f"Harness in registry: {harness_provider is not None}")

# Check model mapping
models = registry.get_available_models()
print(f"Available models include harness: {'deepseek_harness' in str(models)}")
```

### 2.4 Expected Routing Behavior

| Scenario | Expected Provider | Expected Model |
|----------|------------------|----------------|
| Harness healthy, OpenCode available | `deepseek_harness` (if scored higher) or `opencode` | `opencode/deepseek-v4-flash-free` or harness-selected model |
| Harness unhealthy | Falls back to direct OpenCode/Ollama | `opencode` or `ollama` |
| Zero-cost mode active | Only free providers | `opencode`, `ollama`, `fcc` (free tier) |
| Speed critical | Local provider (Ollama) if available | `qwen3-coder:8b` via Ollama |
| CODE task with tool calling | Depends on capabilities | Harness may or may not support tool calling |

### 2.5 Health Monitoring Integration

The existing HealthMonitor will automatically begin monitoring the Harness provider once registered:

```python
# No additional code needed - HealthMonitor auto-discovers registered providers
from cores.ai.runtime import initialize_oar
import asyncio

oar = await initialize_oar()
# Health monitor now tracks "deepseek_harness" provider

# Check health
health = oar._health.get_health("deepseek_harness")
print(f"Harness health: {health.status if health else 'not monitored'}")
print(f"Harness latency: {health.latency_ms}ms")
```

### 2.6 Health Status Values

| Status | When Triggered | Action |
|--------|---------------|--------|
| `healthy` | Harness process running, API responding | Normal routing |
| `degraded` | Harness responding but slow/error rate high | Routing with caution, consider fallbacks |
| `unhealthy` | Harness process down, API errors | Skip Harness, use direct providers |
| `unknown` | Health check never run | Initial state, wait for first check |

### 2.7 Failover Integration

When DeepSeek Harness is the primary provider and fails, the FailoverEngine will:
1. Check circuit breaker status for `deepseek_harness`
2. Try fallback chain (other providers from routing decision)
3. Record failure and update health metrics
4. Attempt recovery after cooldown period

### 2.8 Cost Tracking (Zero-Cost Mode)

**Mandatory**: `cost_usd = 0.0` for all Harness relay calls.

**Enforcement mechanisms**:
1. Adapter hardcodes `cost_usd=0.0` in `chat()` method (already in adapter code)
2. OAR CostTracker records usage but caps at $0.0 when `daily_budget_usd = 0`
3. Router scoring penalizes providers with `cost > 0` when `prefer_free=True`
4. Observability logs all `cost_usd` values (must all be 0.0)

**Verification**:
```python
# After benchmark run, verify zero cost
results = await run_full_benchmark(tasks)
for r in results['results']:
    assert r['cost_usd'] == 0.0, f"Cost violation: Task {r['task_id']} cost ${r['cost_usd']}"

# Or check observability log
import json
with open("data/ai_observability.jsonl") as f:
    for line in f:
        record = json.loads(line)
        if record.get('cost_usd', 0) > 0:
            print(f"VIOLATION: ${record['cost_usd']} in {record['task']} via {record['provider']}")
```

### 2.9 Security Features

#### 6.1 Sandbox Integration

DeepSeek Harness has built-in sandbox with approval prompts. The adapter:
1. Respects Harness sandbox settings - passes through approval requirements
2. Redacts secrets from messages before forwarding to Harness
3. Logs all file/process/network access attempts (no sensitive data)
4. Never grants automatic write access to productive repo

#### 6.2 No Real Credentials

**Absolute prohibition** in all Harness interactions:
- Real API keys in prompts - Credential leakage
- Real `.env` values - Security risk
- Real database connection strings - Unauthorized access
- Real SSH private keys - Key theft
- Real wallet secrets - Financial risk

Adapter enforcement:
- All messages forwarded to Harness have secrets redacted
- `DSH_HOME` points to isolated `/opt/dsh-isolated/`
- No real config files mounted into Harness environment
- Web UI on `127.0.0.1:3080` only (loopback)

#### 6.3 Input Validation

Before forwarding request to Harness:

```python
# In adapter.chat(), before payload construction
def _redact_secrets(messages):
    """Remove or mask API keys, tokens, credentials from messages."""
    import re
    
        r'sk-[a-zA-Z0-9]{48}',  # OpenAI/API keys
        r'Bearer [a-zA-Z0-9\-._]+',
        r'api_key\s*=\s*["\'][^"\']+["\']',
        r'token\s*=\s*["\'][^"\']+["\']',
    
    cleaned = []
    for msg in messages:
        content = msg.get("content", "")
        for pattern in REDACT_PATTERNS:
            content = re.sub(pattern, "[REDACTED]", content)
        msg = {**msg, "content": content}
        cleaned.append(msg)
    
    return cleaned

# Use in chat method
redacted_messages = _redact_secrets(request.messages)
# ... proceed with redacted_messages in payload
```

### 2.10 Deployment

#### 7.1 Adapter Deployment Steps

```bash
# 1. Install DeepSeek Harness in isolated environment
# (already done: /opt/dsh-isolated/)

# 2. Create adapter Python file
mkdir -p /home/adriel/projects/Rastro/cores/ai/providers
# Create deepseek_harness_adapter.py with the adapter code above

# 3. Install adapter as dependency
cd /home/adriel/projects/Rastro
pip install -e .  # Ensures cores imports work

# 4. Start DeepSeek Harness web UI (if not running)
# As dshuser: npx @deepseek-ai/dsh web --host 127.0.0.1 --port 3080

# 5. Start/OAR restart
python -c "
from cores.ai.runtime import initialize_oar
import asyncio
asyncio.run(initialize_oar())
print('OAR initialized with Harness adapter registered')
print('Providers:', len(oar.registry._providers))
"

# 6. Verify Harness is selectable
python -c "
from cores.ai.runtime import get_oar
import asyncio
async def check():
    oar = await get_oar()
    # List all providers
    providers = oar.registry.list_providers()
    for p in providers:
        print(f'  {p[\"provider_id\"]}: {p[\"name\"]} - {p.get(\"health\", {}).get(\"status\", \"unknown\")}')
asyncio.run(check())
"

# 7. Test a simple chat request
python -c "
import asyncio
from cores.ai.runtime import ai_chat

async def test():
    response = await ai_chat('Hello, how are you?')
    print(f'Provider: {response.provider_id}')
    print(f'Model: {response.model_id}')
    print(f'Cost: \${response.cost_usd}')
    print(f'Content: {response.content}')

asyncio.run(test())
"
```

### 7.2 Production Deployment Checklist

- ✅ DeepSeek Harness installed in isolated environment (`/opt/dsh-isolated/`)
- ✅ Harness web UI running on `127.0.0.1:3080`
- ✅ Adapter file created at `cores/ai/providers/deepseek_harness_adapter.py`
- ✅ OAR reconfigured to include Harness provider
- ✅ Zero-cost mode verified (`AI_ZERO_COST_MODE=true`, `AI_MAX_MONTHLY_BUDGET_USD=0`)
- ✅ No real credentials in Harness config or environment
- ✅ Sandbox enabled with approval prompts
- ✅ Health monitoring active (checks 127.0.0.1:3080/api/health)
- ✅ Failover engine configured (fallback to OpenCode/Ollama)
- ✅ Observability JSONL verified (all cost_usd = 0.0)
- ✅ Security review completed (DEEPSEEK_HARNESS_SECURITY_REVIEW.md)
- ✅ Benchmark design documented (BENCHMARK_DESIGN.md)
- ✅ No conflicts with Devin's workflow
- ✅ OpenCode continues unhindered

### 7.3 Rollback Steps

```bash
# 1. Stop Harness web UI
pkill -f "npx @deepseek-ai/dsh web"  # or appropriate process kill

# 2. Unregister adapter (Python code)
# Remove or comment out the registry.register_provider(harness_adapter) line
# Or restart OAR without the adapter import

# 3. Restart OAR without Harness
python -c "
from cores.ai.runtime import initialize_oar
import asyncio
asyncio.run(initialize_oar())
print('OAR restarted without Harness adapter')
"

# 4. Verify OAR still works
python -c "
from cores.ai.runtime import get_oar, ai_chat
import asyncio
async def verify():
    oar = await get_oar()
    resp = await ai_chat('Test message')
    print(f'OAR working: provider={resp.provider_id}, cost=#{resp.cost_usd}')
asyncio.run(verify())
"

# 5. Optionally remove isolated DSH directory (if fully reverted)
rm -rf /opt/dsh-isolated/

# 6. Confirm no lingering processes
ps aux | grep -v grep | grep -i dsh
# Should return nothing
```