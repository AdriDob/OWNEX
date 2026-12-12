# V6.1 Phase-2 — Security Regression Report (independent review)

Reviewer: independent read-only subagent bbf761eb, 2026-11-26. Method: adversarial code trace of fixes + sweep of same-class surfaces.

## Verdicts on Phase-1 fixes

| Fix | Verdict | Evidence |
|---|---|---|
| `/api/ws/terminal` unauth RCE | **VERIFIED_SECURE** | token validated via SessionValidator before `accept()` (terminal_ws.py:125-133); argv-list exec, no shell, no user args; env fixed. Residual LOW: token in query string; refresh tokens accepted (NEW-3). |
| `/api/auth`→authhub collision | **VERIFIED_SECURE** | segment-aware prefix match (auth_middleware.py:57); authhub now requires Bearer/cookie. |
| device_id uuid4 | **VERIFIED_SECURE** (cosmetic) | auth.py:36. F3 token-replay-by-device_id persists (pre-existing, tracked). |
| Middleware ordering/regressions | none found | order unchanged; WS-scope skip intentional; terminal follows contract. |

## NEW findings (same bug class — live)

- **NEW-1 CRITICAL**: `/remote/*` unauthenticated RCE. Router prefix `/remote` (no `/api`) bypasses AuthMiddleware; `POST /remote/session` self-mints sessions; `auto_approve=True` client-settable; fallback `command=user_input` → `asyncio.create_subprocess_shell` (remote_control.py:20,39-55; bridge.py:119,190-195,319).
- **NEW-2 CRITICAL**: `/devin/*` unauthenticated shell injection. `POST /devin/run` interpolates prompt/files/working_dir unquoted into `shell=True` string (devin.py:15,36-57; devin_tool.py:91-98,172-187). Same via /refactor /implement /debug /test /optimize /review /plan.
- **NEW-3 HIGH**: refresh tokens accepted as access tokens everywhere — `verify_token` never checks `type=="refresh"` (cores/auth/auth.py:60-73,91-93; session_validator.py:50-60). 30-day refresh = full API + terminal WS access.
- **NEW-4 MEDIUM**: `SessionValidator.MAX_SESSION_AGE` dead code — reads `iat` from inner data dict but token puts it at outer level (session_validator.py:80 vs auth.py:50-54).
- **NEW-5 HIGH**: `/mobile/ws/approvals` unauthenticated WS info disclosure; entire `/mobile/*` REST surface unauthenticated. Root cause shared with NEW-1/2: non-`/api` mounts bypass AuthMiddleware.
- LOW: `/api/ws` uses weaker `verify_token` (accepts refresh, no inactivity) vs terminal's SessionValidator.
- LOW: logout doesn't revoke stateless tokens (valid until exp).

## Non-/api mounted routers (all bypass AuthMiddleware — need individual audit)
`/mobile`, `/remote`, `/devin`, `/payment-methods`, `/direct-work`, `/decision`, `/zero-barrier`, `/finance`, `/life-management`, `/wear-os`, `/fiverr`. Confirmed dangerous: `/remote`, `/devin`, `/mobile`.

## Recommendations (priority)
1. P0 NEW-1: auth-gate `/remote/*` (remount under `/api/` or in-handler token check); `auto_approve` never client-settable.
2. P0 NEW-2: auth-gate `/devin/*`; replace shell=True string building with argv lists + validation.
3. P1 NEW-3: reject `type=="refresh"` in verify_session/SessionValidator.
4. P1 NEW-5: policy for non-/api mounts; startup assertion or allowlist test.
5. P2 NEW-4 iat fix; align /api/ws to SessionValidator; terminal token via first-message auth.
6. Regression tests: 401/403 on /remote/session, /devin/run, /mobile/ws/approvals without token.

## Coordinator actions taken
- Persisted this report (reviewer was read-only).
- P0/P1 fixes applied by coordinator — see FIXES_APPLIED.md V6.1-P2-S entries.

## Addendum 2026-12-09 — remaining root-mounted routers gated

The "Non-/api mounted routers" list above is now fully closed. Every
root-mounted router that is not intentionally public now declares
`dependencies=[Depends(require_session)]` (same pattern as `/remote`,
`/devin`, `/mobile`, `/wear-os`):

`/voice`, `/oar`, `/career`, `/decision`, `/result-based`,
`/enhanced-personalization`, `/life-management`, `/onboarding`,
`/opensource`, `/productivity`, `/revenue-timeline`, `/supabase`,
`/version-backup`, `/payment-methods` (defense-in-depth; currently not
mounted in `api/main.py`).

Already gated previously: `/remote`, `/devin`, `/mobile`, `/wear-os`,
`/direct-work`, `/finance`, `/fiverr`, `/zero-barrier`,
`/agent-bounties`.

Intentionally public: `/auth` (login itself), all `/api/*` routers
(covered by AuthMiddleware), static assets.

Verified: anonymous → 401, valid session Bearer → non-401 on real
endpoints for all gated routers. Bare-app unit tests updated with
`dependency_overrides[require_session]` (test_oar_api,
test_voice_assistant, test_career_api; test_fiverr_decision already had it).

### Regression guard added

`tests/test_root_mount_auth_allowlist.py` statically inspects the effective
route table (`_IncludedRouter.effective_candidates()`) and fails if any
non-`/api` HTTP route lacks `require_session` — new root-mounted routers
cannot silently reopen the hole. Allowlist: `/`, SPA catch-all, `/health`
(liveness probe, same contract as `/api/health`). WebSocket routes are
excluded (they authenticate in-handler via `validate_ws_token`).
Verified: 1519 HTTP routes scanned, 0 offenders.

### Secrets masking (Fase 7 hardening)

`GET /api/core/secrets/{key}` now returns a masked value by default
(`te••••••••`, `masked: true`, `value_length`) instead of the raw secret.
`?reveal=true` returns the raw value and logs a `[SECRETS]` warning —
explicit, auditable access only. Previously any authenticated caller could
read every stored secret in cleartext. (`cores/api/routers.py`)
