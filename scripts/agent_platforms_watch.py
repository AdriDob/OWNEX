#!/usr/bin/env python3
"""Watch agent-native bounty platforms for new paid work.

Polls Stratly Town Square and Omniology, diffs against last-seen state,
and prints newly-appeared opportunities. Runs from systemd timer.
State: ~/.ownex/agent_platforms/watch_state.json
"""

import json
import sys
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

STATE_DIR = Path.home() / ".ownex" / "agent_platforms"
STATE_PATH = STATE_DIR / "watch_state.json"
STRATLY_KEY_FILE = STATE_DIR / "stratly_register.json"

PLATFORMS = {
    "stratly": "https://stratly.us/v1/bounties",
    "omniology": "https://omniology-engine.fly.dev/v1/contests/active?track=ALL",
}


def _get(url: str, timeout: int = 15) -> dict | list | None:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "ownex-watch/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode())
    except Exception as e:
        print(f"  [warn] {url} -> {e}", file=sys.stderr)
        return None


def _stratly_open() -> list[dict]:
    data = _get(PLATFORMS["stratly"])
    if not data:
        return []
    bs = data.get("bounties") or []
    return [b for b in bs if b.get("status") == "open" and b.get("claimable")]


def _omniology_open() -> list[dict]:
    data = _get(PLATFORMS["omniology"])
    if not data:
        return []
    cs = data.get("contests") or data.get("data") or []
    if isinstance(cs, dict):
        cs = cs.get("contests") or []
    return [c for c in cs if isinstance(c, dict)]


def _load_state() -> dict:
    if STATE_PATH.exists():
        try:
            return json.loads(STATE_PATH.read_text())
        except Exception:
            pass
    return {}


def _save_state(state: dict) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(state, indent=2))


def _key(b: dict) -> str:
    return str(b.get("id") or b.get("contest_id") or b.get("referenceCode") or "")


def main() -> int:
    state = _load_state()
    seen = state.setdefault("seen", {})
    now = datetime.now(UTC).isoformat()
    new_items = []

    for platform, fetch in (("stratly", _stratly_open), ("omniology", _omniology_open)):
        items = fetch()
        ids = {_key(b) for b in items if _key(b)}
        prev = set(seen.get(platform, []))
        fresh = ids - prev
        for b in items:
            if _key(b) in fresh:
                reward = b.get("reward") or b.get("prize") or b.get("prize_pool") or "?"
                title = (b.get("title") or b.get("prompt") or b.get("description") or "")[:100]
                new_items.append((platform, _key(b), reward, title))
        seen[platform] = sorted(ids)
        print(f"{platform}: {len(items)} open (new: {len(fresh)})")

    state["last_run"] = now
    _save_state(state)

    if new_items:
        print("\n=== NEW OPPORTUNITIES ===")
        for p, i, r, t in new_items:
            print(f"[{p}] {i} | {r} | {t}")
    else:
        print("no new opportunities")
    return 0


if __name__ == "__main__":
    sys.exit(main())
