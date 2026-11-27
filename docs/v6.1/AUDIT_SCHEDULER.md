# OWNEX V6.1 Phase-1 Audit — BACKEND / SCHEDULER

**Date:** 2026-11-26 · **Auditor:** backend/scheduler subagent · **Mode:** read-only
**Live process audited:** `uvicorn api.main:app` PID 70644, started 2026-11-26 16:48 UTC, port 8000 (`/api/health` → `{"status":"ok","version":"9.0.0"}`).

---

## TL;DR — why 0 opportunities / 0 executions / 0 income

Three independent structural defects, any one of which is sufficient:

1. **ALL 38 cron-triggered scheduler jobs can never fire.** `_cron_job()` in `core/scheduler/jobs.py` passes `kwargs={...}` to `JobDefinition`, whose `__init__` has no `kwargs` parameter — it lands in `**kwargs` as a *nested* dict (`job.kwargs["kwargs"]["cron"]`). `CoreScheduler._job_next_run()` reads `job.kwargs.get("cron")` → `None` → returns `now + 3600` **recomputed every 5 s tick**, so `now >= next_run` is never true. Verified live: zero cron jobs (`pulse_*`, `vault_*`, `atlas_*`, `security_cycle_*`, `security_auto_submit`, all `direct_work`, `investment_*`, `trading_*`, `qa_*`, `evolution_*`, `knowledge_*`, `outlook_calendar_sync`, `execution_queue_retry`, `execution_queue_dlq`) appear anywhere in 20k+ ledger records across two data dirs, ever.
2. **Every fetch/discovery job that DOES run discards its results.** `api/lifespan.py::_run_job` (line ~414) returns `handler(*args)` and `CoreScheduler._fire_job` records `success` regardless — return values are never persisted. `OpportunityOrchestrator.execute_cycle` (`core/opportunity/engine.py:617-654`) explicitly produces only a *ranking* (`action_required="human_review"`, `execution_disabled_reason="platform credentials not configured"`). `prioritize_targets` (`core/opportunity/tasks.py:15-33`) is pure scoring — no I/O. Result: `cycle_opportunities` table = **0 rows** despite ~90 successful `forge_*_discover` runs.
3. **The ExecutionQueue is starved at `ready`.** `~/.ownex/execution_queue.json`: 104 items — 95 `ready`, 5 `submitted`, 2 `dead_letter`, 1 `blocked`, 1 `discovered`, **0 `queued`**. `driver.process_queue` only picks `queued`; the only `ready→queued` path is `mirror_workbank_packaged` (`core/execution_queue/mirror.py:54-61`), invoked by human-driven Work Bank packaging. `execution_queue_process` fires every 60 s and finds nothing — 11,546 ledger records of pure no-ops.

Plus a 4th, CATEYE-specific defect: `_stage_discover` crashes on an unconditional `bus.publish("discovery:completed", {...})` — positional dict against `publish(event_type, **payload)` (`cores/events/event_bus.py:184`) → `TypeError: publish() takes 2 positional arguments but 3 were given`. 45/90 `cateye_discover` runs failed with exactly this error; last target row created **2026-10-20** (726 targets, all `active=1`, none new in >5 weeks).

---

## 1. Scheduler — STATUS: RUNNING (interval jobs) / DEAD (all cron jobs)

Two schedulers coexist:

| Component | File | Role | Status |
|---|---|---|---|
| `ScanScheduler` | `api/scheduler.py:147-325` | Legacy 30-min pipeline loop (discover→recon→hypothesis→auto_validate→promote→validate→report→ai_bounty), started by `_init_scheduler`/`_start_scheduler` in `api/lifespan.py:259-273` | RUNNING (started in lifespan Phase 4) |
| `CoreScheduler` | `core/scheduler/scheduler.py:23-204` | Job registry + 5 s tick loop + flock + JSONL ledger; jobs from app manifests + `core/scheduler/jobs.py::get_all_jobs()` registered in `api/lifespan.py:323-454` | RUNNING — ledger proves it fires |

**Boot path verified:** `api/main.py:296` schedules `run_background_init` → `api/lifespan.py` Phase 4 `_init_scheduler` (line 66) + `_start_scheduler` (line 67) + `_init_orion_platform` (line 78) + `_start_orion_scheduler` (line 93). No env flag gates these off. `/api/health` OK; scheduler status endpoints require auth (`401`).

**Ledger evidence** (`~/.ownex/runtime/scheduler_runs.jsonl`, 17,857 lines, mtime 16:53 today — actively appended):

- `execution_queue_process`: 11,546 records, every ~60 s, last 16:53:54 — RUNNING but no-op (0 queued items).
- `loop:ownex:pulse`: 2,192 records — RUNNING (loop engine, `core/loop/engine.py:105`).
- `cateye_promote` 1,005 · `cateye_hypothesis` 652 · `security_bounty_coordinator` 652 · `cateye_auto_validate` 276 · `cateye_recon` 89 · `cateye_discover` 90 (45 failed) · `cateye_report` 90 — interval jobs DO fire.
- **38 distinct job_ids total; every single one is interval-triggered.** Zero cron jobs have ever produced a record in either `~/.ownex/runtime/` (17.8k lines) or `data/runtime/` (2.3k lines, last write Oct 29).

**Cron bug — root cause (verified by execution):**

```
$ .venv/bin/python -c "...get_all_jobs()['vault']..."
vault job kwargs: {'kwargs': {'cron': '0 */2 * * *', 'args': []}}
cron= None   →   _job_next_run returns now+3600 forever
```

`core/scheduler/jobs.py:38-46` (`_cron_job`) calls `JobDefinition(..., kwargs={"cron":..., "args":...})`; `core/interfaces/scheduler.py:11-25` `__init__` has no `kwargs` param → nested under `job.kwargs["kwargs"]`. `_job_next_run` (`core/scheduler/scheduler.py:100-111`) reads `job.kwargs.get("cron")` → empty → `return now + job.seconds if job.seconds > 0 else now + 3600`. Since `seconds=0` for cron jobs, next_run is always 1 h in the future from *each* evaluation → never due. Secondary bug: `job.kwargs.get("args")` in `_run_job` (`api/lifespan.py:402`) is also nested → cron handlers would receive `args=[]` even if they fired.

**Uptime caveat:** ledger shows the backend runs intermittently — daily record counts: Nov 23: 3,278 → Nov 24: 357 → **gap Nov 25: 0** → Nov 26: 59. Interval jobs with `seconds≥900` also starve on short uptimes (first sight sets `last_run=now`, `scheduler.py:168-170`). `live_pipeline_scan` (interval 21600 s) has **zero records ever** — likely never survived a 6 h continuous uptime, or was never reached in registration.

## 2. Fetchers / discovery — STATUS: RUNNING-but-DISCARDED (forge/security interval jobs) / DEAD (all cron fetch jobs) / DEGRADED (bounty_scraper)

- **Forge adapters** (`core/opportunity/adapters/forge/*.py`): `forge_opencollective_discover`, `_projects`, `algora`, `superteam`, `github_sponsors`, `freelancer`, `issuehunt`, `opire` — 90 records each, last 2026-11-24 17:32, all `success`. But `fetch_opportunities()` only *returns* `list[dict]`; `_run_job` discards it. `cycle_opportunities` = 0 rows. `program_candidates.json` (2.6 MB, 2,415 programs) last written **Nov 8** — stale.
- **Security adapters** (`cores/opportunity/adapters/security/*.py` — hackerone, bugcrowd, intigriti, yeswehack, immunefi, synack, cantina, sherlock, code4rena, codehawks): interval 7200 s jobs; only `security_hackerone_discover` appears in ledger — **2 records ever, last Nov 7 23:46**. HackerOne adapter itself is functional design (public `bounty-targets-data` JSON, auth optional — `hackerone.py:81-139`), but results are discarded like forge.
- **Pulse adapters** (outlier, mindrift, dataannotation, remotasks, freelancer_microtask, linkedin_easyapply, opyre): **all cron → never ran. Ever.**
- **`ScanScheduler._stage_discover`** → `cores.bounty_scraper.get_bounty_scraper().scrape_with_changes`: targets table last insert **2026-10-20**; `programs` table = 0 rows. Aug-25 log (`logs/ownex-api.log`) shows the scrapers hitting HTTP 404/400/403 across Bugcrowd/Intigriti/YesWeHack/HackerOne/OpenBugBounty — and the stage now *additionally* dies on the `bus.publish` TypeError described above.
- **`live_pipeline_scan`** → `cores/opportunity/live_pipeline.py:1231 scheduled_live_scan`: zero ledger records. `live_opportunities.json` = `{"items": []}` (rewritten 16:49 today by store init, not by a scan).
- **Work Bank / direct-work cron jobs** (`work_bank_daily_cycle`, `autonomous_discovery_research`, `market_evolution_daily`, `meta_source_discovery_daily`, `daily_delivery_preparation`, `daily_task_refresh`): all cron → dead. `workbank.json` last write Nov 24 00:52.

## 3. ExecutionQueue — STATUS: RUNNING driver / STARVED queue

`~/.ownex/execution_queue.json` (mtime Nov 24 17:32): 104 items.

| State | Count |
|---|---|
| ready | 95 |
| submitted | 5 |
| dead_letter | 2 |
| blocked | 1 |
| discovered | 1 |
| **queued** | **0** |

- `execution_queue_process` (interval 60 s, `core/scheduler/jobs.py:736-743` → `core/execution_queue/driver.py:19-48`): fires constantly, always returns `{"processed": 0}`.
- `execution_queue_retry` (`*/15 * * * *`) and `execution_queue_dlq` (`0 * * * *`): cron → **dead** (same kwargs bug).
- `ready→queued` requires `mirror_workbank_packaged()` (`core/execution_queue/mirror.py:54`), called only from human Work Bank packaging flow — by design gated on human approval (`engine.py:642-644`: "delivery requires human approval"). Nothing autonomous ever enqueues.
- Store has **two parallel implementations**: `core/execution_queue.py` (115 lines, `ExecutionQueueStore`) and `core/execution_queue/models.py` — driver/mirror import from `core.execution_queue` package (`models`), while `mirror.py:23` imports `from core.execution_queue import ExecutionQueueStore` — potential split-brain; both resolve to `data/execution_queue.json` vs `OWNEX_DATA_DIR` paths depending on env. Worth flagging for the integration auditor.

## 4. Workers / agents — STATUS: RUNNING (registered) / IDLE (no work)

- `cores/agents/__init__.py:69-86 start_all_agents()`: 8 agents (coordinator, research, validator, exploit, documentation, strategy, memory, financial) — started in lifespan Phase 4 (`_init_agents`, line 68). Boot logs confirm `All agents stopped` cleanly on shutdown; no crash evidence.
- `security_bounty_coordinator` (`cores/agents/bounty_coordinator.py`): interval 900 s, 652 records, last Nov 24 18:08 — fires, but its input (`program_candidates.json`) is stale since Nov 8 and it only *queues* bounties into its own PriorityQueue; execution still requires credentials + human gate.
- Loop engines (`core/loop/`): `loop:ownex:pulse` firing every ~60 s (2,192 records); `loop:ownex:forge` only 2 records ever.
- EventBus: functional (publish kwargs path used by `_copilot_hook` works; the positional-dict path in `_stage_discover` does not).

## 5. Boot path — STATUS: VERIFIED, no gating flags

`api/main.py:255-300` lifespan → `run_background_init` (`api/lifespan.py:25-104`) runs all phases unconditionally; `_async_defer` has 20 s timeout per init. No `DISABLE_*`/feature env gates found on scheduler/agents/fetchers. The only env knob seen: `CATEYE_SYNC_INTERVAL` for the financial scheduler (`api/lifespan.py:632`).

**Caveat — crash-looping duplicate launches:** `logs/cateye.log` shows repeated `[Errno 98] address already in use` on 127.0.0.1:8000 (16:22, 16:24, 16:25, 16:26, 16:30, 16:56, 17:01…) — the desktop launcher keeps spawning API instances that die on bind *after* Phase-1 BG-INIT. Only the 16:48 process survived; earlier losers may have briefly held scheduler locks (`~/.ownex/runtime/scheduler_locks/`).

## Component scorecard

| Component | Status | Key evidence |
|---|---|---|
| CoreScheduler loop + ledger | RUNNING | `~/.ownex/runtime/scheduler_runs.jsonl` appended 16:53 today; `core/scheduler/scheduler.py:159-177` |
| Cron jobs (38 of 64 registered) | **NEVER FIRED — structural bug** | `job.kwargs == {'kwargs': {...}}`; `_job_next_run` → `now+3600` forever; 0 records in 20k lines |
| Interval fetch jobs (forge/security) | RUNNING but results discarded | 90× `success` each; `api/lifespan.py:398-416` drops return; `cycle_opportunities`=0 |
| `ScanScheduler` pipeline | RUNNING, degraded | `cateye_discover` 45/90 failed on `bus.publish` TypeError; targets stale since Oct 20 |
| ExecutionQueue driver | RUNNING no-op | 0 `queued` items; retry/DLQ jobs dead (cron) |
| Agents / loop engines | RUNNING, idle | `start_all_agents` OK; `loop:ownex:pulse` 2,192 runs |
| Boot/lifespan | OK | `api/lifespan.py:66-93`; no env gates |

## Single most likely reason for "0 opportunities, 0 executions, 0 income"

**The cron-kwargs nesting bug (`core/scheduler/jobs.py:44` + `core/interfaces/scheduler.py`) makes every scheduled fetch/score/submit job unreachable, while the interval fetch jobs that do run throw away their results — so the system burns CPU cycling empty queues and the only persistence paths (targets via `bounty_scraper`, workbank via human action) have been stale for weeks.** Fix order suggestion: (1) unwrap `job.kwargs.get("kwargs", job.kwargs)` or fix `_cron_job` to pass `cron=`/`args=` as real kwargs; (2) persist fetch results (write `CycleOpportunity`/live store inside handlers or capture `_run_job` return); (3) fix `bus.publish` call sites in `api/scheduler.py:476-521` to use kwargs; (4) decide who autonomously moves `ready→queued` or accept the human gate explicitly.
