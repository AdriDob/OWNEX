# OWNEX V6.1 — Phase-1 Audit: AUTH / SECURITY

**Auditor:** AUTH/SECURITY subagent (read-only; no code modified)
**Date:** session audit against working tree incl. uncommitted `api/routers/auth.py` diff
**Scope:** login flow, token model, middleware coverage, credential storage, LIVE_ORDER grants, rate limiting

---

## 1. Auth model as-built

Two parallel, overlapping auth systems share one HMAC secret (`cores/auth/auth.py`):

### A. Device/session auth — `POST /api/auth/login` (`api/routers/auth.py:33-48`)
- **Zero credentials.** Body = `{device_id?, device_info?}`. No password, no pairing, no proof of possession. Anyone who can reach the endpoint obtains a token.
- `device_id` is **client-chosen**. Pre-fix default was the literal string `"unknown"` (`git diff`: `body.get("device_id", "unknown")` → now `body.get("device_id") or str(uuid.uuid4())`, auth.py:36).
- `AuthManager.authenticate` (`cores/auth/auth_manager.py:27-48`): if a session already exists for `device_id`, it **returns the stored live token** (`existing: True`). This turns `device_id` into a bearer secret — and it is enumerable (see F4).
- Token: custom HMAC-SHA256 "JWT-like" (`cores/auth/auth.py:48-57`), payload `{data:{sub, meta}, exp, iat}`. `sub` = device_id (or user id for system B). **No scopes, roles, or permissions** — every valid token is all-powerful.
- TTLs: access 24h (`TOKEN_TTL`, auth.py:19), refresh 30d (`REFRESH_TTL`, auth.py:20), session cookie 30d (`SESSION_COOKIE_MAX_AGE`, auth.py:16). `SessionValidator` additionally enforces 7-day max age and 72h inactivity (`session_validator.py:43-44`) — three inconsistent lifetimes.
- Secret: `OWNEX_AUTH_SECRET` env or `cores/.auth_secret` file, chmod 600 (auth.py:23-40).
- Sessions/devices persisted AES-256-GCM-encrypted under `~/.local/share/CATEYE/sessions` (`session.py:25-29,59-67`); secure tokens under `.../tokens` (`token_service.py`).

### B. User auth — `/api/auth/users/*` (`api/routers/auth_users.py`)
- Real email/username + PBKDF2-HMAC-SHA256 (600k iters, auth_users.py:59-69), email verification when SMTP configured, SQLAlchemy `User` model.
- **Tokens are minted by the same `create_session_token`/`create_refresh_token`** (auth_users.py:203-207, 290-294) with `sub = str(user.id)` — cryptographically indistinguishable from device tokens. The middleware cannot tell a user session from a device session; both get full API access. `SessionValidator.validate` hardcodes `user_id="local"` (session_validator.py:104).

### C. Middleware (`api/middleware/auth_middleware.py`)
- Order in `api/main.py:467-471` (outer→inner): ErrorHandling → **Auth** → RateLimit → CSRF → SecurityHeaders → CORS.
- Public: exact paths `/api/health`, `/api/agents/health`, `/api/version`, `/api/system/health`, `/api/docs`, `/api/openapi.json`, `/api/redoc` (+ a canary path); prefixes `/api/auth`, `/api/license` (auth_middleware.py:16-31).
- Auth accepts `Authorization: Bearer` **or** `ownex-session` httpOnly cookie (auth_middleware.py:58-65); cookie `samesite=lax`, `secure` only when `request.url.scheme == "https"` (auth.py:19-30).
- All WebSocket scopes bypass the middleware entirely (auth_middleware.py:37-38); each WS endpoint must self-authenticate.
- Non-`/api/` paths bypass (frontend assets, auth_middleware.py:49-50).

---

## 2. Findings (ranked by severity)

### CRITICAL

**F1 — Unauthenticated remote shell: `GET /api/ws/terminal`**
`api/routers/terminal_ws.py:115-143` accepts the WebSocket with **no token check at all** (docstring even says "token in query param (optional)"), then spawns `_detect_shell()` with `env=os.environ.copy()` and `cwd=os.getcwd()` and bridges raw bytes both ways. AuthMiddleware skips all `websocket` scopes (auth_middleware.py:37-38) and CSRF also skips them (csrf_middleware.py:60-61). Anyone who can reach the port gets an interactive shell = full RCE. Compare `/api/ws` (ws.py:16-27) which does verify a token — terminal was left open.

**F2 — PUBLIC_PREFIXES prefix collision exposes all of `/api/authhub/*`**
`PUBLIC_PREFIXES` uses `path.startswith("/api/auth")` (auth_middleware.py:29,55). `"/api/authhub/..."` satisfies that prefix, so the entire AuthHub router is unauthenticated, including:
- `POST /api/authhub/register` (authhub.py:108-139) — writes **arbitrary credentials into `IdentityVault`** for any provider name (credential injection/overwrite).
- `POST /api/authhub/whatsapp/send`, `POST /api/authhub/telegram/send` (authhub.py:68-105) — sends messages through stored provider credentials.
- `POST /api/authhub/gmail/authorize|callback` — OAuth flow drive-by.
Fix direction (for the other agent/human): match on segment boundary (`/api/auth/` or exact `/api/auth`), never bare-prefix.

**F3 — Device login is open enrollment + token replay by device_id**
`POST /api/auth/login` requires no secret (auth.py:33-48). Worse, `AuthManager.authenticate` returns the **existing stored token** for a known `device_id` (auth_manager.py:28-42). Combined with F4 (public device enumeration), an attacker can: `GET /api/auth/devices` → pick a `device_id` → `POST /api/auth/login {"device_id": "<victim>"}` → receive the victim's live access+refresh tokens. The uuid4 fallback fixes the `sub=unknown` cosmetic issue but does not change this: any *supplied* device_id is honored verbatim, and the frontend itself uses a stable persisted `device_id` (`frontend/src/stores/auth.ts:96-100`, `tryGetDeviceId()`), making real device_ids predictable targets.

### HIGH

**F4 — Entire `/api/auth/*` surface is public**
Because of the `/api/auth` public prefix, these require **no authentication**:
- `GET /api/auth/secure-token?device_id=X` (auth.py:177-188) — returns the stored secure token for any device. Secret disclosure.
- `POST /api/auth/secure-token` (auth.py:161-174) — overwrite any device's stored token.
- `GET /api/auth/devices`, `/stats`, `/session`, `/me`-adjacent inventory endpoints (auth.py:127-158) — session/device enumeration feeding F3.
- `POST /api/auth/validate` (auth.py:113-124) — token oracle (minor).
Only `login`/`refresh`/`logout` *need* to be public; the rest should sit behind the middleware.

**F5 — `sub=unknown` / `device_id=unknown` anomaly — root cause & residual risk**
Old code: `body.get("device_id", "unknown")` (pre-diff auth.py). When the client omitted `device_id`, `sub` in the JWT became the literal `"unknown"`, and `SessionValidator`/frontend read it back as device_id. The working-tree fix (`or str(uuid.uuid4())`, auth.py:36) makes each anonymous login a fresh random identity — acceptable for the desktop "this device" model, **but** it also means every login-without-device_id mints a *new* session entry forever (session store growth, no cap) and the token still carries full privileges with zero proof of identity. Verdict: not a production-grade auth gap fix — it removes the collision/`"unknown"` aliasing (previously *all* anonymous logins shared one identity `sub=unknown`, so any anonymous token equaled every other anonymous token's identity) but the underlying "token = possession of nothing" model remains. For V6.1 Credential & Integration Manager this must be treated as **device-pairing, not authentication**.

**F6 — No token scoping; user and device tokens are interchangeable**
Both token families verify through the same `verify_token`/`verify_session` and pass `AuthMiddleware` identically. A `auth_users` account token (`sub="<int user id>"`) grants the same access as a device token; conversely a device token can call `/api/auth/users/me` (auth_users.py:335-362 — it only checks `verify_token`, then does `int(user_id)` which will 500/404 for non-numeric sub, but the middleware already let it through everywhere else). No RBAC, no audience, no scope claims anywhere.

### MEDIUM

**F7 — Rate limiting exists but is thin**
- `RateLimitMiddleware` keys on `path:identity`; unauthenticated requests key on client IP (rate_limit_middleware.py:17-27,36-37). Login rule: 5 tokens/s, burst 10 (`cores/gateway/rate_limit.py:79`) — ~18k attempts/hour/IP, no lockout, no CAPTCHA, in-memory only (resets on restart, single-instance). `/api/auth/users/login` does **not** match the `/api/auth/login` regex (pattern is `search` on `path:ip` — `/api/auth/users/login:...` does not contain `/api/auth/login`), so user login falls back to the default 30/s/50 — weaker per-attempt cost but PBKDF2-600k slows each try. Acceptable for a localhost desktop app; insufficient if ever exposed beyond localhost/Tailscale.
- Auth middleware runs **outside** RateLimit (main.py:469-470): invalid-token requests 401 without consuming rate budget — fine, but note public-path requests still pass through RateLimit (good: login *is* limited).

**F8 — CSRF middleware likely broken or disabled in practice**
Double-submit cookie is set `httponly=True` (csrf_middleware.py:74-80) — JS cannot read it, and the Vue frontend **never sends `X-CSRF-Token`** (grep: zero hits in `frontend/src`). Every mutating web request would 403 unless the deployment sets `CATEYE_CSRF_DISABLED=1` (csrf_middleware.py:64) or obtains the token out-of-band. Fail-closed direction (good) but means either the app runs with CSRF disabled or all browser mutations are broken — verify which. Also note `/api/auth/login`, `/logout`, `/api/system/restart` are CSRF-exempt (csrf_middleware.py:32-47).

**F9 — Credential storage: decent at rest, uneven at the edges**
- `IdentityVault` (`cores/identity_vault.py`): AES-256-GCM, key `~/.orion/identity_vault.key` (0600, `vault_crypto.py:46-51`), vault file chmod 600 (identity_vault.py:327). `get_credentials` decrypts and returns raw token/password to *callers* (identity_vault.py:203-221) — used internally by `connection_manager.py:257-335` for live sync; no router found returning raw secrets in a response body. `has_credentials` boolean only in list endpoints (identity_vault.py:138). Sessions/tokens stores encrypted via same `vault_crypto`.
- Residual: `core/credentials/vault.py` (`get_credentials`) is a **second, separate credential store** used by `control.py:608-638,1690` — `GET` endpoint at control.py:1690 embeds `get_account_setup().get_credentials("hackerone")` under a `"credentials"` key; verify that payload is redacted before it reaches the wire (not fully traced — flag for follow-up). Two vaults = two SSOTs, contrary to One-Source-of-Truth.
- Secrets are not logged (grep found no token logging in auth paths); `log_event("login", actor=device_id)` logs only the device id (auth.py:47).

**F10 — Session/token lifetime inconsistencies**
Cookie `max_age` = 30d (auth.py:16) vs access-token TTL 24h (auth.py:19, `TOKEN_TTL`) vs validator 7d/72h rules (session_validator.py:43-44) vs refresh 30d. A cookie outliving its token is harmless (middleware re-validates), but the 72h-inactivity rule can kill sessions the user believes are valid, and `/api/auth/me` reads **only** the `Authorization` header — cookie-authenticated browser calls get 401 there (auth.py:93-95) while the middleware would have accepted the cookie. Inconsistent contract for the new frontend.

### LOW / informational

- `GET /api/auth/session` and `/devices` leak session metadata publicly (covered under F4).
- `decode_token` exists for unverified reads (auth.py:76-82) — fine, but ensure no authz decision uses it (none found).
- `.auth_secret` file written with `os.urandom` key, chmod 600 — good; but if `OWNEX_AUTH_SECRET` is unset and the file is lost, all tokens invalidate (acceptable).
- `/api/license` public prefix is intended for activation; verify license endpoints don't leak key material (not audited deeply).
- WebSocket `/api/ws` validates the token but does **not** enforce session/inactivity rules (calls `verify_token` directly, ws.py:22-27) — a revoked-but-unexpired token still connects.

---

## 3. LIVE_ORDER grants — verification (item 5)

`cores/connections/grants.py` confirmed **fail-closed**:
- `check_grant`/`authorize_operation` return `(False, reason)` on: corrupt `grants.json` (`grants_store_corrupt`), missing/bad HMAC signature, expired grant, replayed/retired nonce, nonce-log corruption (`nonce_log_unavailable`), registry tamper/mismatch (`nonce_registry_tampered|mismatch|inconsistent`), intent mismatch — and wrap everything in `except → deny` (grants.py:817-848, 869-908).
- Single-use enforced via durable hash-chained `nonces.log` + signed `nonce_registry` anti-rollback (grants.py:300-511).
- Kill-switch `OWNEX_DISABLE_LIVE_ORDERS` (grants.py:132-134).
- Signing key: `secrets.token_hex(32)`, O_EXCL+0600 file, optional keyring mirror, never logged/returned (grants.py:189-252).
- Documented residual: full consistent rollback of `grants.json`+`nonces.log`+audit can replay within TTL; same-uid attacker can read the key file (grants.py:39-47). Acceptable for V6.1 scope.

## 4. What the new frontend may assume about auth

- Login = `POST /api/auth/login {device_id, device_info}` → `{token, refresh, device_id, user_id:"local"}`; token also set as `ownex-session` cookie. Frontend stores Bearer token (`frontend/src/lib/api.ts:130-133`) and sends `Authorization: Bearer` on every call; cookie is a fallback.
- `/api/auth/me` requires the **Bearer header** specifically (ignores cookie) — frontend must send the header.
- **Do not assume**: passwords, user identity, scopes, or that `device_id` is secret. `sub`/`device_id` is a self-asserted label, not an authenticated identity. Any V6.1 Credential & Integration Manager UI must treat platform credentials (IdentityVault) as the secret boundary — the session token only proves "someone called login".
- Mutating requests may need `X-CSRF-Token` if CSRF is enabled — currently unverifiable from frontend code; confirm deployment env before building forms.

## 5. Gaps vs V6.1 "Credential & Integration Manager" requirement

| Requirement implied | Status |
|---|---|
| Authenticated identity for credential operations | **Missing** — no real authn; device_id is self-asserted (F3, F5) |
| Secrets never exposed to frontend/logs/models | Mostly OK at rest (AES-256-GCM vault); but `/api/auth/secure-token` GET leaks stored tokens publicly (F4) and authhub register is unauthenticated (F2) |
| Scoped authorization for sensitive ops (credential write, live orders) | **Missing** — single all-powerful token; LIVE_ORDER has its own grant system (good) but credential vault writes (`/api/connections/platforms`, `/api/authhub/register`, `/api/connection-manager`) need only any valid token — and currently *no* token at all via F2 |
| Audit trail for credential access | Partial — `log_event` on login/token ops; vault writes log provider+email only |
| Rate limiting / brute-force | Present but weak (F7) |

## 6. Recommended priorities (no fixes applied — read-only audit)

1. Add token check to `/api/ws/terminal` (mirror ws.py) — **RCE today**.
2. Fix `PUBLIC_PREFIXES` matching to segment-boundary; audit every route under `/api/authhub`.
3. Move `/api/auth/{secure-token,devices,stats,session,validate}` behind auth; make `secure-token` GET require the owning device token.
4. Stop returning existing-session tokens on bare `device_id` login, or require a device secret/pairing code; treat `device_id` as identifier, not credential.
5. Decide the V6.1 auth model explicitly: keep device-session for local desktop but add a real user/agent principal for cloud/multi-device; unify `auth.py` + `auth_users.py` token semantics or namespace them (`aud` claim).
6. Verify `control.py:1690` credentials payload redaction; consolidate `core/credentials/vault.py` vs `cores/identity_vault.py`.
