"""Crypto dev-bounty discovery adapter for the Direct Work Engine.

Second income circuit next to ``direct_work_bugbounty``: funded software work
paid in crypto/stablecoins — implement a fix, open a PR, get paid on merge.

Sources (public JSON APIs, verified live 2026-11-30):

* **Superteam Earn** — ``superteam.fun/api/listings`` (category-partitioned,
  capped at 10 per category; we union all categories and dedupe by id).
  Rewards in USDC/SOL/USDG; listings expose ``agentAccess`` which maps
  honestly onto ``accepts_ai_tools``.
* **Collaborators.build** — ``collaborators.build/api/bounties``. GitHub
  issues with USDC escrow released automatically when the fixing PR merges —
  the closest platform to the "agent solves issue → paid" loop.

Dead ends probed and deliberately NOT wired (2026-11-30): BEPRO (on-chain
tasks, no public REST), Dework (api 500), DoraHacks/OnlyDust (Cloudflare
challenge), AuditOne (Webflow, no JSON API), Algora (api dead), CodeHawks
(429 + separate key-gated API covered by its own adapter lane).
"""

from __future__ import annotations

import asyncio
import json
import logging
import urllib.request
from typing import Any

from api.adapters.legacy import LegacyOpportunityDweAdapter
from cores.direct_work_engine.models import (
    DifficultyLevel,
    EmploymentType,
    ExperienceLevel,
    Opportunity,
    OpportunityCategory,
    PaymentMethod,
    WorkPlatform,
)

logger = logging.getLogger("ownex.api.direct_work.adapters.cryptobounty")

_SUPERTEAM_URL = "https://superteam.fun/api/listings"
_SUPERTEAM_CATEGORIES = ["All", "Development", "Content", "Design", "Other"]
_SUPERTEAM_UA = "Mozilla/5.0"
_COLLABORATORS_URL = "https://collaborators.build/api/bounties"
_STABLECOIN_TOKENS = {"USDC", "USDT", "USDG", "USDS", "DAI"}
_SOLANA_TOKENS = {"SOL", "BONK", "WIF", "JUP", "POPCAT", "MEW"}
# Superteam listing types → OWNEX category. Bounties are the bread and butter;
# hackathons are competitions; projects/jobs are filtered out (not a bounty).
_ST_TYPE_CATEGORY = {
    "bounty": OpportunityCategory.DEV_BOUNTY,
    "hackathon": OpportunityCategory.COMPETITIONS,
}


def _payment_for_token(token: str) -> tuple[str, PaymentMethod]:
    """Map a reward token to (currency, payment_method) honestly."""
    t = (token or "").upper()
    if t in _STABLECOIN_TOKENS:
        return "USD", PaymentMethod.STABLECOIN
    if t in _SOLANA_TOKENS:
        return t, PaymentMethod.CRYPTO
    return (t or "USD"), PaymentMethod.CRYPTO


class CryptoDevBountyDweAdapter(LegacyOpportunityDweAdapter):
    """Discovers crypto-paying dev bounties across Superteam + Collaborators."""

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        self._config = config or {}
        super().__init__(
            None,  # no single legacy adapter; fetch_opportunities is overridden
            name="cryptobounty",
            platform=WorkPlatform.SUPER_TEAM,
            category=OpportunityCategory.DEV_BOUNTY,
            employment_type=EmploymentType.BOUNTY,
            payment_method=PaymentMethod.STABLECOIN,
            registration_required=True,
            tier=1,
            analysis_cadence_hours=6,
        )

    async def fetch_opportunities(self) -> list[Opportunity]:
        jobs = [
            asyncio.create_task(self._fetch_superteam()),
            asyncio.create_task(self._fetch_collaborators()),
        ]
        results: list[list[Opportunity]] = []
        for job in asyncio.as_completed(jobs):
            try:
                results.append(await job)
            except Exception as exc:  # pragma: no cover
                logger.warning("cryptobounty fetch failed for a source: %s", exc)
                results.append([])
        return [o for batch in results for o in batch]

    @staticmethod
    async def _load_json(url: str, timeout: int = 25, ua: str = "OWNEX/1.0") -> Any:
        def _get() -> Any:
            req = urllib.request.Request(url, headers={"User-Agent": ua})
            with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (public data only)
                return json.loads(resp.read())

        return await asyncio.to_thread(_get)

    # ------------------------------------------------------------------
    # Superteam Earn
    # ------------------------------------------------------------------
    async def _fetch_superteam(self) -> list[Opportunity]:
        """Union of all listing categories (API caps at 10 per category)."""
        seen: set[str] = set()
        out: list[Opportunity] = []
        for cat in _SUPERTEAM_CATEGORIES:
            try:
                data = await self._load_json(
                    f"{_SUPERTEAM_URL}?take=50&status=open&category={cat.replace(' ', '%20')}&sortBy=Prize",
                    ua=_SUPERTEAM_UA,
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("superteam category %s fetch failed: %s", cat, exc)
                continue
            for item in data if isinstance(data, list) else []:
                lid = str(item.get("id") or "")
                if not lid or lid in seen:
                    continue
                seen.add(lid)
                op = self._superteam_to_opportunity(item)
                if op is not None:
                    out.append(op)
        return out

    @staticmethod
    def _superteam_to_opportunity(item: dict[str, Any]) -> Opportunity | None:
        title = str(item.get("title") or "").strip()
        slug = str(item.get("slug") or "").strip()
        if not title or not slug:
            return None
        if item.get("isWinnersAnnounced") or str(item.get("status") or "").lower() != "open":
            return None
        typ = str(item.get("type") or "bounty").lower()
        category = _ST_TYPE_CATEGORY.get(typ)
        if category is None:
            return None  # 'project'/'job' listings are not bounties
        try:
            reward = float(item.get("rewardAmount") or 0.0)
        except (TypeError, ValueError):
            reward = 0.0
        token = str(item.get("token") or "USDC")
        currency, pay_method = _payment_for_token(token)
        deadline = str(item.get("deadline") or "")[:10]
        agent_access = str(item.get("agentAccess") or "")
        sponsor = (item.get("sponsor") or {}).get("name") if isinstance(item.get("sponsor"), dict) else None
        comp = str(item.get("compensationType") or "")

        desc_bits = [f"Superteam Earn {typ} — paid in {token}."]
        if deadline:
            desc_bits.append(f"Deadline {deadline}.")
        if comp:
            desc_bits.append(f"Compensation: {comp}.")
        if sponsor:
            desc_bits.append(f"Sponsor: {sponsor}.")
        if agent_access == "HUMAN_ONLY":
            desc_bits.append("Listing marked HUMAN_ONLY for agent access.")
        elif agent_access:
            desc_bits.append(f"Agent access: {agent_access}.")

        easy = reward < 200
        return Opportunity(
            id=f"superteam_{item.get('id') or slug}",
            title=f"{title} (Superteam)",
            platform=WorkPlatform.SUPER_TEAM,
            category=category,
            url=f"https://superteam.fun/earn/listing/{slug}",
            description=" ".join(desc_bits),
            remote=True,
            payment=reward,
            currency=currency,
            payment_method=pay_method,
            international_payment=True,
            difficulty=DifficultyLevel.BEGINNER if easy else DifficultyLevel.INTERMEDIATE,
            language_required="english",
            estimated_time_hours=8.0 if easy else 24.0,
            experience_required=ExperienceLevel.NONE,
            portfolio_required=False,
            interview_required=False,
            technical_test_required=False,
            registration_required=True,
            time_to_payout_days=None,
            reputation=0.75,
            risk=0.35,
            payment_proven=True,
            stability=0.75,
            accepts_beginner=True,
            accepts_freelancers=True,
            accepts_individuals=True,
            accepts_ai_tools=agent_access not in {"", "HUMAN_ONLY"},
            asynchronous=True,
            technology_tags=["dev_bounty", "superteam", "web3", typ] + ([token.lower()] if token else []),
            employment_type=EmploymentType.BOUNTY,
        )

    # ------------------------------------------------------------------
    # Collaborators.build — GitHub issues with USDC escrow
    # ------------------------------------------------------------------
    async def _fetch_collaborators(self) -> list[Opportunity]:
        try:
            data = await self._load_json(_COLLABORATORS_URL)
        except Exception as exc:  # noqa: BLE001
            logger.warning("collaborators fetch failed: %s", exc)
            return []
        out: list[Opportunity] = []
        for item in data if isinstance(data, list) else []:
            if str(item.get("status") or "").upper() != "ACTIVE" or item.get("isSolved"):
                continue
            op = self._collaborators_to_opportunity(item)
            if op is not None:
                out.append(op)
        return out

    @staticmethod
    def _collaborators_to_opportunity(item: dict[str, Any]) -> Opportunity | None:
        title = str(item.get("title") or "").strip()
        issue_url = str(item.get("githubIssueUrl") or "").strip()
        bid = str(item.get("id") or "")
        if not title or not bid:
            return None
        try:
            reward = float(str(item.get("bountyAmount") or "0").replace(",", "") or 0.0)
        except (TypeError, ValueError):
            reward = 0.0
        labels = [str(x) for x in (item.get("githubLabels") or [])]
        usdc = any("usdc" in lb.lower() for lb in labels)
        repo = f"{item.get('githubRepoOwner')}/{item.get('githubRepoName')}" if item.get("githubRepoOwner") else ""
        desc = str(item.get("description") or "").strip()

        desc_bits = ["Collaborators.build GitHub bounty — USDC escrow, auto-released on merge."]
        if repo:
            desc_bits.append(f"Repo: {repo}.")
        if usdc:
            desc_bits.append("Reward denominated in USDC.")
        if desc:
            desc_bits.append(desc[:300])

        easy = reward < 200
        return Opportunity(
            id=f"collaborators_{bid}",
            title=f"{title} (Collaborators)",
            platform=WorkPlatform.COLLABORATORS,
            category=OpportunityCategory.DEV_BOUNTY,
            url=issue_url or f"https://collaborators.build/bounties/{bid}",
            description=" ".join(desc_bits),
            remote=True,
            payment=reward,
            currency="USD",
            payment_method=PaymentMethod.STABLECOIN if usdc or reward > 0 else PaymentMethod.CRYPTO,
            international_payment=True,
            difficulty=DifficultyLevel.BEGINNER if easy else DifficultyLevel.INTERMEDIATE,
            language_required="english",
            estimated_time_hours=6.0 if easy else 16.0,
            experience_required=ExperienceLevel.NONE,
            portfolio_required=False,
            interview_required=False,
            technical_test_required=False,
            registration_required=True,
            time_to_payout_days=None,
            reputation=0.7,
            risk=0.3,
            payment_proven=True,  # on-chain USDC escrow per platform docs
            stability=0.7,
            accepts_beginner=True,
            accepts_freelancers=True,
            accepts_individuals=True,
            accepts_ai_tools=True,
            asynchronous=True,
            technology_tags=["dev_bounty", "collaborators", "github", "usdc"] + labels[:3],
            employment_type=EmploymentType.BOUNTY,
        )


def build_cryptobounty_adapters() -> list[CryptoDevBountyDweAdapter]:
    try:
        return [CryptoDevBountyDweAdapter()]
    except Exception as exc:  # pragma: no cover
        logger.warning("Could not build cryptobounty adapter: %s", exc)
        return []
