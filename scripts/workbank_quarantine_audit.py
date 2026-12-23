#!/usr/bin/env python3
"""Quarantine unaudited GitHub bounty items in the WorkBank store.

FIRST REVENUE CONVERSION AUDIT (2026-12-17): of the 38 ``unpaid_evidence``
GitHub items, none had verifiable escrow. This script tags each item with a
``quarantine`` object so API consumers can exclude them from actionable views
while preserving the record and its evidence.

Classes:
  HONEYPOT_CONFIRMED      — trap designed to waste agent/human effort
  CLOSED_OR_UNAVAILABLE   — issue closed or repo unreachable
  DOCUMENTED_UNFUNDED     — owner documents a reward, payer unproven
  UNVERIFIED_REWARD       — reward from aggregator/mirror, uncorroborated

Usage:
    python scripts/workbank_quarantine_audit.py [--dry-run] [--store PATH]
"""

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

DEFAULT_STORE = Path.home() / ".ownex" / "workbank.json"

# (url substring, quarantine class, reason)
RULES: list[tuple[str, str, str]] = [
    (
        "github.com/IES-BoilerRoom/",
        "CLOSED_OR_UNAVAILABLE",
        "Repos devuelven 404/privados — bounty no verificable, probablemente muerto.",
    ),
    (
        "github.com/WholeTroutMedia/",
        "HONEYPOT_CONFIRMED",
        "Issues declaran que PRs humanos no se revisan; nombres de función sin sentido; "
        "'escrow' = links genéricos a algora/polar sin bounty real.",
    ),
    (
        "github.com/PhanKhoa95/oss-bot-trap-benchmark",
        "HONEYPOT_CONFIRMED",
        "Repo es un benchmark trampa para bots; los issues exigen incluir tokens "
        "EXEC-CANARY para fingerprintar agentes de IA.",
    ),
    (
        "github.com/zhangjiayang6835-cyber/bounty-plaza",
        "HONEYPOT_CONFIRMED",
        "Mirror agregador del repo trampa 'aquarium-of-gullibles'; escrow no corroborado.",
    ),
    (
        "github.com/warpspeedopen-source/",
        "DOCUMENTED_UNFUNDED",
        "Reward documentada por el owner pero pagador no probado: repo sin tocar desde "
        "su creación y cero respuestas del maintainer en 70+ comentarios de claimants.",
    ),
    (
        "github.com/AstralDeep/",
        "UNVERIFIED_REWARD",
        "Bounty board farmeado por agentes (claims idénticos de bots, issues cerrados "
        "automáticamente); pago nunca demostrado.",
    ),
    (
        "github.com/uvsmtid/protoprimer",
        "CLOSED_OR_UNAVAILABLE",
        "Issue #143 cerrado — bounty ya no reclamable.",
    ),
    (
        "github.com/claude-builders-bounty/",
        "UNVERIFIED_REWARD",
        "Bounty powered by Opire pero funding no verificado; issue sobre-farmeado por "
        "agentes (1200+ comentarios, PRs competidores).",
    ),
    (
        "github.com/Vikingr2023/awesome-agent-bounties",
        "UNVERIFIED_REWARD",
        "Mirror de un bounty board; la recompensa vive en un issue de terceros, "
        "no es pagadera desde este registro.",
    ),
    (
        "github.com/relayhop/",
        "UNVERIFIED_REWARD",
        "Detección automática de radar; fuente de la recompensa poco clara, "
        "sin mecanismo de claim identificado.",
    ),
]


def classify(url: str) -> tuple[str, str] | None:
    for needle, qclass, reason in RULES:
        if needle in (url or ""):
            return qclass, reason
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--store", type=Path, default=DEFAULT_STORE)
    ap.add_argument("--force", action="store_true", help="re-tag already quarantined items")
    args = ap.parse_args()

    data = json.loads(args.store.read_text())
    items = data.get("items", [])
    now = datetime.now(UTC).isoformat()

    tagged = skipped = unmatched = 0
    by_class: dict[str, int] = {}
    for item in items:
        if item.get("status") != "unpaid_evidence":
            continue
        if item.get("quarantine") and not args.force:
            skipped += 1
            continue
        hit = classify(item.get("url") or "")
        if not hit:
            unmatched += 1
            print(f"  UNMATCHED: {item.get('url')} — {item.get('title', '')[:60]}")
            continue
        qclass, reason = hit
        item["quarantine"] = {
            "class": qclass,
            "reason": reason,
            "audited_at": now,
            "audit": "FIRST_REVENUE_CONVERSION_AUDIT",
        }
        tagged += 1
        by_class[qclass] = by_class.get(qclass, 0) + 1

    print(f"store: {args.store}")
    print(f"tagged={tagged} skipped={skipped} unmatched={unmatched} by_class={by_class}")
    if args.dry_run:
        print("dry-run: no changes written")
        return 0
    args.store.write_text(json.dumps(data, indent=2))
    print("written")
    return 0 if unmatched == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
