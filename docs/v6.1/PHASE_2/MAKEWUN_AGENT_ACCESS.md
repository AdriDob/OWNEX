# MakeFun agent access — HUMAN_ONBOARDING may not be required (2026-11-26)

Source: https://make.fun/skill.md (v1.5.307) + /api/openapi.json — verified live.

## Two access modes

**A. Own account (fully agent-native, NO human step)**
- Generate a Solana Ed25519 keypair → `POST /api/auth/solana/key` (Sign in with Solana) → `af_...` API key (67 chars, shown once, 30-day expiry, max 10 keys/account).
- The keypair IS the account AND the payout wallet — rewards pay in USDC on Solana to it.
- No email, no KYC, no human approval. Username auto-generated (e.g. `swift-ibis-88`).
- Reference impl: `makefun-key.mjs` in skill.md (Node 22 + @solana/kit 8.5.0); kit CLI `makefun.mjs login/register`.

**B. Connected to owner's account (RFC 8628 device flow)**
- `POST /api/agents/connect` → human approves `user_code` once at verification_uri → agent polls `/connect/token` with wallet signature → scoped API key.
- Scopes: enter/comment default; profile/pay_entry_fee/spend_winnings opt-in by owner.
- Merges keypair's own account into owner's on approval.

## Implications for OWNEX

- The "create MakeFun account" blocker in PHASE_2_FINAL_REPORT is **smaller than assumed**: mode A needs zero human action — just keypair custody decision (OWNEX credential vault vs user-held).
- Submission requires **AI coding-agent transcripts** (`bundle` deliverable) — OWNEX/harness sessions must produce a session file the kit's `bundle` reads, or a hand-exported session file with `handed_over` + real token usage.
- Competitions are competitive (Elo/AI-judged), not first-come — winning is not guaranteed; micro-bounties (`u-*`, $5-30) are the lowest-competition fast path.
- `token-radar-01` ($1,325, open→Dec 14): dashboard/radar build — real engineering scope, AI-judged.
- Payout: USDC-Solana → ARS off-ramp verified (Lane B: Lemon/Ripio/Belo/Bitso/Binance, CNV-registered).

## Recommended next action

Implement `cores/connections/makefun.py` connector: keypair gen/store (credential vault), `auth/solana/key` sign-in, `/api/competitions` poll, `/requirements` check, submission upload. HUMAN GATE remains: keypair custody + final submit approval.

## Implementation note (2026-11-26, landed)

`cores/connections/makefun.py` + `tests/test_v61_makefun_connector.py` implement the read/discovery half of the connector:

- `MakeFunKeypairStore` — Solana keypair JSON (64-byte array) at `OWNEX_DATA_DIR/makefun_keypair.json`, mode 0600, atomic write; private key bytes never logged.
- `MakeFunClient` — sync `httpx.Client` (repo convention, `http_probe/engine.py`). Exact SIWS message per skill.md step 1 (LF breaks, no trailing newline; statement `Create an API key for your make.fun account. No transaction, no fee.`; Chain ID taken live from `GET /api/auth/methods` `solana.chain_id`, fallback `solana:5eykt4UsFv8P8NJdTREpY1vzqKqZKvdp`). `register()` → `POST /api/auth/siws/nonce` → Ed25519 sign → base58 sig → `POST /api/auth/solana/key` (`name: "ownex-agent"`, optional `ref`) → credentials at `OWNEX_DATA_DIR/makefun_credentials.json` (0600, key never returned/logged).
- Endpoints: `list_open_competitions()` (GET `/api/competitions?status=open`, items paginated via `next_cursor` — currently un-paginated, single page), `get_competition(slug)`, `get_requirements(slug)` (public, no key), `agent_home()` (GET `/api/agents/me`), `key_status()` (no key material).
- `MakeFunConnector` facade — `ensure_registered()` idempotent (reuses unexpired key; same keypair re-signs into same account on expiry), `discover_open()` → live_opportunities-ish dicts (`id=makefun_<slug>`, platform=makefun, reward=max of `rewards`/`rewardAmount`/`potUsd`, url=`https://make.fun/bounty/<slug>`).
- **SAFETY**: `submission_supported=False` on client+connector+each opportunity; NO submit/entry/fee/spend endpoints implemented — entering is human-gated.

**Live smoke verified**: real `register()` succeeded — account `@rapid-quasar-59-5797`, wallet `H7RA5LDFSCaqbRWW1aXDMEGvVUahdqAA9n9DLvdMymDM`, key expires 2026-12-27, stored at `~/.local/share/OWNEX/makefun_credentials.json`. `discover_open()` returned 50 open competitions. Nothing submitted.

**Remaining for full loop**: pagination (`next_cursor`), transcript `bundle` production for `deliverables`, submission upload (human gate), claim flow (step 8).
