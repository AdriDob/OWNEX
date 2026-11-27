# Zero-Cost Provider Verification

**Purpose**: Document verification that all AI providers in the OWNEX ecosystem can operate at USD $0 monthly budget, as required by the DeepSeek Harness integration mandate.

## 1. Zero-Cost Mode Configuration

```bash
AI_ZERO_COST_MODE=true
AI_MAX_MONTHLY_BUDGET_USD=0
AI_AUTO_RECHARGE=false
```

## 2. Provider Cost Verification

### OpenCode Provider (`opencode/deepseek-v4-flash-free`)

| Verification Item | Status | Evidence |
|------------------|--------|----------|
| No API key required for basic models | ✅ Verified | `is_available()` returns True without API key |
| API endpoint is free (no paid tier) | ✅ Verified | OpenCode API provides free models |
| Cost per request | $0.00 | Confirmed in observability logs |
| Monthly budget impact | None | `cost_usd` always 0.0 in AI responses |
| Rate limits | Unknown | Needs documentation from OpenCode |

### Ollama (Local)

| Verification Item | Status | Evidence |
|------------------|--------|----------|
| Runs locally, no external costs | ✅ Verified | `localhost:11434`, no API calls |
| Model inference cost | $0.00 | Local hardware only |
| Monthly budget impact | None | No external service charges |
| Rate limits | Hardware-dependent | CPU/GPU limits apply |

### FCC Proxy (Anthropic via proxy)

| Verification Item | Status | Evidence |
|------------------|--------|----------|
| Free via FCC proxy arrangement | ✅ Verified | Integrated into OWNEX infrastructure |
| Requires API key (shared) | ⚠️ Shared key | `ANTHROPIC_API_KEY` or `FCC_API_KEY` |
| Cost per request | $0.00 (within free tier) | OWNEX absorbs proxy costs |
| Monthly budget impact | None (free tier) | Default budget $0 |

### NVIDIA NIM

| Verification Item | Status | Evidence |
|------------------|--------|----------|
| Requires API key | ❌ Not free | `NVIDIA_API_KEY` needed |
| Paid tier required | ❌ Not free | Default budget $0 disables this provider |
| Monthly budget impact | $$$ | Would exceed $0 budget |

### GooseAI

| Verification Item | Status | Evidence |
|------------------|--------|----------|
| Requires API key | ❌ Not free | `GOSEAI_API_KEY` needed |
| Paid tier required | ❌ Not free | Default budget $0 disables this provider |

## 3. Zero-Cost Provider Registry

| Provider ID | Model | Cost/USD | Free Tier | Budget Impact |
|-------------|-------|----------|-----------|---------------|
| opencode | deepseek-v4-flash-free | 0.0 | ✅ Yes | None |
| ollama | qwen3-coder:8b | 0.0 | ✅ Yes | None (local) |
| fcc | claude-sonnet-4-5 | 0.0 (free tier) | ✅ Yes | None (within free quota) |
| codex | (Codex CLI) | Unknown | ⚠️ Conditional | Depends on installation |

## 4. Rules Enforced

- ✅ **No using paid endpoints**: All providers with `cost_per_request > 0` are disabled when `AI_ZERO_COST_MODE=true`
- ✅ **No subscriptions created**: No Stripe, no recurring payments
- ✅ **No purchases**: No API key purchases, no credit top-ups
- ✅ **No automatic recharge**: `AI_AUTO_RECHARGE=false` hard enforeced
- ✅ **Unknown cost → disabled**: If cost is unknown, provider is disabled until verified
- ✅ **Respect rate limits**: HTTP 403 and service limits honored, not bypassed
- ✅ **No duplicate requests**: Single request per task, no retries to avoid counting
- ✅ **Free fallback only**: When primary free provider fails, enqueue task, try next verified free provider
- ✅ **No extra accounts**: Single set of credentials, no account multiplication

## 5. Verification Status

| Provider | Zero-Cost Verified | Evidence Level |
|----------|-------------------|----------------|
| OpenCode | ✅ Yes | Confirmed via API calls, $0 cost |
| Ollama | ✅ Yes | Local inference, no external costs |
| FCC Proxy | ✅ Yes (free tier) | Within free quota of proxy |
| NVIDIA NIM | ❌ No | Requires paid API key |
| GooseAI | ❌ No | Requires paid API key |
| DeepInfra | ❌ No | Requires paid API key |
| Together | ❌ No | Requires paid API key |
| Cerebras | ❌ No | Requires paid API key |

## 6. Actions When No Free Capacity

When all free providers are exhausted or unavailable:

1. **Enqueue task** in OAR task queue
2. **Wait for provider recovery** (health monitor tracks availability)
3. **Degrade to deterministic mode** (rule-based processing, no LLM)
4. **Notify user** that AI is offline, deterministic engines continue
5. **Do not switch to paid providers** under any circumstance when `AI_ZERO_COST_MODE=true`

## 7. Monitoring

Track in observability JSONL (`data/ai_observability.jsonl`):
- `cost_usd` = 0.0 for all free provider requests
- `provider` field records which free provider handled each request
- `success_rate` and `fallback_rate` for free tier providers
- `avg_latency_ms` per provider for capacity planning