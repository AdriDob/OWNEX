# AI Runtime Architecture for DeepSeek Harness Integration

**Purpose**: Define the architecture that will integrate DeepSeek Harness into the OWNEX AI Runtime Hub, enabling shared zero-cost AI operations across multiple agents.

## 1. High-Level Architecture Diagram

```mermaid
graph TD
    %% OWNEX AI Runtime Hub
    subgraph OAR[OWNEX AI Runtime (OAR)]
        direction LR
        Registry[Provider Registry]
        Router[SmartRouter]
        Health[Health Monitor]
        Cost[Cost Tracker]
        Failover[Failover Engine]
        Cache[Semantic Cache]
        Learning[Learning Engine]
        Queue[Task Queue]
    end

    %% DeepSeek Harness
    subgraph DSH[DeepSeek Harness]
        direction LR
        HarnessCore[Harness Core]
        HarnessUI[Web UI (loopback)]
        Plugins[Plugin System]
        Adapters[Provider Adapters]
    end

    %% AI Providers
    subgraph Providers[AI Providers]
        direction LR
        Ollama[Ollama \/ Local Models]
        OpenCode[OpenCode \/ Free Models]
        FCC[FCC Proxy \/ Claude]
        Custom[Custom Adapters]
    end

    %% OWNEX Components
    subgraph Ownex[OWNEX Ecosystem]
        direction LR
        AgentBus[EventBus / AgentBus]
        Scheduler[Scheduler]
        Recovery[RecoveryEngine]
    end

    %% Connections
    OAR -->|routing decisions| Router
    Registry -->|provider management| Router
    Health -->|health checks| Registry
    Cost -->|budget enforcement| Router
    Failover -->|circuit breakers| Router
    Cache -->|response caching| Router
    Learning -->|preference updates| Router
    Queue -->|task submissions| Router

    DSH -->|Harness core integration| OAR
    DSH -->|plugin system| Providers
    DSH -->|web UI loopback| OAR (via /oar/route)

    Providers -->|model inference| DSH
    Providers -->|health updates| Health

    Ownex -->|task distribution| OAR
    Ownex -->|session management| DSH
    Ownex -->|workflow coordination| OAR
```

## 2. Component Details

### 2.1 Provider Registry (Extended for Harness)

**Purpose**: Manage DeepSeek Harness plugins alongside existing OAR providers.

**Changes needed**:
- Register Harness plugins as first-class providers
- Map Harness model IDs to OAR provider IDs
- Enable capability negotiation for Harness-supported models
- Track Harness health separate from direct OAR providers

**Interface additions**:
```python
# In registry.py - extend register_factory
"deepseek_harness": lambda: create_deepseek_harness_adapter(),

# In routing - include Harness candidates
candidates = self._registry.filter_models(context)
# Add Harness-specific filtering
```

### 2.2 SmartRouter (Extended)

**Purpose**: Route tasks to DeepSeek Harness when appropriate, alongside existing provider routing.

**New scoring factors**:
- Harness plugin compatibility score
- Harness session health
- Task queue priority from Harness
- Agent runtime provenance (OpenCode vs Harness vs Devin)

**Modified `_score_candidate`**:
- Add Harness-specific scoring dimensions
- Prefer Harness for tasks that benefit from its session management
- Fall back to direct provider calls when Harness not needed

### 2.3 Health Monitor (Extended)

**Purpose**: Monitor DeepSeek Harness process health, not just API provider health.

**New metrics**:
- Harness process status (running/stopped/error)
- Plugin load success/failure
- Session active count
- Task completion rate via Harness
- Tool execution success rate

**Interface**:
```python
# Monitor Harness process
health = await harness_monitor.get_health("deepseek_harness")
# Include in overall health snapshot
```

### 2.4 Failover Engine (Extended)

**Purpose**: Handle Harness plugin failures with graceful degradation.

**New fallback behaviors**:
- If Harness plugin fails, route to direct provider
- If direct provider fails, use Harness as fallback
- Circuit breaker for Harness plugins
- Cooldown and recovery tracking

### 2.5 Task Queue Integration

**Purpose**: Enable Harness to submit and manage tasks within OAR framework.

**Queue items**:
- Harness session IDs
- Plugin execution state
- Tool invocation results
- File editing operations
- Multi-step task progress

**Integration points**:
- OAR `ask()` and `chat()` can delegate to Harness
- Harness can enqueue multi-step tasks
- Results from Harness flow back through OAR observability

### 2.6 DeepSeek Harness Adapter

**Purpose**: Bridge between Harness and OAR standard interfaces.

**Required adapter methods**:
- `provider_id()` → `"deepseek_harness"`
- `name()` → `"deepseek_harness"`
- `supported_models()` → list of Harness-supported model IDs
- `get_model_capabilities(model_id)` → ModelCapabilities
- `check_health()` → ProviderHealth (checks Harness process)
- `chat(request: AIRequest)` → AIResponse (relays to Harness)
- `chat_stream(request: AIRequest)` → AsyncGenerator (relays to Harness)
- `embed(texts, model)` → list[list[float]] (if supported)
- `close()` → cleanup Harness resources

**Adapter lifecycle**:
1. Initialize Harness in isolated environment
2. Load plugins (OpenAI-compatible, Anthropic, Gemini)
3. Register with OAR ProviderRegistry
4. Begin accepting routing requests
5. Health monitoring starts automatically
6. On shutdown, cleanly close Harness and release resources

## 3. Routing Flow with Harness

```mermaid
sequenceDiagram
    participant User as User / Agent
    participant OAR as OWNEX AI Runtime
    participant Harness as DeepSeek Harness
    participant Provider as AI Provider

    User->>OAR: POST /oar/chat {task, messages}
    OAR->>Registry: Get available providers
    Registry->>Harness: Check if Harness available
    Harness->>OAR: Health status + capabilities
    alt Harness healthy
        OAR->>Router: Route with Harness as candidate
        Router->>Harness: Chat completion request
        Harness->>Provider: Relay to underlying model (OpenAI etc.)
        Provider-->>Harness: Response
        Harness-->>Router: AIResponse
        Router-->>OAR: RoutingDecision
        OAR-->>User: Response content
    else Harness unhealthy
        OAR->>Router: Skip Harness, use direct provider
        Router->>Provider: Direct chat completion
        Provider-->>Router: AIResponse
        Router-->>OAR: RoutingDecision
        OAR-->>User: Response content
    end
```

## 4. Fallback Chain (Extended with Harness)

```
1. Cache (TTL 3600s)
2. Deterministic rules (no LLM)
3. LOCAL provider healthy (Ollama, LMStudio)
4. FREE provider healthy (OpenCode, FCC)
5. **DeepSeek Harness** (if healthy and free)
6. FREE fallback (next free provider in chain)
7. Paid (only if explicitly enabled)
8. Degraded mode (rules without LLM)
```

**Note**: Harness is positioned at #5, after direct FREE providers but before FREE fallback. This ensures:
- Direct provider calls are tried first (lower latency, no intermediary)
- Harness is used when its session management or plugin features are needed
- Fallback to other free providers if Harness unavailable

## 5. Cost Tracking (Zero-Cost Mode)

**Configuration**:
```python
OARConfig(
    daily_budget_usd=0.0,  # $0 default
    prefer_free=True,
    prefer_local=True,
    max_cost_per_request_usd=0.10,  # Will be overridden to 0 in zero-cost mode
)
```

**Enforcement**:
- All Harness relay calls must have `cost_usd = 0.0`
- If underlying provider has cost, Harness must zero it out
- Monitor `data/ai_observability.jsonl` for any `cost_usd > 0` entries
- Alert if zero-cost mode is violated

**Observability records**:
```json
{"timestamp":"...","task":"CODE","provider":"deepseek_harness","model":"opencode/deepseek-v4-flash-free","success":true,"latency_ms":420,"tokens_in":120,"tokens_out":350,"cost_usd":0.0}
```

## 6. Security Considerations

**Isolation requirements** (from DeepSeek Harness documentation):
- ✅ Install in isolated environment (VM or container)
- ✅ No access to `~/.ownex`, `~/.orion`, real `.env` files
- ✅ No admin privileges
- ✅ Network limited to required providers only
- ✅ Web UI on loopback only (`127.0.0.1:3080`)
- ✅ Sandbox with sanitized code and fixtures only
- ✅ No real credentials or stores exposed

**Harnes-adapter security**:
- Validate all input before forwarding to Harness
- Redact secrets from messages sent to Harness
- Never expose real API keys through Harness interface
- Log all Harness interactions for audit
- Circuit breaker if Harness behaves unexpectedly

## 7. Deployment Phases

### Phase 1: Isolated Installation (Current)
- Install DeepSeek Harness in separate VM/containers
- Configure loopback-only web UI
- Connect to one free model (OpenCode deepseek-v4-flash-free)
- Verify no secrets exposed
- Document installation procedure and rollback

### Phase 2: OAR Integration
- Create DeepSeek Harness adapter for OAR
- Extend ProviderRegistry to include Harness
- Extend SmartRouter to include Harness in routing
- Extend HealthMonitor to track Harness health
- Test task routing through Harness

### Phase 3: Multi-Provider Harness
- Configure Harness with multiple free providers
- Implement provider fallback within Harness
- Load balancing across free models
- Task distribution optimization

### Phase 4: Full OWNEX Integration
- Harness as first-class OAR citizen
- Agent runtime selection (OpenCode vs Harness vs Devin)
- Cross-agent task sharing via Harness sessions
- 24/7 service monitoring and recovery