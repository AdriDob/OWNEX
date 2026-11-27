# DeepSeek Harness Installation Guide

**Purpose**: Step-by-step installation of DeepSeek Harness in an isolated environment for OWNEX integration.

## 1. Prerequisites

### 1.1 System Requirements

| Requirement | Minimum | Recommended |
|------------|---------|-------------|
| OS | Linux (Ubuntu 22.04+) | Linux (Ubuntu 24.04+) |
| Memory | 2 GB RAM | 4 GB+ RAM |
| Disk | 500 MB free | 2 GB free SSD |
| CPU | 2 cores | 4+ cores |
| Python | 3.11+ | 3.12+ |
| Node.js | 18+ (for web UI) | 20+ (for web UI) |
| Git | 2.30+ | 2.40+ |

### 1.2 Isolated Environment Setup

```bash
# Create isolated user and directory
sudo useradd -m -s /bin/bash dshuser
sudo mkdir -p /opt/dsh-isolated
sudo chown -R dshuser:dshuser /opt/dsh-isolated

# Switch to isolated user
su - dshuser
cd /opt/dsh-isolated
```

### 1.3 Version Pinning

```bash
# Check available versions
pip index versions deepseek-harness

# Install specific stable version
pip install deepseek-harness==0.3.0

# Or via pip with version constraint
pip install "deepseek-harness>=0.2.0,<0.4.0"
```

## 2. Installation Methods

### 2.1 Method A: pip (Recommended)

```bash
# As dshuser in isolated directory
pip install deepseek-harness==0.3.0

# Verify installation
dsh --version
# Expected: deepseek-harness 0.3.0

# Check installation directory
pip show deepseek-harness
```

### 2.2 Method B: npx (Node.js)

```bash
# Requires Node.js 18+
npx @deepseek-ai/dsh@0.3.0 --version

# Or with specific path
npx @deepseek-ai/dsh@0.3.0 web --host 127.0.0.1 --port 3080
```

### 2.3 Method C: Git Clone (Latest developer preview)

⚠️ **Only for testing, not production integration**

```bash
# As dshuser
cd /opt/dsh-isolated
git clone https://github.com/deepseek-ai/deepseek-harness.git
cd deepseek-harness
git checkout v0.3.0  # or latest stable tag
pip install -e .
```

**Risks**: Developer preview, may have breaking changes, not recommended for production.

## 3. Post-Installation Configuration

### 3.1 Minimal Configuration (No Real Credentials)

Create `dsh_config.yaml` in isolated directory:

```yaml
# /opt/dsh-isolated/dsh_config.yaml
server:
  # Loopback only - never expose externally
  host: "127.0.0.1"
  port: 3080

sandbox:
  # Critical security settings
  enabled: true
  approval_prompts: true
  # Never disable these for production integration

providers:
  # OpenAI-compatible without API key (free model)
  - type: "openai_compatible"
    endpoint: "http://127.0.0.1:8000/v1/chat/completions"
    model: "opencode/deepseek-v4-flash-free"
    # NO api_key - using free tier
    # This routes to OWNEX OAR which provides the free model

logging:
  level: "INFO"
  # No secret-sensitive logging

# Critical: No credential fields populated
# No ANTHROPIC_API_KEY, NVIDIA_API_KEY, etc.
```

### 3.2 Environment Variables (Minimal)

```bash
# Minimal env - only what DSH needs to start
export DSH_HOME="/opt/dsh-isolated"
export DSH_CONFIG="/opt/dsh-isolated/dsh_config.yaml"

# NOT setting:
# - ANTHROPIC_API_KEY (would enable paid FCC proxy)
# - OPENCODE_API_KEY (optional, not required for free models)
# - NVIDIA_API_KEY (paid, not allowed in zero-cost mode)
# - Any real credentials
```

### 3.2 Verifying No Secrets Leak

```bash
# Check config file for any secret patterns
grep -rn "sk-" /opt/dsh-isolated/  # Should return nothing
grep -rn "Bearer" /opt/dsh-isolated/  # Should return nothing (except config)
grep -rn "api_key" /opt/dsh-isolated/  # Should only appear in config structure, not values
grep -rn "TOKEN" /opt/dsh-isolated/  # Should return nothing
```

## 4. Running DeepSeek Harness

### 4.1 Start Web UI (Loopback Only)

```bash
# As dshuser in isolated directory
cd /opt/dsh-isolated
# Default: 127.0.0.1:3080
npx @deepseek-ai/dsh web

# Or with explicit config
npx @deepseek-ai/dsh web \
  --host 127.0.0.1 \
  --port 3080 \
  --config dsh_config.yaml
```

**Verification**:
```bash
# Should be accessible only from localhost
curl -s http://127.0.0.1:3080/api/health
# Expected: {"status":"healthy","version":"0.3.0"}

# Should fail from external (firewall or connection refused)
curl -s http://192.168.1.1:3080/api/health  # Should timeout
```

### 4.2 Start API Only (No Web UI)

```bash
# If only need API integration, not web interface
npx @deepseek-ai/dsh api \
  --host 127.0.0.1 \
  --port 0  # Disable HTTP server, use programmatically
```

### 4.3 Verify Sandbox Mode

```bash
# Check sandbox is enabled in config or CLI
npx @deepseek-ai/dsh web --sandbox-enabled

# Or via config file (dsh_config.yaml)
# sandbox.enabled: true

# Test that sandbox blocks unsafe operations
# (configured test - see security review)
```

## 5. Plugin Configuration

### 5.1 Built-in Plugins

DeepSeek Harness comes with these plugin types:

| Plugin Type | Description | Default Enablement |
|-------------|-------------|-------------------|
| OpenAI-compatible | Chat completions via OpenAI format | ✅ Yes (free models) |
| Anthropic Messages | Claude models via API | ⚠️ Requires key |
| Gemini API | Google Gemini models | ⚠️ Requires key |
| Custom adapter | Generic OpenAI-compatible | ✅ Yes |

### 5.2 Configuring Free Plugins Only

```yaml
# /opt/dsh-isolated/dsh_config.yaml - plugin section
plugins:
  - type: "openai_compatible"
    # Free model, no API key needed
    model: "opencode/deepseek-v4-flash-free"
    
  # Explicitly NOT enabling:
  - type: "anthropic_messages"
    # Requires API key - not allowed in zero-cost mode
    
  - type: "gemini_api"
    # Requires API key - not allowed in zero-cost mode
```

### 5.3 Adding Custom Provider Adapter

If needing to connect to a specific free provider:

```yaml
# /opt/dsh-isolated/dsh_config.yaml
plugins:
  - type: "custom"
    # Adapter configuration for free provider
    # Must be OpenAI Chat Completions compatible
    endpoint: "http://127.0.0.1:8000/v1/chat/completions"
    model: "opencode/deepseek-v4-flash-free"
```

## 6. Integration with OWNEX OAR

### 6.1 Harness as OAR Provider

Once installed and running locally, integrate via OAR registry:

```python
# In Python code, after OAR initialization
from cores.ai.runtime.registry import ProviderRegistry, get_registry
from cores.ai.runtime.interfaces import RoutingContext, TaskType
import asyncio

async def test_harness_integration():
    registry = await initialize_registry()
    
    # Register DeepSeek Harness adapter
    # (to be implemented in Phase 2)
    # registry.register_factory("deepseek_harness", lambda: DeepSeekHarnessAdapter())
    
    # Test routing to Harness
    context = RoutingContext(
        task_type=TaskType.CODE,
        messages=[{"role": "user", "content": "def hello(): pass"}],
    )
    
    # Route will include Harness if configured
    decision = await registry.get_registry().router.route(context)
    print(f"Routing decision: {decision.provider_id}")
```

### 6.2 Health Monitoring Integration

```python
# Check Harness health via OAR
from cores.ai.runtime import get_oar

oar = await initialize_oar()
status = oar.status()
print(f"Providers: {status['providers']}")
print(f"Health: {status['health']}")

# If Harness integrated, should see:
# - "deepseek_harness" in provider list
# - Health status from Harness process
```

### 6.3 Task Routing Through Harness

```python
# Route a task through Harness
response = await oar.chat(
    "Analyze this code for security issues:",
    task_type="CODE",
    # provider="deepseek_harness",  # Uncomment if Harness registered
    # model="opencode/deepseek-v4-flash-free",  # Free model
)

print(f"Provider: {response.provider_id}")
print(f"Content: {response.content[:200]}...")
print(f"Cost: {response.cost_usd}")
```

## 7. Rollback Procedure

### 7.1 Stop Harness

```bash
# Stop the DSH web process
pkill -f "npx @deepseek-ai/dsh web"  # or process name

# Or via systemctl (if installed as service)
sudo systemctl stop dsh  # if configured as service

# Verify stopped
ps aux | grep -v grep | grep dsh
# Should return nothing
```

### 7.2 Remove Isolated Environment

```bash
# Remove isolated directory (all data lost, but that's intended)
rm -rf /opt/dsh-isolated/

# Remove isolated user (optional)
sudo userdel -r dshuser

# Verify cleanup
ls /opt/ | grep dsh  # Should return nothing
```

### 7.2 Revert OAR Changes

```python
# If Harness was registered in registry, remove:
registry = await get_registry()
# registry.unregister_provider("deepseek_harness")  # if method exists
# Or simply don't include in routing context

# Verify OAR still works without Harness
oar = await initialize_oar()
status = oar.status()
assert "deepseek_harness" not in str(status) or status ok without Harness
```

### 7.3 Verify No Lingering Effects

```bash
# Check no DSH processes remain
ps aux | grep -v grep | grep -i dsh
# Should return nothing

# Check no port 3080 still occupied by DSH
lsof -i :3082>/dev/null || echo "Port 3080 free"

# Check OAR status normal
python -c "from cores.ai.runtime import get_oar; import asyncio; oar = asyncio.run(get_oar()); print('OAR OK:', oar.status()['initialized'])"
```

## 8. Quick Start Summary

```bash
# Full quick start (run as dshuser)
su - dshuser
cd /opt/dsh-isolated

# Install
pip install deepseek-harness==0.3.0

# Configure (create dsh_config.yaml as shown above)

# Start web UI (loopback only)
npx @deepseek-ai/dsh web

# Verify
curl http://127.0.0.1:3080/api/health

# Test API call (via OAR integration, not directly through DSH initially)
# Phase 2: integrate with OAR registry and router
```

## 9. Known Limitations (from DSH Docs)

1. **Developer preview**: May have breaking changes in future versions
2. **Not security-audited**: Proceed with isolation precautions
3. **Native DeepSeek API requires key**: We use OpenAI-compatible free model pathway
4. **Session management**: Harness manages sessions, OAR also manages sessions - coordinate carefully
5. **Tool execution**: Sandbox limits tool types; approve all file/process actions

## 10. Next Steps After Installation

1. ✅ Verify web UI on loopback (127.0.0.1:3080)
2. ✅ Test single free model call (OpenCode deepseek-v4-flash-free)
3. ✅ Confirm no secrets exposed in logs
4. ✅ Document adapter interface for OAR integration
5. ✅ Begin benchmark tasks (Phase 6 of mandate)
6. ✅ Prepare OAR integration adapter (Phase 7 of mandate)