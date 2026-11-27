#!/usr/bin/env python3
"""MakeFun opportunity watch — flags NEW or high-value open competitions.

Diffs the live open-competition list against a seen-state file and prints
comps that are new since last run, or worth attention (reward >= threshold,
non-text harness, or few submissions = less competition).

Usage:
    python scripts/makefun_watch.py [--min-reward 10] [--all]

State: ~/.ownex/makefun_watch_state.json (slug -> first_seen).
Designed to run from cron / the OWNEX scheduler; exits 0 always, prints
human-readable lines only when something is worth attention (or --all).
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cores.connections.makefun import MakeFunConnector  # noqa: E402

STATE_PATH = Path.home() / ".ownex" / "makefun_watch_state.json"
JOKE_SUBS_THRESHOLD = 500  # comps with fewer submissions are less crowded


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
