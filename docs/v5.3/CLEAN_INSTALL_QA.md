# OWNEX V5.3 — Clean-Install QA Gate

Daily-use alpha gate: proves OWNEX boots and serves its core flows from a
**fresh persistent state** — the same contract a brand-new install gets.

## What it verifies

`scripts/qa_clean_install.py` (run: `python scripts/qa_clean_install.py`)

1. **Fresh environment before any import** — creates a throwaway `HOME`
   plus `OWNEX_DATA_DIR` / `CATEYE_DATA_DIR` / `ORION_HOME` /
   `ORION_DATA_DIR` / `ORION_LOGS` / `HERMES_HOME` redirects (same vars as
   `tests/conftest.py`), then imports project code. `GOPATH` is preserved
   from the real home for the Go toolchain.
2. **Bootstrap** — `from api.main import app`, `init_db()`, table
   inspection: DB lands at `<data_dir>/database/cateye.db` (51 tables).
3. **API read endpoints** via in-process `TestClient` (no server): device
   login → Bearer token, then:
   - `GET /api/health` → `{"status": "ok"}`
   - `GET /api/investment/status` → `success: true`
   - `GET /api/economic/financial-summary` → all totals `0` (fresh state)
   - `GET /api/discovery/live/opportunities` → `[]`
   - `GET /api/connection-manager/permissions` → snapshot dict
   - `GET /api/system-state/state/events` → event list
4. **Paper trading slice** — `PaperTradingExecutor` BUY→SELL round trip on
   a synthetic fixture feed, wallet JSON persisted under data dir, executor
   reload proves balance survived "restart", `TradingStore` decision record
   persists.
5. **Income/economic gating** — fixture Algora opportunity driven
   `submitted → accepted → paid` with explicit amount + method-verified
   evidence (`payout_method=algora`, `payout_ref`); asserts
   `PAYMENT_CONFIRMED` + `CAPITAL_AVAILABLE(USD 200)` emitted, ledger
   `paid` bucket recorded, `orchestrator.capital_available() == {"USD": 200}`
   (dedupe guard: trail + ledger describe the same payout), allocation
   proposal stays `proposal_only_requires_human_approval`, state persists
   to `live_opportunities.json` / `economic_events.json` /
   `execution_queue.json` under data dir.
6. **Isolation** — fingerprints `~/.ownex`, `~/.orion`,
   `~/.local/share/OWNEX` (path + size + sha256, same skip-list as
   conftest) before/after. Changed files are scanned for this run's
   unique markers; marker hits = definite leak = FAIL.

Flags: `--data-dir DIR` (reuse/preserve a dir as OWNEX_DATA_DIR),
`--keep` (preserve the temp HOME/work dir). Exit non-zero on any failure.

## Latest result — PASS (5/5)

```
[PASS] bootstrap                  app imported, DB initialized (51 tables)
[PASS] api_endpoints              health ok, device login ok, 5 endpoints ok
[PASS] paper_trading_slice        buy+sell filled, wallet persisted, reload ok
[PASS] income_economic_flow       PAYMENT_CONFIRMED + CAPITAL_AVAILABLE, dedupe ok
[PASS] isolation_no_real_writes   320 guarded files fingerprinted; 0 attributable writes
RESULT: PASS (5/5 checks)
```

Pytest wrapper: `tests/test_v53_clean_install.py` (2 tests, subprocess —
~10-60 s depending on cache warmth).

## REAL BUGS FOUND

### BUG-1 — `api.main` exports `DATABASE_URL` too late (engine already bound)

- **Where**: `api/main.py` — `from database import db` executes at
  module-import time (import block, ~line 183), creating the SQLAlchemy
  engine with whatever `DATABASE_URL` exists *then*. The
  `os.environ["DATABASE_URL"] = sqlite:///{data_dir}/database/catee.db`
  assignment (~line 230) runs **after** the engine exists → dead code for
  the primary engine.
- **Effect**: importing `api.main` directly (e.g.
  `uvicorn api.main:app`, `python -c "from api.main import app"`) with
  `DATABASE_URL` unset binds `sqlite:///./database/catseye.db` —
  **cwd-relative**, NOT under `OWNEX_DATA_DIR`/`--data-dir`. A clean
  install launched that way writes its DB next to the working directory.
- **Repro**:
  ```bash
  cd /home/adriel/projects/Rastro
  env -u DATABASE_URL OWNEX_DATA_DIR=/tmp/ownex_x \
    python -c "import api.main; from database.db import engine; print(engine.url)"
  # → sqlite:///./database/catseye.db   (expected: /tmp/ownex_x/database/catseye.db)
  ```
- **Mitigation today**: `run.py:52-57` sets `DATABASE_URL` before importing
  `api.main` — the supported launcher path is correct. The QA script does
  the same. Direct `api.main` import (uvicorn, IDE runners, notebooks) is
  the exposed path.
- **Observed during QA**: first run without the env override ran
  `init_db()` against the repo dev DB `database/catseye.db` (15.8 GB,
  mtime bumped). `create_all` is idempotent so no schema damage, but it
  proves the leak is real.

### BUG-2 — `economic_snapshot()["investment"]` permanently degraded

- **Where**: `cores/economy/orchestrator.py:80` calls `mgr.is_paused()`,
  but `core/investment/manager.py:66-68` defines `is_paused` as a
  `@property` → `TypeError: 'bool' object is not callable`.
- **Effect**: `_investment_side()` catches the exception and returns
  `{"available": False, "error": ...}` on **every** call →
  `economic_snapshot()["investment"]` always reports the investment
  engine as unavailable even when healthy. Log line seen on every run:
  `investment manager unavailable: 'bool' object is not callable`.
- **Repro**:
  ```python
  from core.investment.manager import InvestmentManager

  InvestmentManager().is_paused()  # TypeError: 'bool' object is not callable
  ```
- **Fix** (one char, not applied — outside Agent E ownership):
  `mgr.is_paused()` → `mgr.is_paused` at `cores/economy/orchestrator.py:80`.

## Observations (not failures)

- **Dual `PAYMENT_CONFIRMED` emission**: one verified payout emits the
  event twice — once from `PaymentTrail._emit_economic_events`
  (idempotency `trail_paid:<id>:<hash>`) and once from
  `live_pipeline.record_external_status` (idempotency `live_paid:...`).
  Dedupe is per-key, not per-payout. `capital_available()` stays correct
  (single-count via `paid_refs`/`paid_trails` identity match), but any
  downstream consumer counting `PAYMENT_CONFIRMED` events will see 2 for
  1 payout. Consider a payout-level dedupe key.
- **Concurrent-writer caveat**: guarded roots are shared with any live
  OWNEX process. During QA a `uvicorn api.main:app` + `run.py` were
  running and writing `~/.ownex/runtime/scheduler_runs.jsonl`,
  `~/.orion/settings.json`, `~/.ownex/capabilities_registry.json`,
  `recovery_history.db`, `audit.jsonl`. The script attributes changes by
  scanning for its unique markers — unattributed changes are reported as
  warnings, not failures. **For a hard isolation proof, run with no other
  OWNEX process alive.**
- **`tests/conftest.py::_guard_real_stores_untouched` flakes under a live
  backend**: the session guard fails if ANY guarded file changes during
  the pytest session — a running dev backend writes
  `scheduler_runs.jsonl` ~every minute. Observed: `pytest
  tests/test_v53_clean_install.py` → `2 passed` + teardown ERROR blaming
  `~/.ownex/runtime/scheduler_runs.jsonl` (external writer, confirmed by
  content: `execution_queue_process` job entries from the live uvicorn).
  Environmental, not a product defect; re-run with backend stopped for a
  clean session.

## Residual gaps (not covered by this gate)

- No real HTTP server / socket test — `TestClient` is in-process ASGI.
- No frontend build / Tauri shell / mobile companion.
- No live platform fetch (Algora/GitHub) — opportunity is a labeled
  fixture; `prepare_execution` clone/pytest stages are covered by
  `tests/test_e2e_income_slice.py`, not duplicated here.
- Scheduler/EventBus/RecoveryEngine background loops are not started
  (no lifespan) — boot-time health of those services needs a live-server
  probe (`/api/system/status`, `/api/health`).
- License activation flow not exercised (device login only).
- The repo `data/` dev-store tree is intentionally out of scope (same as
  conftest) — it is the live dev server's store.
