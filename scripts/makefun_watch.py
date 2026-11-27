#!/usr/bin/env python3
"""MakeFun opportunity watch — flags NEW or high-value open competitions.

Diffs the live open-competition list against a seen-state file and prints
comps that are new since last run, or worth attention (reward >= threshold,
non-text harness, or few submissions = less competition). Also tracks our
submitted entries' dev judging record via the kit CLI.

Usage:
    python scripts/makefun_watch.py [--min-reward 10] [--all]

State: ~/.ownex/makefun_watch_state.json (slug -> first_seen),
       ~/.ownex/makefun_submissions_state.json (submission snapshots).
Designed to run from cron / the OWNEX scheduler; exits 0 always, prints
human-readable lines only when something is worth attention (or --all).
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cores.connections.makefun import MakeFunConnector  # noqa: E402

STATE_PATH = Path.home() / ".ownex" / "makefun_watch_state.json"
SUB_STATE_PATH = Path.home() / ".ownex" / "makefun_submissions_state.json"
JOKE_SUBS_THRESHOLD = 500  # comps with fewer submissions are less crowded

# Entries we submitted — watched for judging progress each run.
# The dev rate only shows via the kit CLI (`makefun status`), so each tracked
# submission names the competition kit directory that submitted it.
NODE_BIN = Path.home() / "tools" / "node-v22.23.4-linux-x64" / "bin" / "node"
TRACKED_SUBMISSIONS = {
    "01a21baf-7dce-715f-80f8-2be56655f575": {
        "label": "token-radar-01 v3",
        "kit": Path.home() / "projects" / "token-radar-01" / "token-radar-01-kit",
    },
}


def _cli_judge_snapshot(submission_id: str, kit_dir: Path) -> dict:
    """Parse `makefun status --submission <id>` for the dev judging record."""
    cli = kit_dir / "cli" / "makefun.mjs"
    proc = subprocess.run(
        [str(NODE_BIN), str(cli), "status", "--submission", submission_id],
        cwd=kit_dir,
        capture_output=True,
        text=True,
        timeout=90,
    )
    out = proc.stdout + proc.stderr
    snap: dict = {}
    m = re.search(r"(\d+) won, (\d+) drawn, (\d+) lost of (\d+) games", out)
    if m:
        snap.update(wins=int(m[1]), draws=int(m[2]), losses=int(m[3]), matches=int(m[4]))
    r = re.search(r"provisional rate ([0-9.]+)", out)
    if r:
        snap["rate"] = float(r[1])
    j = re.search(r"judge:\s*(\w+)", out)
    if j:
        snap["judge_state"] = j[1]
    if proc.returncode != 0 and not snap:
        raise RuntimeError(f"makefun status rc={proc.returncode}: {out[-200:]}")
    return snap


def _load_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text())
    except Exception:
        return {}


def _load_state() -> dict[str, str]:
    try:
        return json.loads(STATE_PATH.read_text())
    except Exception:
        return {}


def _save_state(state: dict[str, str]) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(state, indent=1, sort_keys=True))


def watch(min_reward: float = 10.0, show_all: bool = False) -> dict:
    """Core watch logic; returns a summary dict (scheduler-safe, no argv)."""
    with MakeFunConnector() as conn:
        comps = conn.discover_open()

    now = datetime.now(UTC).isoformat()
    state = _load_state()
    fresh: list[str] = []
    notable: list[str] = []
    new_high_value: list[str] = []

    for x in comps:
        slug = x["id"].removeprefix("makefun_")
        m = (x.get("raw") or {}).get("makefun") or {}
        reward = float(x.get("reward") or 0)
        subs = int(m.get("submissionCount") or 0)
        harness = str(m.get("harnessKind") or "")
        is_new = slug not in state
        crowded = subs >= JOKE_SUBS_THRESHOLD
        worth = (
            is_new
            or reward >= min_reward
            or (harness not in ("", "program/v1") and reward >= 1)
            or (reward >= 1 and not crowded)
        )
        if is_new:
            fresh.append(slug)
            if reward >= min_reward:
                new_high_value.append(slug)
        state[slug] = now
        if worth or show_all:
            tag = "NEW " if is_new else "    "
            note = "low-competition" if not crowded else "crowded"
            notable.append(
                f"{tag}${reward:>8.2f} subs={subs:<6} {note:<15} dl={str(x.get('deadline'))[:16]} "
                f"{harness or '?':<18} {(x.get('title') or slug)[:60]}"
            )

    # prune slugs no longer open
    open_slugs = {x["id"].removeprefix("makefun_") for x in comps}
    for slug in [s for s in state if s not in open_slugs]:
        del state[slug]
    _save_state(state)

    # tracked submissions: report judging progress when it changes
    sub_state = _load_json(SUB_STATE_PATH)
    for sid, meta in TRACKED_SUBMISSIONS.items():
        label = meta["label"]
        try:
            snap = _cli_judge_snapshot(sid, meta["kit"])
        except Exception as exc:  # noqa: BLE001 — watch must never crash the scheduler
            notable.append(f"SUB {label}: status fetch failed ({type(exc).__name__}: {exc})")
            continue
        prev = sub_state.get(sid)
        sub_state[sid] = snap
        if prev is None or prev != snap:
            broke = (snap.get("losses") or 0) > ((prev or {}).get("losses") or 0)
            tag = "first snapshot" if prev is None else "update"
            notable.append(
                f"SUB {label} [{tag}]: W{snap.get('wins')}-D{snap.get('draws')}-L{snap.get('losses')} "
                f"of {snap.get('matches')} rate={snap.get('rate')} judge={snap.get('judge_state')}"
                + ("  <-- RECORD BROKE" if broke else "")
            )
    SUB_STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    SUB_STATE_PATH.write_text(json.dumps(sub_state, indent=1, sort_keys=True))

    if fresh:
        print(f"makefun watch: {len(fresh)} new competition(s) since last run")
    if notable:
        print("\n".join(notable))
    if not notable and not fresh:
        print(f"makefun watch: {len(comps)} open, nothing notable (min_reward={min_reward})")
    return {
        "open": len(comps),
        "new": len(fresh),
        "new_high_value": new_high_value,
        "notable": len(notable),
    }


def run_watch() -> dict:
    """Scheduler entry point: ``scripts.makefun_watch:run_watch``."""
    return watch()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-reward", type=float, default=10.0)
    ap.add_argument("--all", action="store_true", help="print every open comp")
    args = ap.parse_args()
    watch(min_reward=args.min_reward, show_all=args.all)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
