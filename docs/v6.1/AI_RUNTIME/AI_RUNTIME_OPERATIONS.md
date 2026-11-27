# AI Runtime Operations — DeepSeek Harness Integration Guide

**Purpose**: Operational guide for running DeepSeek Harness within the OWNEX AI Runtime (OAR) ecosystem, covering startup, monitoring, task execution, and teardown.

## 1. Startup Procedure

### 1.1 Prerequisites

- ✅ DeepSeek Harness installed (`pip install deepseek-harness==0.3.0`)
- ✅ OAR configured with zero-cost mode (`AI_ZERO_COST_MODE=true`)
- ✅ Isolated environment prepared (`/opt/dsh-isolated/` or `/tmp/dsh-test/`)
- ✅ Web UI configuration: loopback only (`127.0.0.1:3080`)
- ✅ No real API keys in environment

### 1.2 Start DeepSeek Harness Web UI

```bash
# Method 1: Using npx (recommended per DSH docs)
npx @deepseek-ai/dsh web \
  --host 127.0.0.1 \
  --port 3080 \
  --config /opt/dsh-isolated/dsh_config.yaml

# Method 2: If using pip-installed package (limited CLI)
# The pip package is a Python client library, not the full Harness
# Use npx method above for web UI capabilities

# Verification
curl -s http://127.0.0.1:3080/api/health
# Expected: {"status":"healthy","version":"0.3.0"}

# External access should fail (firewall or connection refused)
curl -s http://192.168.1.1:3080/api/health  # Should timeout
```

### 1.3 Start OAR with Harness Integration

```python
# Python code to start OAR with Harness adapter
from cores.ai.runtime import initialize_oar
import asyncio

async def start_oar_with_harness():
    # This will automatically pick up the Harness adapter
    # since it's registered in the ProviderRegistry
    oar = await initialize_oar()
    print(f"OAR initialized with {len(oar.registry._providers)} providers")
    print(f"Harness registered: {'deepseek_harness' in str(oar.registry._providers)}")
    return oar

# Run
oar = asyncio.run(start_oar_with_harness())
```

### 1.4 Verify Integration

```python
# Verify Harness is available for routing
import asyncio
from cores.ai.runtime import get_oar

async def verify():
    oar = await get_oar()
    
    # Check Harness in provider list
    providers = oar.registry.list_providers()
    harness_ids = [p['provider_id'] for p in providers]
    
    print(f"Harness in registry: {'deepseek_harness' in harness_ids}")
    
    # Check model capabilities
    caps = oar.registry.get_model_capabilities("opencode/deepseek-v4-flash-free")
    print(f"OpenCode capabilities available: {caps is not None}")
    
    # Simple chat test
    resp = await oar.chat("Test message")
    print(f"Chat works: provider={resp.provider_id}, cost=#{resp.cost_usd}")
    
    # Health check
    health = oar._health.get_health("deepseek_harness")
    print(f"Harness health: {health.status.value if health else 'N/A'}")

asyncio.run(verify())
```

## 2. Task Execution

### 2.1 Standard Chat Request

```python
from cores.ai.runtime import ai_chat

response = await ai_chat(
    "Analyze this code for security issues:",
    task_type="CODE",
)

print(f"Provider: {response.provider_id}")
print(f"Model: {response.model_id}")
print(f"Cost: ${response.cost_usd}")
print(f"Content: {response.content[:200]}...")
print(f"Latency: {response.latency_ms}ms")
```

### 2.2 With explicit provider selection

```python
response = await oar.chat(
    "Write a quicksort function in Python:",
    task_type="CODE",
    # provider="deepseek_harness",  # Uncomment if Harness is primary
    model="opencode/deepseek-v4-flash-free",
)
```

### 2.3 Zero-Cost Enforcement

**Mandatory check** after each request:

```python
assert response.cost_usd == 0.0, \
    f"Zero-cost violation: Task cost ${response.cost_usd} > 0!"

# Or batch verify
def verify_zero_cost(responses):
    for r in responses:
        assert r.cost_usd == 0.0, f"Task {r.provider_id} cost ${r.cost_usd}"
    return True
```

### 2.3 Fallback Behavior

If DeepSeek Harness is unavailable or unhealthy:

```python
# OAR automatically falls back to other providers
# No additional code needed - failover engine handles it

# Manual fallback check
def fallback_if_needed(response):
    if not response.content:
        # Harness failed, try direct OpenCode
        return await oar.chat("alternative request", task_type="CODE")
    return response
```

## 3. Health Monitoring

### 3.1 Check Harness Health

```python
health = oar._health.get_health("deepseek_harness")
if health:
    print(f"Status: {health.status.value}")
    print(f"Latency: {health.latency_ms}ms")
    print(f"Errors: {health.error_count}")
    print(f"Success count: {health.success_count}")
    print(f"Quality score: {health.quality_score:.2f}")
else:
    print("Harness not yet monitored (starting up)")
```

### 3.2 Full Health Snapshot

```python
status = oar.status()
print(f"Overall: {status['overall']}")
print(f"Healthy providers: {len(status['health'])}")
print(f"Cost budget: {status['cost_budget']}")

# Check specific provider health
for pid, h in status['health'].items():
    if 'harness' in pid.lower() or 'deepseek' in pid.lower():
        print(f"Harness ({pid}): {h.status.value}")
```

### 3.3 Alert Conditions

Monitor for these conditions:

| Condition | Threshold | Action |
|-----------|-----------|--------|
| Harness process down | `health.status == "unhealthy"` | Skip Harness, use fallbacks |
| Latency degradation | `latency_ms > 5000` | Investigate, consider disabling |
| Cost violation | `cost_usd > 0.0` | Immediate investigation, enable zero-cost mode |
| Circuit breaker open | `failover.is_circuit_open("deepseek_harness")` | Provider temporarily disabled |
| No health check response | Health check timeout (>10s) | Restart Harness, check configuration |

## 4. Task Routing Examples

### 3.1 Code Generation Task

```python
# Route code generation through OAR (may use Harness or direct OpenCode)
response = await oar.code(
    "Implement a binary search algorithm in Python:",
    task_type="CODE",
)

print(f"Provider: {response.provider_id}")
print(f"Model: {response.model_id}")
print(f"Cost: ${response.cost_usd:.4f}")
print(f"Code:\n{response.content}")
```

### 3.2 Analysis Task

```python
# Analyze repository structure
response = await oar.ask(
    "Summarize the OWNEX repository architecture and identify critical risk areas:",
    task_type="ANALYSIS",
)

print(f"Provider: {response.provider_id}")
print(f"Cost: ${response.cost_usd}")
print(f"Analysis: {response.content[:300]}...")
```

### 3.3 Research Task (long context)

```python
# Research task requiring long context
response = await oar.chat(
    "Research and provide a comprehensive analysis of AI risk frameworks "
    "across NIST, ISO, and CISA, comparing their approaches to vulnerability management.",
    task_type="RESEARCH",
    max_tokens=8000,
)

print(f"Provider: {response.provider_id}")
print(f"Cost: ${response.cost_usd}")
print(f"Research summary: {response.content[:500]}...")
```

## 5. Zero-Cost Mode Operations

### 5.1 Budget Enforcement

```python
from cores.ai.runtime import get_config

config = get_config()
print(f"Daily budget: ${config.daily_budget_usd}")
print(f"Prefer free: {config.prefer_free}")
print(f"Prefer local: {config.prefer_local}")
print(f"Max cost per request: ${config.max_cost_per_request_usd}")

# All checks should pass with zero-cost mode
assert config.daily_budget_usd == 0.0
assert config.prefer_free == True
assert config.prefer_local == True
```

### 5.2 Cost Tracking

All OAR cost tracking is automated:

```python
# The observability sink records all requests
# Check in data/ai_observability.jsonl

import json
with open("data/ai_observability.jsonl") as f:
    for line in f:
        record = json.loads(line)
        # Verify all entries have cost_usd = 0.0
        assert record.get('cost_usd', 0) == 0.0, \
            f"Cost violation in: {record}"
    
    print(f"Verified {sum(1 for _ in open('data/ai_observability.jsonl'))} entries at $0.0 cost")
```

### 5.3 Budget Exhaustion Handling

When `daily_budget_usd = 0.0` (the default):

1. **No provider has unlimited quota** - each has its own limits
2. **OAR tracks quota factors** - providers with exhausted quotas get factor 0.0
3. **Router excludes exhausted providers** - automatic fallback to next available
4. **Tasks enqueued if no free capacity** - rather than using paid providers
5. **Degraded mode as last resort** - deterministic rules without LLM

**Never override** `daily_budget_usd` to a positive value to "fix" exhaustion - this violates the zero-cost mandate.

## 6. Shutdown / Teardown

### 6.1 Stop DeepSeek Harness Web UI

```bash
# Method 1: Kill the process
pkill -f "npx @deepseek-ai/dsh web"
# Or find and kill by PID:
ps aux | grep dsh
kill -9 <PID>

# Method 2: If using systemd (if configured)
sudo systemctl stop dsh

# Verify stopped
ps aux | grep -v grep | grep dsh
# Should return nothing
```

### 6.2 Stop OAR Gracefully

```python
from cores.ai.runtime import get_oar

async def stop_oar():
    oar = await get_oar()
    await oar.shutdown()
    print("OAR shutdown complete")

# Or using asyncio
import asyncio
asyncio.run(stop_oar())
```

### 6.3 Cleanup Isolated Environment

```bash
# Remove temporary DSH directory (optional, preserves data if needed)
rm -rf /tmp/dsh-test/

# Or keep isolated environment for future use
# /opt/dsh-isolated/ can be reused for future DSH installations
```

### 6.4 Verify Clean State

```bash
# Check no DSH processes remain
ps aux | grep -v grep | grep -i dsh
# Should return nothing

# Check OAR still works without Harness
python -c "
from cores.ai.runtime import initialize_oar, ai_chat
import asyncio
async def verify():
    oar = await initialize_oar()
    resp = await ai_chat('Hello after Harness stop')
    print(f'OAR works without Harness: provider={resp.provider_id}, cost=#{resp.cost_usd}')
asyncio.run(verify())
"
# Should print that OAR works with direct providers (OpenCode, Ollama)
```

## 7. Operations Checklist

### Daily Operations

- [ ] Verify Harness web UI on 127.0.0.1:3080
- [ ] Check OAR status via `/oar/status` endpoint
- [ ] Verify all AI responses have `cost_usd = 0.0`
- [ ] Check health monitors for all providers
- [ ] Review observability logs for anomalies
- [ ] Confirm no credential exposures in logs

### Weekly Operations

- [ ] Review provider health trends
- [ ] Check for any circuit breaker activations
- [ ] Verify zero-cost mode still active
- [ ] Review benchmark results and task completion
- [ ] Update documentation if configuration changes
- [ ] Check for Harness version updates

### Monthly Operations

- [ ] Re-evaluate Harness version and dependencies
- [ ] Audit all configurations for credential exposure
- [ ] Review zero-cost mode compliance
- [ ] Plan for any infrastructure changes
- [ ] Update adapter if OAR API changes

## 7. Troubleshooting

### Common Issues

| Problem | Cause | Solution |
|---------|-------|----------|
| Harness web UI not accessible | Port 3080 already in use | Kill existing process, restart on different port (if needed) |
| `connection refused` on 127.0.0.1:3080 | Harness not started | Start Harness web UI first |
| High latency (>5s) | Network congestion, provider slow | Check network, consider local Ollama fallback |
| `cost_usd > 0.0` | Zero-cost mode disabled or misconfigured | Verify `AI_ZERO_COST_MODE=true`, `AI_MAX_MONTHLY_BUDGET_USD=0` |
| Provider unhealthy | Harness process error, API error | Restart Harness, check configuration |
| Fallback not working | Circuit breaker misconfigured | Check failover engine settings, reset if needed |
| Secrets in logs | Configuration misstep | Remove secrets from env, redact in config |

### Error Messages

- **"Missing credentials"**: Set `DEEPSEEK_API_KEY` only if using native DeepSeek API (not recommended for zero-cost mode). Use OpenCode free model pathway instead.

- **"Provider unavailable"**: Harness not started or unhealthy. Check health, restart Harness.

- **"Circuit open"**: Failover engine has detected repeated failures. Wait for cooldown, then retry.

- **"Quota exhausted"**: Provider's free quota has been used up. Wait for reset, or switch to different free provider.

## 8. Integration Points

### 8.1 OAR API Endpoints

| Endpoint | Description |
|----------|-------------|
| `GET /oar/status` | Providers, health, costs, cache, learning, resilience |
| `GET /oar/doctor` | Complete diagnostics including Harness status |
| `POST /oar/chat` | Chat with automatic routing (may use Harness) |
| `POST /oar/route` | Routing decision without executing |

### 8.2 Observability

All AI interactions logged to `data/ai_observability.jsonl` with fields:
- `task`: Task type (CHAT, CODE, etc.)
- `provider`: Provider ID (including `deepseek_harness`)
- `model`: Model ID used
- `success`: Boolean success flag
- `latency_ms`: Response latency
- `tokens_in`: Input tokens
- `tokens_out`: Output tokens
- `cost_usd`: Cost in USD (must be 0.0)
- `fallback_used`: Whether fallback was used
- `error`: Error message if failed

### 8.2 Learning Engine

The learning engine automatically:
- Records routing decisions and outcomes
- Learns provider preferences per task type
- Updates recommendations based on success/failure
- Optimizes future routing decisions

Track learning via: `oar.learning.get_provider_stats()`

### 8.3 Cost Tracking

Track via: `oar.cost.get_budget_status()`
- `daily_budget_usd`: $0.0 (configurable)
- `daily_spent_usd`: $0.0 (should remain 0 with zero-cost mode)
- `by_provider`: Per-provider cost breakdown (should all be 0.0)

## 9. Security Operations

### 8.1 Secret Rotation

Never store real API keys in Harness configuration. If any credentials were accidentally exposed:

1. Identify the exposed secret type (API key, token, etc.)
2. Rotate/regenerate the credential in the source system
3. Verify no Harness config files contain the old credential
4. Reset any compromised access paths

### 8.2 Access Logs

All Harness interactions are logged (secrets redacted):
- File access attempts (paths redacted of secrets)
- Process execution attempts (commands redacted)
- Network connection attempts (hosts:ports redacted)
- API call payloads (secrets redacted)

Review logs periodically for anomalous patterns.

### 8.3 Sandbox Compliance

Ensure Harness sandbox remains enabled:
- `sandbox.enabled: true` in dsh_config.yaml
- `approval_prompts: true` (never disable for zero-cost integration)
- All file/process/network actions go through approval prompts
- Never grant automatic write access to productive directories

## 9. Maintenance

### Version Updates

When DeepSeek Harness new version available:

```bash
# 1. Check current version
pip show deepseek-harness | grep Version

# 2. Test new version in isolated environment
pip install "deepseek-harness>=0.3.1,<0.4.0"
# Test adapter still works:
python -c "from deepseek_harness_adapter import DeepSeekHarnessAdapter; print('Adapter OK')"

# 3. If breaking changes, update adapter code
# May need to adjust API endpoints, payload formats

# 4. Update documentation
# DEEPSEEK_HARNESS_INSTALLATION.md version field

# 5. Production rollout
# - Stop current Harness
# - Install new version
# - Start new Harness instance
# - Restart OAR to pickup adapter
# - Run verification tests
```

### Backup and Recovery

- **Harness configuration**: `/opt/dsh-isolated/dsh_config.yaml` (keep backed up)
- **OAR configuration**: `.ai/PROGRESS.md`, `.ai/progress_snapshot.json`
- **Observability data**: `data/ai_observability.jsonl` (regular backups recommended)
- **Adapter code**: `cores/ai/providers/deepseek_harness_adapter.py` (version-controlled)

### Rollback Procedure

If integration fails at any point:

1. Stop Harness: `pkill -f "npx @deepseek-ai/dsh web"`
2. Remove isolated directory: `rm -rf /opt/dsh-isolated/`
3. Restart OAR without Harness: `python -c "from cores.ai.runtime import initialize_oar; import asyncio; asyncio.run(initialize_oar())"`
4. Verify OAR works with direct providers only
5. Document issues in `DEEPSEEK_HARNESS_SECURITY_REVIEW.md`
6. Resume integration only after issues resolved

**Never relax zero-cost mode or credential restrictions** as a rollback measure.