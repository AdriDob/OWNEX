#!/usr/bin/env python3
"""Crypto Income Radar — daily brief of crypto-paying opportunities.

Two circuits (OWNEX crypto-income focus):

* **security** — bug bounties / audit contests (Immunefi, Cantina,
  HackenProof, Sherlock, HackerOne crypto-capable, Bugcrowd…).
* **dev** — funded software work paid in crypto (Superteam Earn,
  Collaborators.build USDC escrow…).

Pulls live opportunities from the Direct Work Engine adapters, keeps only
crypto/stablecoin-paying work, scores with the Zero-Barrier scorer and emits
a ranked brief split by circuit.

Output: JSON + Markdown report under ~/.ownex/security_bounty_radar/.
Read-only: never submits, never contacts platforms.

Usage:
    python scripts/security_bounty_radar.py [--top 25] [--min-reward 500]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from api.adapters.direct_work_bugbounty import BugBountyDweAdapter  # noqa: E402
from api.adapters.direct_work_cryptobounty import CryptoDevBountyDweAdapter  # noqa: E402
from cores.direct_work_engine.models import (  # noqa: E402
    EmploymentType,
    OpportunityCategory,
    PaymentMethod,
)
from cores.direct_work_engine.program_rules import get_rules_gate  # noqa: E402
from cores.direct_work_engine.scoring import score_opportunities  # noqa: E402

logger = logging.getLogger("ownex.security_bounty_radar")

_GATE = get_rules_gate()

OUT_DIR = Path.home() / ".ownex" / "security_bounty_radar"
CRYPTO_METHODS = {PaymentMethod.STABLECOIN, PaymentMethod.CRYPTO}
# HackerOne pays out via researcher-configured methods incl. direct BTC/USDC
# wallets (min ~$15) — platform credit is only the default, not the ceiling.
_CRYPTO_CAPABLE_PLATFORMS = {"hackerone"}
_KYC_RE = re.compile(r"kyc required", re.IGNORECASE)
_FEE_RE = re.compile(r"submission fee \$([\d,.]+)", re.IGNORECASE)


def _is_crypto_paying(opp) -> bool:
    if opp.payment_method in CRYPTO_METHODS and (opp.payment or 0) > 0:
        return True
    return str(opp.platform) in _CRYPTO_CAPABLE_PLATFORMS and (opp.payment or 0) > 0


_SECURITY_CATEGORIES = {
    OpportunityCategory.BUG_BOUNTY,
    OpportunityCategory.SECURITY_RESEARCH,
}
_DEV_CATEGORIES = {
    OpportunityCategory.DEV_BOUNTY,
    OpportunityCategory.OSS_BOUNTIES,
    OpportunityCategory.COMPETITIONS,
}


def _circuit(opp) -> str | None:
    """Which income circuit an opportunity belongs to (None = skip)."""
    if opp.category in _SECURITY_CATEGORIES:
        return "security"
    if opp.category in _DEV_CATEGORIES:
        return "dev"
    if opp.employment_type == EmploymentType.BOUNTY:
        return "security"
    return None


def _kyc_label(opp) -> str:
    """Return required/not_required/unknown; absence of a flag is not a negative."""
    metadata = getattr(opp, "metadata", None) or {}
    value = metadata.get("kyc_required")
    if value is True:
        return "required"
    if value is False:
        return "not_required"
    desc = (getattr(opp, "description", "") or "").lower()
    if re.search(r"\bkyc\s+(?:is\s+)?required\b", desc):
        return "required"
    if re.search(r"\bkyc\s+(?:is\s+)?not\s+required\b", desc):
        return "not_required"
    return "unknown"


def _brief(opp, score) -> dict:
    desc = opp.description or ""
    metadata = getattr(opp, "metadata", None) or {}
    # Automation eligibility: what OWNEX may do without a human in the loop.
    # assist=study/plan/review (copilot); execute=autonomous end-to-end.
    platform = str(opp.platform)
    exec_decision = _GATE.check(platform, action="execute")
    reward_basis = metadata.get("reward_basis")
    if not reward_basis:
        reward_basis = "provider_reported_amount_basis_unknown"
    return {
        "automation": {
            "execute_mode": exec_decision.execution_mode,
            "classification": exec_decision.classification.value,
            "assist_allowed": _GATE.check(platform, action="assist").allowed,
        },
        "id": opp.id,
        "title": opp.title,
        "platform": str(opp.platform),
        "circuit": _circuit(opp),
        "url": opp.url,
        "reward_usd": opp.payment,
        "minimum_published_reward_usd": metadata.get("minimum_published_reward_usd"),
        "maximum_reward_usd": metadata.get("maximum_reward_usd"),
        "max_bounty_is_ceiling": bool(metadata.get("max_bounty_is_ceiling", False)),
        "reward_basis": reward_basis,
        "reward_tiers": metadata.get("reward_tiers", []),
        "payment_proven": bool(getattr(opp, "payment_proven", False)),
        "currency": opp.currency,
        "payment_method": str(opp.payment_method),
        "reward_token": metadata.get("reward_token"),
        "crypto_option": str(opp.platform) in _CRYPTO_CAPABLE_PLATFORMS and opp.payment_method not in CRYPTO_METHODS,
        "kyc_required": metadata.get("kyc_required") if isinstance(metadata.get("kyc_required"), bool) else None,
        "kyc_status": _kyc_label(opp),
        "argentina_eligibility": metadata.get("argentina_eligibility", "not_verified"),
        "eligibility_status": str(getattr(opp, "eligibility_status", "UNKNOWN")),
        "scope_status": metadata.get("scope_status", "not_reviewed"),
        "scope_asset_count": metadata.get("scope_asset_count"),
        "submission_fee_usd": float(_FEE_RE.search(desc).group(1).replace(",", "")) if _FEE_RE.search(desc) else 0.0,
        "difficulty": str(opp.difficulty),
        "experience": str(opp.experience_required),
        "accepts_beginner": opp.accepts_beginner,
        "accepts_ai_tools": opp.accepts_ai_tools,
        "remote": opp.remote,
        "international": opp.international_payment,
        "score": round(score.total, 1) if score else None,
        "barrier": str(score.barrier_level) if score else None,
        "tags": opp.technology_tags[:8],
    }


def _to_markdown(rows: list[dict], generated: str, by_reward: list[dict] | None = None) -> str:
    sec = sum(1 for r in rows if r.get("circuit") == "security")
    dev = sum(1 for r in rows if r.get("circuit") == "dev")
    lines = [
        f"# Crypto Income Radar — {generated[:10]}",
        "",
        f"{len(rows)} crypto-paying opportunities ({sec} security · {dev} dev), ranked by Zero-Barrier score.",
        "",
        "| Reported amount | Advertised cap | Reward basis | Circuit | Platform | Program | KYC | Argentina | Barrier | Score |",
        "|---:|---:|---|---|---|---|---|---|---|---:|",
    ]
    for r in rows:
        kyc = r.get("kyc_status", "unknown")
        argentina = r.get("argentina_eligibility", "not_verified")
        amount = f"${r['reward_usd']:,.0f}" if r.get("reward_usd") else "Not published"
        cap_value = r.get("maximum_reward_usd")
        cap = f"${cap_value:,.0f} cap" if cap_value else "—"
        fee = f" · fee ${r['submission_fee_usd']:,.0f}" if r.get("submission_fee_usd") else ""
        lines.append(
            f"| {amount} | {cap} | {r.get('reward_basis', 'unknown')} | {r.get('circuit') or '-'} | {r['platform']} | "
            f"[{r['title'][:45]}]({r['url']}){fee} | {kyc} | {argentina} | "
            f"{r['barrier']} | {r['score']} |"
        )
    if by_reward:
        lines += [
            "",
            "## Largest reported amounts (pool, floor or cap must be checked per program)",
            "",
            "| Cap | Published floor | Platform | Program | KYC | Argentina |",
            "|---:|---:|---|---|---|---|",
        ]
        for r in by_reward[:15]:
            cap_value = r.get("maximum_reward_usd") or r.get("reward_usd") or 0
            floor_value = r.get("minimum_published_reward_usd") or r.get("reward_usd") or 0
            cap = f"${cap_value:,.0f}" if cap_value else "—"
            floor = f"${floor_value:,.0f}" if floor_value else "Not published"
            lines.append(
                f"| {cap} | {floor} | {r['platform']} | "
                f"[{r['title'][:45]}]({r['url']}) | {r.get('kyc_status', 'unknown')} | "
                f"{r.get('argentina_eligibility', 'not_verified')} |"
            )
    lines += [
        "",
        "_A published floor applies only to its listed severity/asset tier. A program maximum is a ceiling, not a promised or expected payment._",
        "_KYC and Argentina eligibility are shown as unknown until the provider explicitly confirms them. Payment is not verified until an actual payout is evidenced._",
    ]
    return "\n".join(lines)


async def _collect(min_reward: float, dev_min_reward: float, include_unpriced: bool = False) -> list:
    kept: list = []
    security_opps = await BugBountyDweAdapter().fetch_opportunities()
    dev_opps = await CryptoDevBountyDweAdapter().fetch_opportunities()
    for opp in [*security_opps, *dev_opps]:
        circuit = _circuit(opp)
        if circuit is None:
            continue
        floor = min_reward if circuit == "security" else dev_min_reward
        priced = _is_crypto_paying(opp) and (opp.payment or 0) >= floor
        unpriced_h1 = include_unpriced and circuit == "security" and str(opp.platform) in _CRYPTO_CAPABLE_PLATFORMS and (opp.payment or 0) == 0
        if priced or unpriced_h1:
            kept.append(opp)
    return score_opportunities(kept)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--top", type=int, default=25)
    ap.add_argument("--min-reward", type=float, default=500.0, help="min advertised reward for the security circuit")
    ap.add_argument("--dev-min-reward", type=float, default=50.0, help="min advertised reward for the dev circuit")
    ap.add_argument("--include-unpriced", action="store_true", help="also list crypto-capable programs without published rewards (e.g. HackerOne)")
    ap.add_argument("--out-dir", type=Path, default=OUT_DIR)
    args = ap.parse_args()

    logging.basicConfig(level=logging.WARNING)
    scored = asyncio.run(_collect(args.min_reward, args.dev_min_reward, args.include_unpriced))
    # Priced programs first (ranked by barrier score), then unpriced research targets.
    scored.sort(key=lambda o: (0 if (o.payment or 0) > 0 else 1, -(o.zero_barrier_score.total if o.zero_barrier_score else 0)))
    rows = [_brief(o, o.zero_barrier_score) for o in scored[: args.top]]
    by_reward = sorted(
        (_brief(o, o.zero_barrier_score) for o in scored if (o.payment or 0) > 0),
        key=lambda r: -(r.get("maximum_reward_usd") or r.get("reward_usd") or 0),
    )[:15]

    args.out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).isoformat()
    (args.out_dir / "latest.json").write_text(json.dumps({"generated": stamp, "count": len(scored), "items": rows}, indent=1))
    (args.out_dir / "latest.md").write_text(_to_markdown(rows, stamp, by_reward))
    print(f"crypto_income_radar: {len(scored)} candidates, wrote {args.out_dir}/latest.{{json,md}}")
    for r in rows[:10]:
        print(f"  ${r['reward_usd']:>12,.0f} [{r['barrier']}] {r['title'][:60]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
