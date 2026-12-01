#!/usr/bin/env python3
"""Huntr Copilot CLI — status, mode check, and manual research journal.

Usage:
    huntr_copilot.py status [challenge_id]
    huntr_copilot.py mode <challenge_id>
    huntr_copilot.py journal add <challenge_id> <kind> "<text>" [--objective OBJ]
    huntr_copilot.py journal list <challenge_id>
    huntr_copilot.py authorize <challenge_id> --url URL --evidence "..." --by "..."

kind: hypothesis | observation | result | conclusion | question
author defaults to "user" — agent notes must pass --author agent.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cores.direct_work_engine.huntr_copilot import get_huntr_copilot  # noqa: E402
from cores.direct_work_engine.program_rules import GateViolationError  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Huntr Copilot (human-participation assistant)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status").add_argument("challenge_id", nargs="?", default="lockdown")
    sub.add_parser("mode").add_argument("challenge_id")

    j = sub.add_parser("journal")
    jsub = j.add_subparsers(dest="jcmd", required=True)
    ja = jsub.add_parser("add")
    ja.add_argument("challenge_id")
    ja.add_argument("kind", choices=["hypothesis", "observation", "result", "conclusion", "question"])
    ja.add_argument("text")
    ja.add_argument("--objective", default="")
    ja.add_argument("--author", default="user")
    jl = jsub.add_parser("list")
    jl.add_argument("challenge_id")

    az = sub.add_parser("authorize")
    az.add_argument("challenge_id")
    az.add_argument("--url", required=True)
    az.add_argument("--evidence", required=True)
    az.add_argument("--by", required=True)
    az.add_argument("--notes", default="")

    args = parser.parse_args()
    copilot = get_huntr_copilot()

    if args.cmd == "status":
        import json

        print(json.dumps(copilot.status(args.challenge_id), indent=2))
    elif args.cmd == "mode":
        print(copilot.mode_for(args.challenge_id).value)
    elif args.cmd == "journal" and args.jcmd == "add":
        entry = copilot.journal(args.challenge_id, args.kind, args.text, objective=args.objective, author=args.author)
        print(f"journaled {entry.kind} @ {entry.ts}")
    elif args.cmd == "journal" and args.jcmd == "list":
        for e in copilot.journal_for(args.challenge_id):
            print(f"[{e.ts[:16]}] {e.kind:11} {e.objective:15} ({e.author}) {e.text[:100]}")
    elif args.cmd == "authorize":
        try:
            copilot.record_official_authorization(
                args.challenge_id,
                rules_url=args.url,
                evidence_snippet=args.evidence,
                verified_by=args.by,
                notes=args.notes,
            )
        except GateViolationError as exc:
            print(f"rejected: {exc}", file=sys.stderr)
            return 1
        print(f"authorization recorded for {args.challenge_id}; mode now {copilot.mode_for(args.challenge_id).value}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
