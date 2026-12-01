#!/usr/bin/env python3
"""Security-research autopilot — Immunefi programs, local analysis only.

Reads the security radar output (~/.ownex/security_bounty_radar/latest.json),
picks the top unattempted programs, and launches detached `devin -p`
research sessions (scope extraction -> clone -> static analysis ->
FINDINGS.md + SUBMISSION_NOTES.md for human verification).

Hard rules baked into every prompt: in-scope assets only, no live/mainnet
testing, no report submission — the human verifies and submits.

State: ~/.ownex/security_research/STATE.json + <program>/ dirs.
Usage: python scripts/security_research_autopilot.py [--dry-run]
"""

from __future__ import annotations

import argparse
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path.home() / ".ownex" / "security_research"
STATE_PATH = ROOT / "STATE.json"
RADAR_JSON = Path.home() / ".ownex" / "security_bounty_radar" / "latest.json"
DEVIN_BIN = "/home/adriel/.local/bin/devin"
MAX_ACTIVE = 3
MIN_REWARD_USD = 50_000
PROGRAM_PAGE = "https://immunefi.com/bug-bounty/{slug}/"

PROMPT = """You are doing AUTHORIZED security research for a bug-bounty program. Work ONLY inside this directory.

Program: {title} on Immunefi — {url} — see page for max reward.

STRICT RULES (Immunefi policy — violation = ban):
- ONLY analyze code/assets explicitly listed in the program's published scope. Fetch the Immunefi page first and record the exact in-scope repos/addresses/files in SCOPE.md.
- NO testing against mainnet, public testnet, or any live service. NO traffic-generating scans against live endpoints.
- Local/static analysis only: clone repos, read code, run local tools (cargo audit, semgrep, manual review of value-handling paths).
- Do NOT submit anything. Output is a research report for human verification.

Steps:
1. Fetch the Immunefi program page; extract scope (repos, contracts, severity criteria, out-of-scope).
2. Save scope to SCOPE.md.
3. Clone in-scope public repos (shallow) into ./repos/.
4. Run local analysis: dependency audits + targeted manual review of value-handling paths (swap/LP math, fee accounting, oracle use, access control, upgradeability).
5. Write FINDINGS.md: for each candidate — file:line, vulnerability hypothesis, impact estimate vs program severity table, and a local PoC sketch the human can run. Clearly mark confidence and what needs human verification.
6. Write SUBMISSION_NOTES.md: how the human submits on Immunefi if a finding verifies.

Report at the end: repos analyzed, tools run, candidate count, top 3 hypotheses.
"""


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _load(path: Path, default):
    try:
        return json.loads(path.read_text())
    except Exception:
        return default


def _save(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1))


def _pid_alive(pid) -> bool:
    try:
        import os

        os.kill(int(pid), 0)
        return True
    except Exception:
        return False


def _slug_from_url(url: str) -> str:
    return url.rstrip("/").rsplit("/", 1)[-1] or "unknown"


def _candidates() -> list[dict]:
    radar = _load(RADAR_JSON, {})
    out = []
    for item in radar.get("items", []):
        if item.get("circuit") != "security" or item.get("platform") != "immunefi":
            continue
        url = item.get("url") or ""
        if "/bug-bounty/" not in url:
            continue
        reward = item.get("reward_usd") or item.get("reward_max") or item.get("reward") or 0
        try:
            reward = float(reward)
        except (TypeError, ValueError):
            reward = 0.0
        if reward and reward < MIN_REWARD_USD:
            continue
        out.append({"slug": _slug_from_url(url), "title": item.get("title") or "", "url": url, "reward": reward})
    return out


def tick(dry_run: bool = False) -> dict:
    ROOT.mkdir(parents=True, exist_ok=True)
    state = _load(STATE_PATH, {"jobs": []})
    jobs = state.setdefault("jobs", [])
    stats = {"candidates": 0, "launched": 0, "active": 0, "done": 0}

    # reconcile
    for job in jobs:
        d = Path(job.get("dir") or ROOT / str(job.get("program") or job["id"]))
        if job.get("status") == "building":
            if (d / "FINDINGS.md").exists():
                job["status"] = "done"
                job["finished_at"] = _now()
                stats["done"] += 1
            elif not _pid_alive(job.get("pid")):
                job["status"] = "failed"
                job["finished_at"] = _now()
        if job.get("status") == "building":
            stats["active"] += 1
    _save(STATE_PATH, state)

    attempted = {j["id"] for j in jobs}
    for cand in _candidates():
        stats["candidates"] += 1
        jid = f"security-{cand['slug']}"
        if jid in attempted or stats["active"] >= MAX_ACTIVE:
            continue
        pdir = ROOT / cand["slug"]
        if (pdir / "FINDINGS.md").exists():
            continue
        if dry_run:
            print(f"[dry] would research {jid} ({cand['title'][:60]})")
            continue
        pdir.mkdir(parents=True, exist_ok=True)
        (pdir / "prompt.txt").write_text(
            PROMPT.format(title=cand["title"], url=cand["url"])
        )
        with open(pdir / "build.log", "ab") as log:
            proc = subprocess.Popen(
                [
                    DEVIN_BIN, "-p", "--prompt-file", str(pdir / "prompt.txt"),
                    "--permission-mode", "dangerous",
                    "--respect-workspace-trust", "false", "--verbosity", "1",
                ],
                cwd=pdir,
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        jobs.append({
            "id": jid, "status": "building", "pid": proc.pid,
            "platform": "immunefi", "program": cand["slug"],
            "max_reward_usd": cand["reward"], "dir": str(pdir),
            "started_at": _now(),
        })
        stats["launched"] += 1
        stats["active"] += 1
        attempted.add(jid)
    _save(STATE_PATH, state)
    return stats


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    stats = tick(dry_run=args.dry_run)
    print(f"security_research tick: {stats}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
