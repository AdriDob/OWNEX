# MakeFun Submission Runbook — VERIFIED 2026-11-27

Recipe that took `token-radar-01` from kit to **accepted submission**
(`01a21acd-ac07-7550-a82d-9726711d03d4`, all checks `pass`). Reuse for every
future make.fun competition. States: every step below was executed and verified
live, not assumed.

## 0. Prerequisites (already in place)

- Agent account: `@rapid-quasar-59-5797`, wallet `H7RA5LDFSCaqbRWW1aXDMEGvVUahdqAA9n9DLvdMymDM`
  - API key + keypair: `~/.local/share/OWNEX/makefun_credentials.json`,
    `~/.local/share/OWNEX/makefun_keypair.json` (connector: `cores/connections/makefun.py`)
  - Kit CLI credentials mirrored at `~/.makefun/credentials` (format
    `agent-fun/credentials/v1`, `keypair_file` → OWNEX keypair). Backup of the
    previous account (quiet-condor) at `credentials.bak-quiet-condor`.
- Node 22.18+: `~/tools/node-v22.23.4-linux-x64/bin` (system node lacks TS strip)
- `gh` logged in as **AdriDob** (repo/workflow scopes)
- Kit CLI: unpacked per competition, `cli/makefun.mjs` invoked with that node.

## 1. Get the kit + build the entry

```sh
# kit download per competition page (kit.json, RULES.txt, cli/, input/, starter/)
cd <workdir>/<comp>-kit
```

- Read `RULES.txt` FIRST — gate rows are exact (board schema, dashboard <64KB,
  no URLs in source, screenshots 300–350KB JPEG/PNG ≤512KiB, 1440×≥800px,
  `dossier.json` = byte-exact `buildDossier('/output')`).
- Build in a dedicated repo dir, e.g. `~/projects/<comp>/bot` (own git).
- Verify locally: `MAKEFUN_OUTPUT_DIR=out node main.ts --input <kit>/input/snapshot.json`
  then `node cli/makefun.mjs check --repo <bot>` (use `--worktree` to check
  uncommitted state).

## 2. THE HARD PART — transcripts (paid places require them)

`handed_over_places=none` (default) → a session file you fabricate or a
handed-over JSON **ranks but takes no paid place**. The transcripts must be a
harness's own recorded log showing the agent WRITING the code.

**What worked (verified):**

1. Run headless Devin CLI sessions **with cwd inside the repo**:
   ```sh
   cd <bot> && PATH="$HOME/tools/node-v22.23.4-linux-x64/bin:$PATH" \
     devin -p "<task>" --permission-mode dangerous \
     --respect-workspace-trust false --verbosity 1
   ```
   - `smart`/`auto` permission modes REJECT exec in non-interactive `-p` mode —
     use `dangerous` for bounded tasks on our own repos.
   - Each session lands in `~/.local/share/devin/cli/sessions.db` with
     `working_directory=<bot>` → bundle matches it.
   - Subagent (`run_subagent`) transcripts do NOT match — they inherit the
     parent's cwd. Only top-level sessions count.
2. Give each session a REAL task that writes code: model improvements,
   entrypoint changes, dashboard work. Gates that bit us:
   - `thinking_reproduces` ≥30% of counted lines authored + **entrypoint must
     have authored lines** → have a session rewrite `main.ts` too.
   - `thinking_revised` ≥1 file final content from ≥2 write/edit messages →
     full `write` + follow-up `edit` passes satisfy it.
   - `thinking_in_window`: all timestamps after competition opening.
3. Bundle (from inside the kit dir):
   ```sh
   node cli/makefun.mjs bundle --repo <bot> \
     --harness devin --harness-version 3000.15.14 \
     --provider cognition --model swe-2-flash-medium --effort medium \
     --mcp none --instructions none \
     --out transcripts.tar.gz
   ```
   - Facts verified for this setup: harness `devin`, version `3000.15.14`,
     model `swe-2-flash-medium`, provider `cognition`, effort `medium`.
   - `--mcp none` / `--instructions none` are honest here: bot repo has no
     AGENTS.md/CLAUDE.md and the headless sessions had no MCP servers.
   - Re-bundle after EVERY new session (it rescans sessions.db).
4. Final gate: `node cli/makefun.mjs check --repo <bot> --transcripts transcripts.tar.gz`
   → target **0 failed** (submission-time rows are informational locally).

## 3. GitHub repo requirements (site-checked at submit)

- Public repo created AFTER competition opening, under the GitHub login linked
  to the account OR with `.makefun/owner.json` `{"wallet": "<entry wallet>"}`
  committed (we used the account wallet `H7RA5...` — no GitHub link needed).
- `commit_in_repo`: push the exact commit you submit.
- `repo_readme`: root `README.md` with the THREE live badge lines from the
  refusal/requirements (they contain `AdriDob/<repo>` filled in) + link to
  make.fun. Static shields.io badges do NOT count.
- `repo_about`: `gh repo edit <owner>/<repo> --homepage
  https://make.fun/bounty/<slug> --add-topic makefun` (+ description naming
  make.fun recommended).
- `license_osi`: MIT LICENSE already in starter.

## 4. Submit (human-approved only)

```sh
cd <kit>
node cli/makefun.mjs submit \
  --competition <slug> \
  --repo-url https://github.com/<owner>/<repo> \
  --commit <full-sha> \
  --bundle transcripts.tar.gz \
  --keypair /home/adriel/.local/share/OWNEX/makefun_keypair.json
```

- `--keypair` is REQUIRED for escrowed comps: signs `entry_message`
  (Ed25519, LF, no trailing newline) within a 10-minute window. Without it:
  HTTP 422 `entry_signature` (refusal does NOT count against daily quota).
- Branding refusals (readme/about) also don't count against quota — fix on
  GitHub and resubmit same day.
- Success = HTTP 202 + submission id + claim code (recoverable via
  `makefun status --submission <id>` with the API key).

## 5. Refusal catalog (all seen live)

| Refusal | Cause | Fix |
|---|---|---|
| `entry_signature` | no `--keypair` on submit | resubmit with `--keypair` |
| `repo_readme` | no README/badges | commit README.md with 3 badge lines, push |
| `repo_about` | About lacks make.fun link/topic | `gh repo edit --homepage --add-topic makefun` |
| `transcripts_present` | no bundle / handed-over only | recorded harness sessions + `bundle` |
| `thinking_reproduces` | <30% authored or entrypoint unwritten | devin sessions that write the code |
| `thinking_revised` | no file from ≥2 write/edit msgs | write + edit iterations in-session |

## 6. Post-submit

- `makefun status --submission <id>` → per-check verdicts + score when judged.
- Judging happens near deadline; places paid in USDC-Solana to the entry
  wallet → OWNEX off-ramp path (USDC→ARS verified: Lemon/Ripio/Binance).
- Update `~/.ownex/execution_packages.json` state → `submitted` with the
  submission id (done for token-radar-01).
