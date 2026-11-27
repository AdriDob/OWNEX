# Provider Capability Matrix

**Purpose**: Map each provider's capabilities to task types, enabling DeepSeek Harness routing and task-type matching.

## 1. Capability Definitions

| Capability | Value | Description |
|-----------|-------|-------------|
| `CHAT` | `chat` | Basic chat completion |
| `STREAMING` | `streaming` | Stream responses token-by-token |
| `TOOL_CALLING` | `tool_calling` | Call functions/tools from within LLM response |
| `VISION` | `vision` | Process image inputs |
| `REASONING` | `reasoning` | Complex reasoning / multi-step problems |
| `CODE` | `code` | Code generation and understanding |
| `EMBEDDING` | `embedding` | Generate text embeddings |
| `JSON_MODE` | `json_mode` | Force JSON output |
| `LONG_CONTEXT` | `long_context` | Context >32k tokens |
| `MULTIMODAL` | `multimodal` | Handle multiple media types |
| `STRUCTURED_OUTPUT` | `structured_output` | Enforce structured output format |
| `PARALLEL_TOOL_CALLS` | `parallel_tool_calls` | Call multiple tools simultaneously |

## 2. Provider Capability Mapping

### OpenCode Provider

| Model | CHAT | STREAMING | TOOL_CALLING | VISION | REASONING | CODE | EMBEDDING | JSON_MODE | LONG_CONTEXT | MULTIMODAL | STRUCTURED_OUTPUT | PARALLEL_TOOL_CALLS |
|-------|------|-----------|--------------|--------|-----------|------|-----------|-----------|-------------|------------|-------------------|---------------------|
| opencode/deepseek-v4-flash-free | ✅ | ❓ | ❓ | ❓ | ❓ | ❓ | ❓ | ❓ | ❓ | ❓ | ❓ | ❓ |

*Notes*: Free OpenAI-compatible model. Streaming and tool calling depend on API support. Verify capabilities via actual API call.

### FCC Provider

| Model | CHAT | STREAMING | TOOL_CALLING | VISION | REASONING | CODE | EMBEDDING | JSON_MODE | LONG_CONTEXT | MULTIMODAL | STRUCTURED_OUTPUT | PARALLEL_TOOL_CALLS |
|-------|------|-----------|--------------|--------|-----------|------|-----------|-----------|-------------|------------|-------------------|---------------------|
| claude-sonnet-4-5 | ✅ | ✅ | ✅ | ❓ | ✅ | ❓ | ❓ | ❓ | ❓ | ❓ | ❓ | ❓ |

*Notes*: Claude 3.5 Sonnet. Strong reasoning and chat. Tool calling via Anthropic format. Vision not supported in current API version.

### NVIDIA NIM Provider

| Model | CHAT | STREAMING | TOOL_CALLING | VISION | REASONING | CODE | EMBEDDING | JSON_MODE | LONG_CONTEXT | MULTIMODAL | STRUCTURED_OUTPUT | PARALLEL_TOOL_CALLS |
|-------|------|-----------|--------------|--------|-----------|------|-----------|-----------|-------------|------------|-------------------|---------------------|
| meta/llama-3.1-8b-instruct | ✅ | ✅ | ❓ | ❓ | ✅ | ❓ | ❓ | ❓ | ❓ | ❓ | ❓ | ❓ |

*Notes*: LLaMA 3.1 8B instruct. Good reasoning, supports streaming. Tool calling variable.

### GooseAI Provider

| Model | CHAT | STREAMING | TOOL_CALLING | VISION | REASONING | CODE | EMBEDDING | JSON_MODE | LONG_CONTEXT | MULTIMODAL | STRUCTURED_OUTPUT | PARALLEL_TOOL_CALLS |
|-------|------|-----------|--------------|--------|-----------|------|-----------|-----------|-------------|------------|-------------------|---------------------|
| gooseai/gpt-neo-1.3b | ✅ | ❓ | ❓ | ❓ | ❓ | ❓ | ❓ | ❓ | ❓ | ❓ | ❓ | ❓ |

*Notes*: Small model. Capabilities need verification via API.

### Ollama Provider (Local)

| Model | CHAT | STREAMING | TOOL_CALLING | VISION | REASONING | CODE | EMBEDDING | JSON_MODE | LONG_CONTEXT | MULTIMODAL | STRUCTURED_OUTPUT | PARALLEL_TOOL_CALLS |
|-------|------|-----------|--------------|--------|-----------|------|-----------|-----------|-------------|------------|-------------------|---------------------|
| qwen3-coder:8b | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ❓ | ✅ | ❓ |

*Notes*: Local model via Ollama. All capabilities supported depending on the specific model. qwen3-coder:8b is code-specialized.

### Freebuff (TBD)

| Model | CHAT | STREAMING | TOOL_CALLING | VISION | REASONING | CODE | EMBEDDING | JSON_MODE | LONG_CONTEXT | MULTIMODAL | STRUCTURED_OUTPUT | PARALLEL_TOOL_CALLS |
|-------|------|-----------|--------------|--------|-----------|------|-----------|-----------|-------------|------------|-------------------|---------------------|
| * | ❓ | ❓ | ❓ | ❓ | ❓ | ❓ | ❓ | ❓ | ❓ | ❓ | ❓ | ❓ |

*Notes*: Capability unknown. Needs verification.

## 3. Task-Type to Capability Mapping

| Task Type | Required Capabilities |
|-----------|----------------------|
| CHAT | {CHAT} |
| CODE | {CODE, TOOL_CALLING} |
| RESEARCH | {CHAT, LONG_CONTEXT} |
| ANALYSIS | {CHAT, REASONING} |
| VALIDATION | {CHAT, REASONING} |
| REPORT | {CHAT, LONG_CONTEXT, STRUCTURED_OUTPUT} |
| PLANNING | {CHAT, REASONING, LONG_CONTEXT} |
| LEARNING | {CHAT, LONG_CONTEXT} |
| REASONING | {REASONING, CHAT} |
| VISION | {VISION, CHAT} |
| EMBEDDING | {EMBEDDING} |
| DEBUG | {CODE, REASONING, TOOL_CALLING} |
| REFACTOR | {CODE, REASONING, LONG_CONTEXT} |
| TEST | {CODE, TOOL_CALLING} |
| DOCUMENTATION | {CHAT, LONG_CONTEXT} |
| TRANSLATION | {CHAT} |
| SUMMARIZATION | {CHAT, LONG_CONTEXT} |
| BUG_BOUNTY | {CHAT, REASONING, LONG_CONTEXT, TOOL_CALLING} |
| SECURITY_ANALYSIS | {CHAT, REASONING, CODE, LONG_CONTEXT} |

## 4. Routing Implications for DeepSeek Harness

1. **Capability matching**: Harness must map tasks to providers with matching capabilities
2. **Fallback chain**: If primary provider lacks required capabilities, route to next capable provider
3. **Free provider priority**: Prefer OpenCode, Ollama, FCC (when available) for free tier
4. **Tool calling**: Only providers with TOOL_CAPABILITY should be used for CODE/DEBUG tasks
5. **Long context**: Research/analysis tasks require LONG_CONTEXT-capable providers
6. **Structured output**: Report tasks require STRUCTURED_OUTPUT capability

## 5. DeepSeek Harness Compatibility

DeepSeek Harness supports custom model APIs via:
- OpenAI Chat Completions ✅ (all existing providers)
- OpenAI Responses ✅
- Anthropic Messages ✅ (FCC provider)
- Gemini API ⚠️ (not currently in OWNEX provider list)

**Recommendation**: Configure Harness to use OpenAI Chat Completions protocol, which is compatible with all existing OWNEX providers (OpenCode, FCC, Ollama, etc.).