#!/usr/bin/env python3
"""Security Bounty Desk — research briefs and reward ledger CLI.

Commands:
    brief <slug>      Build an investigation brief for an Immunefi program
    briefs            List cached briefs
    ledger add ...    Register a report/finding for reward tracking
    ledger list       Show tracked reports and states
    ledger state ...  Transition a report state (submitted/accepted/...)
    ledger status     Milestones + totals of crypto actually received
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cores import security_bounty as sb  # noqa: E402


def _brief(slug: str, out_dir: Path) -> int:
    programs = sb.fetch_immunefi_programs()
    prog = sb.get_immunefi_program(programs, slug)
    if prog is None:
        matches = [p.get("slug") for p in programs if slug.lower() in str(p.get("slug", "")).lower()][:10]
        print(f"program {slug!r} not found. Did you mean: {', '.join(matches) or 'none'}")
        return 1
    brief = sb.build_research_brief(prog)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"{brief['slug']}.json").write_text(json.dumps(brief, indent=1))
    (out_dir / f"{brief['slug']}.md").write_text(sb.brief_to_markdown(brief))
    print(f"brief written: {out_dir}/{brief['slug']}.{{json,md}}")
    print(f"  max bounty: ${brief['recompensa']['max_bounty_usd'] or 0:,.0f} · kyc: {brief['recompensa']['kyc_required']}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(prog="security_bounty")
    sub = ap.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("brief", help="build research brief for an Immunefi program")
    b.add_argument("slug")
    b.add_argument("--out-dir", type=Path, default=sb.BRIEFS_DIR)

    sub.add_parser("briefs", help="list cached briefs")

    la = sub.add_parser("ledger-add", help="register a report for reward tracking")
    la.add_argument("program")
    la.add_argument("--platform", default="immunefi")
    la.add_argument("--report-ref", default="")
    la.add_argument("--announced-usd", type=float, default=0.0)
    la.add_argument("--currency", default="USD")

    sub.add_parser("ledger-list", help="list tracked reports")
    sub.add_parser("ledger-status", help="milestones and received totals")

    lt = sub.add_parser("ledger-state", help="transition a report state")
    lt.add_argument("entry_id")
    lt.add_argument("state", choices=sb.REWARD_STATES)
    lt.add_argument("--approved-usd", type=float)
    lt.add_argument("--received-usd", type=float)
    lt.add_argument("--wallet", default="")
    lt.add_argument("--tx-hash", default="")

    fn = sub.add_parser("finding-new", help="scaffold a finding workspace")
    fn.add_argument("program")
    fn.add_argument("title")
    fn.add_argument("--severity", default="high", choices=["critical", "high", "medium", "low"])

    sub.add_parser("finding-list", help="list finding workspaces")

    fr = sub.add_parser("finding-report", help="render report draft from a finding.md")
    fr.add_argument("path", type=Path)
    fr.add_argument("--out", type=Path, default=None)

    args = ap.parse_args()

    if args.cmd == "brief":
        return _brief(args.slug, args.out_dir)
    if args.cmd == "briefs":
        files = sorted(sb.BRIEFS_DIR.glob("*.md")) if sb.BRIEFS_DIR.exists() else []
        for f in files:
            print(f.name)
        if not files:
            print("no briefs cached yet")
        return 0
    if args.cmd == "ledger-add":
        e = sb.ledger_add(args.program, args.platform, args.report_ref, args.announced_usd, args.currency)
        print(f"registered {e['id']} for {e['program']} (state: {e['state']})")
        return 0
    if args.cmd == "ledger-list":
        for e in sb.ledger_status()["entries"]:
            print(
                f"{e['id']}  {e['state']:10}  {e['program'][:45]:45}  announced=${e['announced_usd']:,.0f} approved={e['approved_usd']} received={e['received_usd']}"
            )
        return 0
    if args.cmd == "ledger-status":
        d = sb.ledger_status()
        total = d.get("total_received_usd", 0)
        print(f"total received: ${total:,.2f}")
        for m, done in d["milestones"].items():
            print(f"  ${m}: {'DONE' if done else 'pending'}")
        return 0
    if args.cmd == "ledger-state":
        fields = {
            k: v
            for k, v in {
                "approved_usd": args.approved_usd,
                "received_usd": args.received_usd,
                "wallet": args.wallet,
                "tx_hash": args.tx_hash,
            }.items()
            if v not in (None, "")
        }
        e = sb.ledger_transition(args.entry_id, args.state, **fields)
        print(f"{e['id']} -> {e['state']}")
        return 0
    if args.cmd == "finding-new":
        d = sb.finding_new(args.program, args.title, args.severity)
        print(f"finding workspace: {d}")
        print(f"  edit {d / 'finding.md'}, drop evidence in {d / 'evidence'}")
        return 0
    if args.cmd == "finding-list":
        items = sb.finding_list()
        for it in items:
            print(f"{it['severity']:8} {it['status']:8} {it['program'][:30]:30} {it['dir']}")
        if not items:
            print("no findings yet")
        return 0
    if args.cmd == "finding-report":
        md = sb.finding_report(args.path)
        out = args.out or args.path.parent / "report-draft.md"
        out.write_text(md)
        print(f"report draft: {out}")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
