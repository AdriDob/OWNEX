# V6.1 — Fixes applied by coordinator (2026-11-26)

Security and operational fixes landed while audits ran. All uncommitted,
all covered by targeted tests. LIVE_ORDER remains globally disabled.

## P0 — Security

| # | Finding | Fix | Files |
|---|---|---|---|
| S1 | **Unauthenticated RCE**: `/api/ws/terminal` accepted any WebSocket and spawned an interactive shell with full env — zero token check | Token now required via `?token=` validated by `SessionValidator` (same contract as `/api/ws`); close 4001 on missing/invalid | `api/routers/terminal_ws.py` |
| S2 | Frontend connected to terminal WS without token | `TerminalView.vue` now passes `getToken()` | `frontend/src/pages/TerminalView.vue` |
| S3 | **Prefix collision**: `PUBLIC_PREFIXES "/api/auth"` matched `/api/authhub/*` → AuthHub register/vault/WhatsApp/Telegram endpoints were public | Segment-aware matching: `path == p or path.startswith(p + "/")` — `/api/authhub` now requires auth; `/api/auth/*` stays public | `api/middleware/auth_middleware.py` |

## P0 — Operational (root cause of 0/0/0 metrics)

| # | Finding | Fix | Files |
|---|---|---|---|
| O1 | **All 38 cron jobs structurally dead**: `_cron_job()` passed `kwargs={"cron":...}` into `JobDefinition(**kwargs)` → nested as `job.kwargs["kwargs"]` → `_job_next_run` never saw the cron expr → never due. Zero cron ledger records ever | Pass `cron=`/`args=` as direct kwargs; same nested-kwargs bug fixed in the dict-registration path (`**job_def.get("kwargs", {})`) | `core/scheduler/jobs.py`, `api/lifespan.py` |
| O2 | Verified: `job.kwargs == {'cron': '0 */6 * * *', 'args': []}`, next_run computes real cron boundary | — | — |
| O3 | `bus.publish("evt", {dict})` positional-dict bug (~50 sites, both event buses take `**payload`) → TypeError, events silently lost; caused ~50% `cateye_discover` failures | Delegated to subagent 6f2b2d00 (per-file bus verification, kwargs conversion) | in flight |
| O4 | `api/scheduler.py` `discovery:completed`/`opportunity:found` publishes used positional dicts | Converted to kwargs (same fix pattern) | `api/scheduler.py` |
| O5 | **Scan→WorkBank gap**: `scheduled_live_scan` never promoted scored items — promotion was manual-API-only → WorkBank starved forever | `promote_live_to_workbank()` added to scan tail | `cores/opportunity/live_pipeline.py` |
| O6 | **VERIFIED LIVE**: manual `promote_live_to_workbank()` → 225 candidates, 140 zero-barrier eligible → `~/.ownex/workbank.json` now has **42 `ready_to_deliver` items incl. real paid bounties** ($1,250 / $750×2 / $660…) — first non-empty actionable WorkBank ever | activates on next backend restart (NOT restarted again — opencode lane has in-flight edits that a reload could break) | — |
| O7 | Scheduler confirmed firing post-restart: `execution_queue_retry`, `pulse_*`, `atlas_health_5min`, `security_cycle_sync` all `success` @17:15 | systemd `ownex-backend.service` restarted | — |

## Verification

- `pytest -k "scheduler or cron or jobs"`: **194 passed**
- `pytest -k "auth or middleware or terminal or ws"`: **279 passed** (1 unrelated real-store-guard flake from the user's live dev backend — passes standalone)
- Cron next-run computation verified live (0.89h to boundary)

## Known-remaining (owned by other lanes / next wave)

- F3 token-replay-by-device_id + F4 public `/api/auth/*` enumeration — `api/routers/auth.py` is opencode-ingresos lane; documented in `AUDIT_AUTH.md`
- Root-mounted routers (~20 namespaces) bypass `/api/*` auth middleware entirely — architectural decision needed (V6.1 Phase 2)
- `execution_queue` starved: 0 `queued` items; only path is human WorkBank packaging — by design but needs the promote flow wired
- `live_pipeline_scan` (6h) never fired while cron was dead — should start producing after O1 fix + backend restart

## V6.1 Phase-2 security fixes (2026-11-26, coordinator)

Independent review (SECURITY_REGRESSION_REPORT.md) found the Phase-1 terminal fix was correct but the same bug class lived on root-mounted routers. All confirmed live (curl) then fixed and re-verified live after `systemctl --user restart ownex-backend`:

| Finding | Severity | Fix | Live verification |
|---|---|---|---|
| `/devin/*` unauth RCE (shell=True injection) | CRITICAL | `dependencies=[Depends(require_session)]` on router (devin.py) | anon POST /devin/run → **401**; valid token → 200 |
| `/remote/*` unauth RCE (auto_approve + subprocess_shell) | CRITICAL | router-level `require_session` + `?token=` WS gate before accept (remote_control.py) | anon POST /remote/session → **401** |
| `/mobile/*` unauth (approve/reject mutations + WS info leak) | HIGH | router-level `require_session` on mobile.py + mobile_approvals.py; `?token=` gate on `/mobile/ws/approvals` | anon GET /mobile/status → **401**; valid → 200 |
| NEW-3 refresh token accepted as access token (30d) | HIGH | `verify_session` rejects `type=="refresh"` (cores/auth/auth.py) | refresh-as-Bearer → **401** live |
| NEW-4 `MAX_SESSION_AGE` dead code (iat unreadable) | MEDIUM | `verify_session` surfaces outer `iat`/`exp` into returned data | unit test: aged token → validator rejects "maximum age" |

New shared module: `api/middleware/session_auth.py` (`require_session` dep + `validate_ws_token`). Regression tests: `tests/test_v61_root_mount_auth.py` (29 tests). `tests/test_mobile_copilot.py` updated to authenticate.

Residual (documented, not fixed): other root-mounted routers (`/direct-work`, `/decision`, `/zero-barrier`, `/finance`, `/life-management`, `/wear-os`, `/fiverr`, `/payment-methods`) still bypass AuthMiddleware — no exec sink found in routers themselves, but systemic `_MOUNTED_PATHS` gate is opencode worktree's in-flight work (`test_auth_root_mounted_gate.py`); `/api/ws` uses weaker `verify_token`; logout doesn't revoke stateless tokens; token-in-querystring on WS.
