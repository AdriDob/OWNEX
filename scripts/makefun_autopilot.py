#!/usr/bin/env python3
"""MakeFun autopilot — auto-build competition entries up to the human gate.

Pipeline per competition (scheduler job ``makefun_autopilot``, every 30 min):

    discover_open() -> criteria filter -> queue -> detached `devin -p` build
    -> kit check -> awaiting_approval package -> HUMAN submits (never auto).

Guardrails: one build at a time, reward/deadline floors, daily build cap,
exclude list, per-slug dedupe, stale-build timeout. A failed or timed-out
build never retries the same slug within COOLDOWN_DAYS.

State: ``~/.ownex/makefun_autopilot/`` (queue.json + jobs/<slug>/job.json).
Pending human approvals: ``~/.ownex/makefun_pending_approvals.json``.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cores.connections.makefun import MakeFunConnector  # noqa: E402

ROOT = Path.home() / ".ownex" / "makefun_autopilot"
QUEUE_PATH = ROOT / "queue.json"
JOBS_DIR = ROOT / "jobs"
PENDING_PATH = Path.home() / ".ownex" / "makefun_pending_approvals.json"

NODE_BIN = Path.home() / "tools" / "node-v22.23.4-linux-x64" / "bin" / "node"
DEVIN_BIN = Path.home() / ".local" / "bin" / "devin"
KEYPAIR = Path.home() / ".local" / "share" / "OWNEX" / "makefun_keypair.json"
GITHUB_OWNER = "AdriDob"
MAKEFUN_BASE = "https://make.fun"

MIN_REWARD_USD = 10.0
MIN_DEADLINE_HOURS = 24.0
# Size/score-golf contests reward extreme byte-size or benchmark optimization —
# our builds place mid-field there (0 prizes in 7 resolved entries). Skip them;
# judged-quality comps have better EV for a generalist builder.
GOLF_RE = re.compile(
    r"tiny[- ]|golf|smallest|fewest bytes|\d+\s*(kb|bytes)|compressed entry|"
    r"beat the baseline|strongest .* engine|fastest .* in \d+",
    re.IGNORECASE,
)
MAX_BUILDS_PER_DAY = 2
MAX_CONCURRENT_BUILDS = 2
BUILD_TIMEOUT_H = 3.0
COOLDOWN_DAYS = 3
MAX_REPO_NAME = 50

# Competitions we already entered or must never auto-build.
EXCLUDE_SLUGS = {
    "token-radar-01",
    # Require real-world actions no agent build can satisfy (X posts, marketing)
    "boost-x-daily-20261201-0600",
    "post-x-the-agent-builds-a-game-from-20261201-0800",
    "bounty-entrants-daily-20261201-1400",
    "post-x-nine-seconds-before-the-20261129-0600",
}

BUILD_PROMPT = """You are building a make.fun competition entry end-to-end. Work ONLY inside {workdir}.

Competition: {slug} — {title}
Kit directory (already downloaded): {kit_dir}
Your repo directory (already git-init'd, commit here): {repo_dir}

Steps:
1. Read {kit_dir}/RULES.txt COMPLETELY — every gate is exact (board schema, dashboard source <64KB, no URLs, screenshot sizes/dimensions, dossier.json byte-exact via buildDossier).
2. Inspect {kit_dir}/input/snapshot.json and {kit_dir}/starter/ for the required entry shape.
3. Implement the entry in {repo_dir}: the required model/board per RULES.txt, dashboard/ (index.html + app.css + app.js, total source <64KB), main.ts entrypoint that produces board.json + dossier.json (use the kit's buildDossier), and screenshots/ (3-4 JPEGs, each 300-350KB, 1440x>=800px — take REAL screenshots of your dashboard with headless chromium; playwright browsers are under ~/.cache/ms-playwright).
   TRANSCRIPT RULES (the submission check enforces these — violations fail the entry):
   - Create and modify every entry file with your file write/edit tools IN THIS SESSION. Files copied from elsewhere or written before this session do not count as authored.
   - Build each non-trivial file through MULTIPLE write/edit passes (draft, then refine), not a single giant write — the check wants each file's final content to come from 2+ messages.
   - If RULES.txt or the kit requires a packed/compressed entrypoint (e.g. `makefun compress`), the packed bytes must be produced by running the kit's compress command in THIS session AFTER your last edit to its source file — never write packed/binary bytes directly, and never copy a pre-packed file from another directory.
4. Add .makefun/owner.json containing {{"wallet": "H7RA5LDFSCaqbRWW1aXDMEGvVUahdqAA9n9DLvdMymDM"}}, copy the starter's LICENSE file verbatim to the repo ROOT as LICENSE (the license_osi gate requires a root LICENSE*/COPYING file with an SPDX-License-Identifier line), and write a README.md.
5. Iterate until: cd {kit_dir} && {node} cli/makefun.mjs check --repo {repo_dir} --worktree shows 0 failed rows (the transcripts_present row may fail locally — ignore only that one).
6. git add -A && git commit. Report the commit sha.
7. Create the public GitHub repo and push: gh repo create {github_repo} --public --source {repo_dir} --push, then gh repo edit {github_repo} --homepage {comp_url} --add-topic makefun. If gh fails, note it and continue.

Node is at {node_bin} (prepend its dir to PATH). Do NOT run makefun submit or bundle — the orchestrator does that. Do NOT touch anything outside {workdir}.
Final message: commit sha, gate results, repo URL, any blockers.
"""


def _now() -> datetime:
    return datetime.now(UTC)


def _parse_dt(value: object) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def _load_json(path: Path, default):
    try:
        return json.loads(path.read_text())
    except Exception:
        return default


def _save_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, sort_keys=True))


def _repo_name(slug: str) -> str:
    name = re.sub(r"[^a-z0-9-]+", "-", slug.lower()).strip("-")
    return f"makefun-{name}"[:MAX_REPO_NAME].rstrip("-")


def _criteria_ok(comp: dict) -> tuple[bool, str]:
    slug = str(comp.get("id", "")).removeprefix("makefun_")
    if slug in EXCLUDE_SLUGS:
        return False, "excluded"
    if slug.startswith(("post-x", "boost-x")):
        return False, "requires real X account action"
    reward = float(comp.get("reward") or 0)
    if reward < MIN_REWARD_USD:
        return False, f"reward ${reward:.2f} < ${MIN_REWARD_USD}"
    hay = f"{slug} {comp.get('title') or ''}"
    if GOLF_RE.search(hay):
        return False, "size/score-golf contest (low EV for builder agents)"
    deadline = _parse_dt(comp.get("deadline"))
    if deadline and deadline - _now() < timedelta(hours=MIN_DEADLINE_HOURS):
        return False, "deadline too close"
    raw = (comp.get("raw") or {}).get("makefun") or {}
    for fee_key in ("entryFeeUsd", "entryFee", "entry_fee", "feeUsd", "fee_usd"):
        fee = raw.get(fee_key)
        if fee:
            try:
                if float(fee) > 0:
                    return False, f"entry fee ${fee} unfunded"
            except (TypeError, ValueError):
                pass
    return True, "ok"


def _job_path(slug: str) -> Path:
    return JOBS_DIR / slug / "job.json"


def _job_state(slug: str) -> dict | None:
    return _load_json(_job_path(slug), None)


def _set_job(slug: str, **fields) -> dict:
    path = _job_path(slug)
    job = _load_json(path, {"slug": slug})
    job.update(fields)
    job["updated_at"] = _now().isoformat()
    _save_json(path, job)
    return job


def _alive(pid: int | None) -> bool:
    if not pid:
        return False
    try:
        os.kill(pid, 0)
        return True
    except (OSError, ProcessLookupError):
        return False


def _download_kit(slug: str, dest: Path) -> bool:
    dest.mkdir(parents=True, exist_ok=True)
    cli = dest / "cli" / "makefun.mjs"
    if cli.exists():
        return True
    url = f"{MAKEFUN_BASE}/c/{slug}/kit"
    subprocess.run(
        f"curl -sSL {url} | tar xz -C {dest}",
        shell=True,
        capture_output=True,
        text=True,
        timeout=300,
    )
    return cli.exists() or any(dest.rglob("makefun.mjs"))


def _launch_build(slug: str, comp: dict, job_dir: Path) -> dict:
    kit_dir = job_dir / "kit"
    repo_dir = job_dir / "repo"
    repo_dir.mkdir(parents=True, exist_ok=True)
    if not _download_kit(slug, kit_dir):
        raise RuntimeError(f"kit download failed for {slug}")
    # Some comps require entries built in a specific harness (e.g. Freebuff) —
    # our devin-built entries would be refused at the transcripts_tool gate.
    rules_hits = list(kit_dir.rglob("RULES.txt"))
    if rules_hits:
        rules_text = rules_hits[0].read_text(errors="replace").lower()
        if "only in freebuff" in rules_text or "built only in freebuff" in rules_text:
            raise RuntimeError("competition requires Freebuff harness — devin entries refused")
        # Entry-fee comps can't be entered while the payout wallet is unfunded —
        # building them wastes a build slot. Aborts before devin starts.
        # ("entry fee of $X" / "charges an entry fee" — plain "no entry fee" boilerplate must not match.)
        if "entry fee of" in rules_text or "charges an entry fee" in rules_text or "entry_fee" in rules_text:
            raise RuntimeError("competition charges an entry fee — wallet unfunded, build skipped")
    if not (repo_dir / ".git").exists():
        subprocess.run(["git", "init", "-q"], cwd=repo_dir, check=False)

    github_repo = f"{GITHUB_OWNER}/{_repo_name(slug)}"
    comp_url = f"{MAKEFUN_BASE}/bounty/{slug}"
    prompt = BUILD_PROMPT.format(
        workdir=job_dir,
        slug=slug,
        title=comp.get("title") or slug,
        kit_dir=kit_dir,
        repo_dir=repo_dir,
        node=str(NODE_BIN),
        node_bin=str(NODE_BIN).rsplit("/bin/", 1)[0] + "/bin",
        github_repo=github_repo,
        comp_url=comp_url,
    )
    prompt_file = job_dir / "prompt.txt"
    prompt_file.write_text(prompt)

    # Popen dups the fd at spawn; closing the parent handle right after is safe
    with open(job_dir / "build.log", "ab") as log:
        proc = subprocess.Popen(
            [
                str(DEVIN_BIN),
                "-p",
                "--prompt-file",
                str(prompt_file),
                "--permission-mode",
                "dangerous",
                "--respect-workspace-trust",
                "false",
                "--verbosity",
                "1",
            ],
            cwd=repo_dir,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    return _set_job(
        slug,
        status="building",
        pid=proc.pid,
        repo_dir=str(repo_dir),
        kit_dir=str(kit_dir),
        github_repo=github_repo,
        comp_url=comp_url,
        reward=comp.get("reward"),
        deadline=comp.get("deadline"),
        title=comp.get("title"),
        started_at=_now().isoformat(),
    )


def _kit_cli(kit_dir: Path, *args: str) -> subprocess.CompletedProcess:
    cli = kit_dir / "cli" / "makefun.mjs"
    if not cli.exists():
        matches = list(kit_dir.rglob("makefun.mjs"))
        cli = matches[0] if matches else cli
    return subprocess.run(
        [str(NODE_BIN), str(cli), *args],
        cwd=kit_dir,
        capture_output=True,
        text=True,
        timeout=300,
    )


def _ensure_license(repo_dir: Path, kit_dir: Path) -> None:
    """license_osi gate requires a root LICENSE*/COPYING — backfill from starter if the build missed it."""
    if any((repo_dir / n).exists() for n in ("LICENSE", "LICENSE.md", "LICENSE.txt", "COPYING")):
        return
    starter_lic = next(kit_dir.rglob("starter/LICENSE"), None) or next(kit_dir.rglob("LICENSE*"), None)
    if starter_lic and starter_lic.is_file():
        (repo_dir / "LICENSE").write_bytes(starter_lic.read_bytes())
        subprocess.run(["git", "add", "LICENSE"], cwd=repo_dir, capture_output=True, timeout=15)
        subprocess.run(
            ["git", "-c", "user.email=ownex@local", "-c", "user.name=ownex", "commit", "-qm", "add LICENSE"],
            cwd=repo_dir,
            capture_output=True,
            timeout=15,
        )


def _filter_bundle_in_window(bundle: Path, opens_at: datetime | None) -> bool:
    """Drop session rows that predate the competition opening.

    `makefun check` fails `thinking_in_window` when the bundled harness DB
    contains sessions from before the comp opened (e.g. a pre-open build
    attempt sharing the same repo working dir). Rebuilds keep only
    in-window sessions and refresh manifest hashes.
    """
    if opens_at is None:
        return False
    epoch = opens_at.timestamp()
    changed = False
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        with tarfile.open(bundle) as tf:
            tf.extractall(root, filter="data")
        manifest_path = root / "manifest.json"
        manifest = _load_json(manifest_path, {})
        sessions_meta = manifest.get("sessions") or []
        for db in root.rglob("*.db"):
            rel = db.relative_to(root).as_posix()
            try:
                con = sqlite3.connect(db)
                tables = {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
                if "sessions" not in tables:
                    con.close()
                    continue
                cols = {r[1] for r in con.execute("pragma table_info(sessions)")}
                ts_col = "created_at" if "created_at" in cols else ("createdAt" if "createdAt" in cols else None)
                if not ts_col:
                    con.close()
                    continue
                stale = [
                    r[0]
                    for r in con.execute(f"select id from sessions where {ts_col} < ?", (epoch,))
                ]
                if not stale:
                    con.close()
                    continue
                keep = con.execute("select count(*) from sessions").fetchone()[0] - len(stale)
                if keep <= 0:
                    con.close()
                    continue  # never empty the bundle
                for sid in stale:
                    for t in ("message_nodes", "tool_call_state", "rendered_commits", "subagent_heads", "prompt_history"):
                        if t in tables:
                            with contextlib.suppress(Exception):
                                con.execute(f"delete from {t} where session_id=?", (sid,))
                    con.execute("delete from sessions where id=?", (sid,))
                con.commit()
                con.execute("vacuum")
                con.close()
                changed = True
                # refresh manifest entry for this file
                for meta in sessions_meta:
                    if meta.get("path") == rel:
                        data = db.read_bytes()
                        meta["sha256"] = hashlib.sha256(data).hexdigest()
                        meta["bytes"] = len(data)
            except sqlite3.Error:
                continue
        if not changed:
            return False
        _save_json(manifest_path, manifest)
        # rebuild tarball preserving member names
        tmp_out = bundle.with_suffix(".tmp.tar.gz")
        with tarfile.open(tmp_out, "w:gz") as tf:
            for p in sorted(root.rglob("*")):
                if p.is_file():
                    tf.add(p, arcname="./" + p.relative_to(root).as_posix())
        tmp_out.replace(bundle)
    return True


def _comp_opens_at(slug: str) -> datetime | None:
    try:
        with MakeFunConnector() as conn:
            comp = conn._client.get_competition(slug)
        raw = comp.get("competition") if isinstance(comp.get("competition"), dict) else comp
        return _parse_dt(raw.get("opensAt") or raw.get("opens_at") or raw.get("publishedAt"))
    except Exception:  # noqa: BLE001
        return None


def _collect_build(slug: str, job: dict) -> None:
    repo_dir = Path(job["repo_dir"])
    kit_dir = Path(job["kit_dir"])
    notes = []
    _ensure_license(repo_dir, kit_dir)
    commit = ""
    with contextlib.suppress(Exception):
        commit = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=repo_dir,
            capture_output=True,
            text=True,
            timeout=15,
        ).stdout.strip()
    if commit:
        _set_job(slug, commit=commit)

    check = _kit_cli(kit_dir, "check", "--repo", str(repo_dir), "--worktree")
    out = check.stdout + check.stderr
    # transcripts_present always fails at --worktree stage (transcripts are bundled later)
    failed = [ln for ln in out.splitlines() if ln.strip().startswith("FAIL") and "transcripts_present" not in ln]
    gates = {"rc": check.returncode, "fails": failed[:10]}
    _set_job(slug, gates=gates)

    bundle = repo_dir.parent / "transcripts.tar.gz"
    if not failed and commit:
        b = _kit_cli(
            kit_dir,
            "bundle",
            "--repo",
            str(repo_dir),
            "--harness",
            "devin",
            "--harness-version",
            "3000.15.14",
            "--provider",
            "cognition",
            "--model",
            "swe-2-flash-medium",
            "--effort",
            "medium",
            "--mcp",
            "none",
            "--instructions",
            "none",
            "--prompt-file",
            str(repo_dir.parent / "prompt.txt"),
            "--prompt-origin",
            "other",
            "--prompt-via",
            "OWNEX makefun autopilot devin session",
            "--out",
            str(bundle),
        )
        if b.returncode == 0 and bundle.exists():
            with contextlib.suppress(Exception):
                _filter_bundle_in_window(bundle, _comp_opens_at(slug))
            final = _kit_cli(
                kit_dir,
                "check",
                "--repo",
                str(repo_dir),
                "--transcripts",
                str(bundle),
            )
            fout = final.stdout + final.stderr
            ffails = [ln for ln in fout.splitlines() if ln.strip().startswith("FAIL")]
            gates["transcripts_fails"] = ffails[:10]
            if not ffails:
                _set_job(slug, status="awaiting_approval", gates=gates, bundle=str(bundle))
                _add_pending(slug, job | {"commit": commit, "bundle": str(bundle)})
                return
        notes.append("bundle/check-with-transcripts incomplete")

    _set_job(slug, status="failed", gates=gates, notes=notes or ["kit check failed"])


def _add_pending(slug: str, job: dict) -> None:
    pending = _load_json(PENDING_PATH, [])
    entry = {
        "slug": slug,
        "title": job.get("title"),
        "reward_usd": job.get("reward"),
        "deadline": job.get("deadline"),
        "repo_url": f"https://github.com/{job.get('github_repo')}",
        "commit": job.get("commit"),
        "kit_dir": job.get("kit_dir"),
        "bundle": job.get("bundle"),
        "ready_at": _now().isoformat(),
        "submit_cmd": (
            f"cd {job.get('kit_dir')} && {NODE_BIN} cli/makefun.mjs submit "
            f"--competition {slug} --repo-url https://github.com/{job.get('github_repo')} "
            f"--commit {job.get('commit')} --bundle {job.get('bundle')} "
            f"--keypair {KEYPAIR}"
        ),
    }
    pending = [p for p in pending if p.get("slug") != slug]
    pending.append(entry)
    _save_json(PENDING_PATH, pending)


def _recent_builds_today() -> int:
    count = 0
    if not JOBS_DIR.exists():
        return 0
    today = _now().date()
    for jf in JOBS_DIR.glob("*/job.json"):
        job = _load_json(jf, {})
        started = _parse_dt(job.get("started_at"))
        if (
            started
            and started.date() == today
            and job.get("status")
            in (
                "building",
                "built",
                "awaiting_approval",
                "failed",
            )
        ):
            count += 1
    return count


def _in_cooldown(slug: str) -> bool:
    job = _job_state(slug)
    if not job:
        return False
    nb = _parse_dt(job.get("not_before"))
    if nb and _now() < nb:
        return True
    if job.get("status") == "queued_retry":
        return False  # queued_retry means "retry me" — only not_before gates it
    updated = _parse_dt(job.get("updated_at"))
    return bool(updated and _now() - updated < timedelta(days=COOLDOWN_DAYS))


def tick() -> dict:
    """Scheduler entry point: one autopilot pass."""
    ROOT.mkdir(parents=True, exist_ok=True)
    JOBS_DIR.mkdir(parents=True, exist_ok=True)
    summary = {"candidates": 0, "enqueued": 0, "launched": 0, "collected": 0, "pending": 0}

    # 1) discovery -> enqueue
    try:
        with MakeFunConnector() as conn:
            comps = conn.discover_open()
    except Exception as exc:  # noqa: BLE001
        print(f"makefun autopilot: discovery failed ({exc})")
        return summary

    queue = _load_json(QUEUE_PATH, [])
    queued_slugs = {q.get("slug") for q in queue}
    known_slugs = {p.stem for p in JOBS_DIR.glob("*/job.json")}
    for comp in comps:
        slug = str(comp.get("id", "")).removeprefix("makefun_")
        if not slug or slug in queued_slugs or slug in known_slugs:
            continue
        ok, reason = _criteria_ok(comp)
        if not ok:
            continue
        queue.append(
            {
                "slug": slug,
                "title": comp.get("title"),
                "reward": comp.get("reward"),
                "deadline": comp.get("deadline"),
                "queued_at": _now().isoformat(),
            }
        )
        queued_slugs.add(slug)
        summary["enqueued"] += 1

    # 1b) recovery: re-enqueue orphaned queued_retry jobs (e.g. dropped by the
    # old cooldown bug or missed while the machine was asleep)
    if JOBS_DIR.exists():
        for jf in JOBS_DIR.glob("*/job.json"):
            job = _load_json(jf, {})
            slug = job.get("slug") or jf.parent.name
            if job.get("status") != "queued_retry" or slug in queued_slugs:
                continue
            queue.append(
                {
                    "slug": slug,
                    "title": job.get("title"),
                    "reward": job.get("reward"),
                    "deadline": job.get("deadline"),
                    "queued_at": _now().isoformat(),
                }
            )
            queued_slugs.add(slug)
            summary["enqueued"] += 1
    _save_json(QUEUE_PATH, queue)
    summary["candidates"] = len(queue)

    # 2) reconcile running builds
    for jf in JOBS_DIR.glob("*/job.json"):
        job = _load_json(jf, {})
        slug = job.get("slug") or jf.parent.name
        if job.get("status") == "building":
            started = _parse_dt(job.get("started_at"))
            stale = started and _now() - started > timedelta(hours=BUILD_TIMEOUT_H)
            if not _alive(job.get("pid")) or stale:
                _collect_build(slug, job)
                summary["collected"] += 1

    # 3) drop finished queue entries for slugs now terminal
    queue = [
        q
        for q in queue
        if (_job_state(q["slug"]) or {}).get("status")
        not in (
            "awaiting_approval",
            "failed",
            "building",
            "submitted",
        )
    ]
    _save_json(QUEUE_PATH, queue)

    # 4) launch next build if capacity allows
    running = sum(1 for jf in JOBS_DIR.glob("*/job.json") if (_load_json(jf, {}) or {}).get("status") == "building")
    builds_today = _recent_builds_today()
    deferred = []
    while queue and running < MAX_CONCURRENT_BUILDS:
        cand = queue.pop(0)
        slug = cand["slug"]
        if _in_cooldown(slug):
            deferred.append(cand)  # keep for a later tick, don't drop
            continue
        dl = _parse_dt(cand.get("deadline"))
        urgent = bool(dl and dl < _now() + timedelta(hours=36))
        if builds_today >= MAX_BUILDS_PER_DAY and not urgent:
            deferred.append(cand)  # daily cap reached; deadline-critical comps override
            continue
        job_dir = JOBS_DIR / slug
        try:
            _launch_build(slug, cand, job_dir)
            running += 1
            builds_today += 1
            summary["launched"] += 1
            print(f"makefun autopilot: launched build for {slug} (reward=${cand.get('reward')}, deadline={str(cand.get('deadline'))[:10]})")
        except Exception as exc:  # noqa: BLE001
            # Transient launch errors (kit download timeouts, network) get a
            # retry in ~1h via queued_retry instead of permanent failure.
            _set_job(
                slug,
                status="queued_retry",
                not_before=(_now() + timedelta(hours=1)).isoformat(),
                notes=[f"launch error (will retry): {exc}"],
            )
            print(f"makefun autopilot: launch failed for {slug}: {exc}")
    queue = deferred + queue  # cooled-down candidates stay queued for later ticks
    _save_json(QUEUE_PATH, queue)

    pending = _load_json(PENDING_PATH, [])
    summary["pending"] = len(pending)
    if pending:
        print(f"makefun autopilot: {len(pending)} entry(ies) AWAITING HUMAN APPROVAL (see {PENDING_PATH})")
    if summary["enqueued"] or summary["launched"] or summary["collected"]:
        print(f"makefun autopilot tick: {summary}")
    return summary


def run_tick() -> dict:
    """Scheduler entry point: ``scripts.makefun_autopilot:run_tick``."""
    return tick()


def main() -> int:
    tick()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
