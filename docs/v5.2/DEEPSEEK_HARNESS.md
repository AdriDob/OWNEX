# DeepSeek Harness (`dsh`) — Subagent Executor Evaluation

**Date:** 2026-11 (eval session) · **Scope:** strict isolation experiment — nothing installed globally, no repo files touched, no credentials used.
**Verdict: VIABLE_WITH_CAVEATS**

---

## 1. What the official harness actually is

- **Repo:** `github.com/deepseek-ai/deepseek-harness` (official, under the `deepseek-ai` org; MIT license).
- **Product name:** DeepSeek Harness, binary `dsh` — "Everything is a Plugin", built on the Cordis plugin framework. Currently **developer preview**; docs warn of compatibility-breaking changes.
- **Install:** `npm i @deepseek-ai/dsh` (npm package `@deepseek-ai/dsh@0.2.2-rc.5`) or `npx @deepseek-ai/dsh web`. A Python runtime wheel also ships the same `dsh` command (see `python/` in repo).
- **Requirements:** `engines: node >=24.9.0`. This machine has **Node v22.22.1** — below the declared floor, yet the launcher and a full headless agent run worked anyway (npm did not even warn-block; `dsh --help` and a live agent session ran on Node 22). Treat Node 24+ as the supported baseline; Node 22 is unverified-but-functional.
- **Profiles:** `web` (browser UI), `headless` (one-shot `dsh --profile headless "<task>"` → prints result and exits — exactly the subagent-executor shape OWNEX needs), `sdk` / `sdk-minimal` (JSON-RPC stdio), `acp` (Agent Client Protocol stdio), `tui`, `desktop`. Profiles are plugin-bundle patch layers under `$DSH_HOME/profiles/<name>/`.
- **Model access:** default route is DeepSeek's own API (`DEEPSEEK_API_KEY`); the `llm-pi-ai` plugin also supports **custom providers** — OpenAI Chat Completions, OpenAI Responses, Anthropic Messages, Gemini — via `cordis.patch.yml` in the profile. This means it can point at **Ollama** (`http://localhost:11434/v1`, `api: openai-completions`) with no external credentials, or at OWNEX's existing provider infrastructure.

No third-party wrapper involved — this is the official artifact.

## 2. Environment compatibility

| Check | Result |
|---|---|
| `node --version` | v22.22.1 (harness declares >=24.9.0; ran anyway) |
| `python --version` | 3.14.4 |
| `npm --version` | 9.2.0 |
| `frontend/package.json` engines | none declared — no engine conflict |
| Repo modification | none (install done under `/tmp` prefix) |

## 3. What was actually executed

All work under `/tmp/deepseek-harness-eval/`:

```bash
mkdir -p /tmp/deepseek-harness-eval
npm install @deepseek-ai/dsh@0.2.2-rc.5 --prefix /tmp/deepseek-harness-eval --no-save
# → 676 packages, ~3m17s, several npm cache-corruption warnings (auto-retried OK)

DSH_HOME=/tmp/deepseek-harness-eval/dsh-home \
./node_modules/.bin/dsh --help        # works on Node 22

DSH_HOME=... ./node_modules/.bin/dsh headless "<task>"
# → dsh: MISSING_CREDENTIAL: llm-deepseek: no API key for provider route
#   "deepseek-official"   (expected — credential-gated by design)
```

Provider override written to `/tmp/deepseek-harness-eval/dsh-home/profiles/headless/cordis.patch.yml`:

```yaml
- id: agent-default-model
  name: "@deepseek-ai/dsh-agent-default-model"
  config: { provider: ollama, model: qwen2.5:3b-instruct }
- id: llm-pi-ai
  name: "@deepseek-ai/dsh-llm-pi-ai"
  config:
    providers:
      ollama:
        apiKeyEnv: DSH_OLLAMA_DUMMY        # dummy env var; Ollama ignores auth
        api: openai-completions
        baseURL: http://localhost:11434/v1
        models:
          - { id: qwen2.5:3b-instruct, contextWindow: 32768, defaultMaxTokens: 4096 }
```

Then ran two bounded tasks against a planted bug in `/tmp/dsh-task/prices.py` (`total()` returned `sum(...) + "0"`).

## 4. Benchmark results

| Metric | Result |
|---|---|
| Install time | ~3m17s (676 pkgs, first-run npm cache warnings) |
| `dsh --help` on Node 22 | OK |
| Headless boot + session init | OK — durable JSONL session logs written, `permission/preset: workspace-write`, `sandbox/mode` enforced, title generation worked |
| Tool dispatch | OK — model emitted valid `tool-call`s (`write`, `list_agents`), executed, results returned |
| Task completion | **FAILED** — not a harness defect: the only credential-free local model available (`qwen2.5:3b-instruct`, ~3B params) is too weak/slow for agentic tool use. Run 1: ~3min for first LLM response, chose an irrelevant `write summary.txt`, killed at 300s timeout mid-step-2. Run 2: called `list_agents` first, killed at 270s timeout before editing. |
| Alternative models tried | `qwen3.5:cloud` → 410 retired; `gpt-oss:20b-cloud` → 402 requires paid Ollama plan. No other local model pulled (out of scope: model download ≠ tool download). |
| Error handling | Clean typed errors: `MISSING_CREDENTIAL`, `PI_AI_ERROR: 410/402` — surfaced fast, non-zero exit. |
| Reviewability | Excellent — every turn/step/tool-call is in the append-only `session.v4.jsonl.zstd` log; session dirs keyed by workspace. |

**Interpretation:** the harness mechanics (plugin composition, sandboxed `workspace-write` mode, tool loop, durable sessions, headless one-shot mode) are production-shaped and work end-to-end. The benchmark could not measure coding quality because no capable model endpoint was available under the no-credentials constraint. With `DEEPSEEK_API_KEY` or an OpenAI/Anthropic-compatible endpoint (OWNEX already runs Ollama + FCC proxy infra), a real task run is expected to work — the plumbing is proven.

## 5. Verdict & recommendation

**VIABLE_WITH_CAVEATS**

Caveats:
1. **Model access is the hard requirement.** Headless mode refuses to run without a resolvable credential (`MISSING_CREDENTIAL`). Options for OWNEX: `DEEPSEEK_API_KEY` (official route), or reuse existing OpenAI-compatible endpoints via the `llm-pi-ai` custom-provider patch (verified working against Ollama).
2. **Node floor.** Declared `>=24.9.0`; current machine is Node 22.22.1 and it worked, but OWNEX should standardize on Node 24+ before adopting, or pin and regression-test.
3. **Developer preview** — upstream explicitly warns of breaking changes; pin the npm version (`0.2.2-rc.5`) and treat upgrades as deliberate events.
4. **Heavyweight.** ~676 npm packages for the full `dsh` package; profile bundles are modular but a minimal executor profile (`sdk-minimal`-style patch) would be leaner.

**Recommendation:** yes, adopt as an *optional* subagent executor behind an adapter — `dsh --profile headless "<task>"` (or the `acp`/`sdk` JSON-RPC profiles for streaming) maps cleanly onto OWNEX's AgentBus pattern, with durable session logs giving auditability that string-parsing other CLIs lacks. Constraints:

- **Never** route financial, auth, payment, or credential-touching code through it — same rule as other subagents; enforce via task allowlist + `workspace-write` sandbox + human approval gates.
- Pin npm version; isolate `$DSH_HOME` per OWNEX instance (`~/.ownex/dsh/` or equivalent); run with `DSH_PERMISSION_MODE=workspace-write` scoped to a per-task worktree.
- Before adoption, re-run the bounded bug-fix benchmark with a capable model (DeepSeek API or a ≥7B local/strong hosted model) to get a real quality number.

## 6. Reproduction commands

```bash
# isolated install (no global, no repo changes)
npm install @deepseek-ai/dsh@0.2.2-rc.5 --prefix /tmp/deepseek-harness-eval --no-save

# one-shot subagent run (needs a provider — see §3 patch or DEEPSEEK_API_KEY)
DSH_HOME=/tmp/deepseek-harness-eval/dsh-home \
DSH_OLLAMA_DUMMY=local DSH_PERMISSION_MODE=workspace-write \
/tmp/deepseek-harness-eval/node_modules/.bin/dsh headless "<task>"

# inspect the durable session log
zstd -dc $DSH_HOME/sessions/<workspace>/<session>/session.v4.jsonl.zstd | jq .
```
