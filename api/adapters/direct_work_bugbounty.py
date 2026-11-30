"""Bug bounty — real discovery adapter for the Direct Work Engine.

Works in two grades, auto-selected at fetch time:

* **Public grade (no key required):** reads the community-maintained
  ``arkadiyt/bounty-targets-data`` datasets (HackerOne, Bugcrowd, Intigriti,
  Immunefi) — open data with program name, URL, max payout and in-scope
  targets. This is the "works with zero keys" path.
* **Authenticated grade (key detected in the identity vault):** same source
  plumbing, but each program is also given ``needs_api_key`` access so the
  assisted delivery queue surfaces the missing credential instead of pretending
  submission is public.

The adapter never fabricates rewards: when a program does not publish a max
payout it is still discovered (a real, open program) but ``payment`` stays at
0 so the strict filter keeps it out of the daily delivery bank unless there is
a real published reward. Outcome-based: bug bounties pay for the result, not
for the person.
"""

from __future__ import annotations

import asyncio
import logging
import re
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

logger = logging.getLogger("ownex.api.direct_work.adapters.bugbounty")

# Open, community-maintained program datasets (no auth). Updated continuously.
_BOUNTY_DATA_URLS: dict[str, str] = {
    "hackerone": "https://raw.githubusercontent.com/arkadiyt/bounty-targets-data/main/data/hackerone_data.json",
    "bugcrowd": "https://raw.githubusercontent.com/arkadiyt/bounty-targets-data/main/data/bugcrowd_data.json",
    "intigriti": "https://raw.githubusercontent.com/arkadiyt/bounty-targets-data/main/data/intigriti_data.json",
    "yeswehack": "https://raw.githubusercontent.com/arkadiyt/bounty-targets-data/main/data/yeswehack_data.json",
}

_PLATFORM_BY_SOURCE: dict[str, WorkPlatform] = {
    "hackerone": WorkPlatform.HACKERONE,
    "bugcrowd": WorkPlatform.BUG_CROWD,
    "intigriti": WorkPlatform.INTIGRITI,
    "yeswehack": WorkPlatform.YES_WE_HACK,
}

# Web3 sources with their own JSON APIs (not part of the arkadiyt datasets).
_IMMUNEFI_URL = "https://immunefi.com/public-api/bounties.json"
_SHERLOCK_URL = "https://audits.sherlock.xyz/api/contests"
_SHERLOCK_OPEN_STATUSES = {"LIVE", "UPCOMING", "JUDGING", "ESCALATION"}
# Cantina has no public JSON API; live bounties are embedded in the
# opportunities page's Next.js RSC payload (structured items array).
_CANTINA_URL = "https://cantina.xyz/opportunities"
# HackenProof embeds programs in the Nuxt __NUXT_DATA__ devalue payload;
# SSR paginates via ?page=N (10 programs per page).
_HACKENPROOF_URL = "https://hackenproof.com/programs"
_HACKENPROOF_MAX_PAGES = 5

# Categories by platform family.
_CATEGORY_DEFAULT = OpportunityCategory.BUG_BOUNTY


def _devalue_get(flat: list[Any], v: Any, depth: int = 0) -> Any:
    """Resolve one node of a Nuxt devalue flat array (ints are indexes)."""
    if depth > 15:
        return v
    if isinstance(v, int) and 0 <= v < len(flat):
        return _devalue_get(flat, flat[v], depth + 1)
    if isinstance(v, list):
        return [_devalue_get(flat, x, depth + 1) for x in v]
    if isinstance(v, dict):
        return {k: _devalue_get(flat, x, depth + 1) for k, x in v.items()}
    return v


def _hackenproof_programs(flat: list[Any]) -> list[dict[str, Any]]:
    """Extract program dicts from a HackenProof __NUXT_DATA__ flat array."""
    out: list[dict[str, Any]] = []
    for item in flat:
        if isinstance(item, dict) and {"slug", "name", "reward"} <= set(item.keys()):
            prog = _devalue_get(flat, item)
            if isinstance(prog, dict) and prog.get("slug"):
                out.append(prog)
    return out


def _re_findall_amounts(text: str) -> list[str]:
    return re.findall(r"\d[\d,]*(?:\.\d+)?", text)


class BugBountyDweAdapter(LegacyOpportunityDweAdapter):
    """Discovers open bug-bounty programs from public program datasets.

    Uses the shared ``LegacyOpportunityDweAdapter`` conversion path so it rides
    the same schema/enum normalization as every other platform — no duplicated
    per-platform mapping logic.
    """

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        self._config = config or {}
        super().__init__(
            None,  # legacy adapter not used; fetch_opportunities is overridden
            name="bugbounty",
            platform=WorkPlatform.HACKERONE,
            category=_CATEGORY_DEFAULT,
            employment_type=EmploymentType.BOUNTY,
            payment_method=PaymentMethod.PLATFORM_CREDIT,
            registration_required=True,
            tier=1,
            analysis_cadence_hours=6,
        )

    async def fetch_opportunities(self) -> list[Opportunity]:
        """Fetch programs across all public bounty datasets concurrently."""
        if self._legacy is not None and self._config.get("use_legacy"):
            return await super().fetch_opportunities()

        jobs = [asyncio.create_task(self._fetch_source(src)) for src in _BOUNTY_DATA_URLS]
        jobs.append(asyncio.create_task(self._fetch_immunefi()))
        jobs.append(asyncio.create_task(self._fetch_sherlock()))
        jobs.append(asyncio.create_task(self._fetch_cantina()))
        jobs.append(asyncio.create_task(self._fetch_hackenproof()))
        results: list[list[Opportunity]] = []
        for job in asyncio.as_completed(jobs):
            try:
                results.append(await job)
            except Exception as exc:  # pragma: no cover
                logger.warning("bugbounty fetch failed for a source: %s", exc)
                results.append([])
        return [o for batch in results for o in batch]

    async def _fetch_source(self, source: str) -> list[Opportunity]:
        data = await self._load_json(_BOUNTY_DATA_URLS[source])
        platform = _PLATFORM_BY_SOURCE[source]
        category = _CATEGORY_DEFAULT

        creds = self._credentials_for(source)
        has_key = bool(creds.get("api_key"))

        out: list[Opportunity] = []
        for prog in data if isinstance(data, list) else []:
            op = self._program_to_opportunity(prog, platform, category, source)
            if op is None:
                continue
            if not has_key:
                # Public grade: submission is not possible yet, but discovery is
                # real. Keep reward only when published, so the strict filter
                # governs the delivery bank honestly.
                op.registration_required = True
            out.append(op)
        return out

    @staticmethod
    async def _load_json(url: str, timeout: int = 20) -> Any:
        import urllib.request

        req = urllib.request.Request(url, headers={"User-Agent": "OWNEX/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (public data only)
            return __import__("json").loads(resp.read())

    async def _fetch_immunefi(self) -> list[Opportunity]:
        """Immunefi Web3 bug-bounty programs (public JSON API, ~6MB)."""
        data = await self._load_json(_IMMUNEFI_URL, timeout=60)
        out: list[Opportunity] = []
        for prog in data if isinstance(data, list) else []:
            if prog.get("isPaused") or prog.get("inviteOnly"):
                continue
            end = prog.get("endDate")
            if end and str(end) < "2026-01-01":  # crude past-date guard; ISO strings compare lexically
                continue
            op = self._immunefi_to_opportunity(prog)
            if op is not None:
                out.append(op)
        return out

    def _immunefi_to_opportunity(self, prog: dict[str, Any]) -> Opportunity | None:
        project = str(prog.get("project") or "").strip()
        slug = str(prog.get("slug") or "").strip()
        if not project and not slug:
            return None
        slug = slug or project.lower().replace(" ", "-")
        max_bounty = float(prog.get("maxBounty") or 0.0)
        langs = [str(x) for x in (prog.get("language") or [])]
        ecos = [str(x) for x in (prog.get("ecosystem") or [])]
        product = [str(x) for x in (prog.get("productType") or [])]
        kyc = bool(prog.get("kyc"))
        is_contract = "Solidity" in langs or "smart_contract" in str(prog.get("programType") or "").lower()

        desc_bits = [f"Immunefi Web3 bug bounty. Max reward ${max_bounty:,.0f}."]
        if ecos:
            desc_bits.append(f"Ecosystems: {', '.join(ecos[:4])}.")
        if product:
            desc_bits.append(f"Product types: {', '.join(product[:4])}.")
        if kyc:
            desc_bits.append("KYC required.")
        if prog.get("launchDate"):
            desc_bits.append(f"Launched {str(prog['launchDate'])[:10]}.")

        return Opportunity(
            id=f"immunefi_{slug}",
            title=f"{project or slug} bug bounty (Immunefi)",
            platform=WorkPlatform.IMMUNEFI,
            category=_CATEGORY_DEFAULT,
            url=f"https://immunefi.com/bug-bounty/{slug}/",
            description=" ".join(desc_bits),
            remote=True,
            payment=max_bounty,
            currency="USD",
            payment_method=PaymentMethod.STABLECOIN,
            international_payment=True,
            difficulty=DifficultyLevel.INTERMEDIATE if is_contract else DifficultyLevel.BEGINNER,
            language_required="english",
            estimated_time_hours=24.0 if is_contract else 12.0,
            experience_required=ExperienceLevel.SENIOR if is_contract else ExperienceLevel.MID,
            portfolio_required=False,
            interview_required=False,
            technical_test_required=False,
            registration_required=False,
            time_to_payout_days=None,
            reputation=0.85,
            risk=0.4,
            payment_proven=True,
            stability=0.8,
            accepts_beginner=not is_contract,
            accepts_freelancers=True,
            accepts_individuals=True,
            accepts_ai_tools=False,  # Immunefi restricts AI-generated reports without substance
            asynchronous=True,
            technology_tags=["bug_bounty", "immunefi", "web3"] + langs + ecos,
            employment_type=EmploymentType.BOUNTY,
        )

    async def _fetch_sherlock(self) -> list[Opportunity]:
        """Sherlock audit contests / bounties (public JSON API, paginated)."""
        out: list[Opportunity] = []
        page = 1
        while page <= 5:  # bounded scan; live contests surface on early pages
            data = await self._load_json(f"{_SHERLOCK_URL}?page={page}")
            items = data.get("items") if isinstance(data, dict) else None
            if not items:
                break
            for item in items:
                status = str(item.get("status") or "").upper()
                if status not in _SHERLOCK_OPEN_STATUSES:
                    continue
                op = self._sherlock_to_opportunity(item)
                if op is not None:
                    out.append(op)
            if not data.get("next_page"):
                break
            page += 1
        return out

    @staticmethod
    def _sherlock_to_opportunity(item: dict[str, Any]) -> Opportunity | None:
        title = str(item.get("title") or "").strip()
        cid = item.get("id")
        if not title or cid is None:
            return None
        prize = float(item.get("prize_pool") or item.get("rewards") or 0.0)
        token = str(item.get("token") or "USDC")
        typ = str(item.get("type_label") or "contest")
        status = str(item.get("status") or "")
        is_bounty = "bounty" in typ.lower()
        ends = item.get("ends_at")
        ends_iso = None
        if isinstance(ends, (int, float)) and ends > 0:
            import datetime as _dt

            ends_iso = _dt.datetime.fromtimestamp(ends, tz=_dt.UTC).isoformat()

        desc_bits = [f"Sherlock {typ} — status {status}."]
        if token:
            desc_bits.append(f"Rewards in {token}.")
        if ends_iso:
            desc_bits.append(f"Ends {ends_iso[:10]}.")
        if item.get("private"):
            desc_bits.append("Private contest.")

        return Opportunity(
            id=f"sherlock_{cid}",
            title=f"{title} (Sherlock)",
            platform=WorkPlatform.SHERLOCK,
            category=_CATEGORY_DEFAULT,
            url=f"https://audits.sherlock.xyz/contests/{cid}",
            description=" ".join(desc_bits),
            remote=True,
            payment=prize,
            currency="USD" if token.upper() in {"USDC", "USDT", "USD"} else token,
            payment_method=PaymentMethod.STABLECOIN if token.upper() in {"USDC", "USDT"} else PaymentMethod.CRYPTO,
            international_payment=True,
            difficulty=DifficultyLevel.ADVANCED,
            language_required="english",
            estimated_time_hours=40.0,
            experience_required=ExperienceLevel.SENIOR,
            portfolio_required=True,
            interview_required=False,
            technical_test_required=False,
            registration_required=bool(item.get("private")),
            time_to_payout_days=None,
            reputation=0.8,
            risk=0.45,
            payment_proven=True,
            stability=0.75,
            accepts_beginner=False,
            accepts_freelancers=True,
            accepts_individuals=True,
            accepts_ai_tools=False,
            asynchronous=True,
            technology_tags=["bug_bounty", "sherlock", "web3", "smart_contract"],
            employment_type=EmploymentType.BOUNTY if is_bounty else EmploymentType.CONTRACT,
        )

    async def _fetch_cantina(self) -> list[Opportunity]:
        """Cantina live bounties — parsed from the opportunities page RSC payload."""
        import re as _re
        import urllib.request

        req = urllib.request.Request(_CANTINA_URL, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310 (public page)
            html = resp.read().decode("utf-8", errors="replace")
        pushes = _re.findall(r'self\.__next_f\.push\(\[1,\\?"(.*?)\\?"\]\)', html, _re.S)
        if not pushes:
            return []
        blob = pushes[0].encode().decode("unicode_escape", errors="replace")
        marker = blob.find('"items":[')
        if marker < 0:
            return []
        try:
            items, _ = __import__("json").JSONDecoder().raw_decode(blob, marker + len('"items":'))
        except Exception as exc:  # noqa: BLE001
            logger.warning("cantina payload parse failed: %s", exc)
            return []
        out: list[Opportunity] = []
        for it in items if isinstance(items, list) else []:
            if str(it.get("status") or "").lower() != "live":
                continue
            op = self._cantina_to_opportunity(it)
            if op is not None:
                out.append(op)
        return out

    @staticmethod
    def _cantina_to_opportunity(item: dict[str, Any]) -> Opportunity | None:
        name = str(item.get("name") or "").strip()
        url = str(item.get("url") or "")
        cid = str(item.get("id") or "")
        if not name or not url:
            return None
        pot = float(item.get("totalRewardPot") or 0.0)
        fee_raw = item.get("submissionFee")
        try:
            fee = float(fee_raw) if fee_raw not in (None, "") else 0.0
        except (TypeError, ValueError):
            fee = 0.0
        kyc = bool(item.get("kycRequired"))
        currency = str(item.get("currencyCode") or "USDC")
        groups = item.get("assetGroups") or []
        group_names = [str(g.get("name") or "") for g in groups if isinstance(g, dict)][:4]

        desc_bits = [f"Cantina bug bounty. Reward pot {currency} {pot:,.0f}."]
        if fee > 0:
            desc_bits.append(f"Submission fee ${fee:.2f} {currency}.")
        if kyc:
            desc_bits.append("KYC required.")
        tf = item.get("timeframe") or {}
        if tf.get("start"):
            desc_bits.append(f"Started {str(tf['start'])[:10]}.")
        if group_names:
            desc_bits.append(f"Scope groups: {', '.join(group_names)}.")

        return Opportunity(
            id=f"cantina_{cid or name}",
            title=f"{name} bug bounty (Cantina)",
            platform=WorkPlatform.CANTINA,
            category=_CATEGORY_DEFAULT,
            url=url,
            description=" ".join(desc_bits),
            remote=True,
            payment=pot,
            currency=currency,
            payment_method=PaymentMethod.CRYPTO,
            international_payment=True,
            difficulty=DifficultyLevel.ADVANCED,
            language_required="english",
            estimated_time_hours=30.0,
            experience_required=ExperienceLevel.SENIOR,
            portfolio_required=False,
            interview_required=False,
            technical_test_required=False,
            registration_required=True,
            time_to_payout_days=None,
            reputation=0.8,
            risk=0.45,
            payment_proven=True,
            stability=0.75,
            accepts_beginner=False,
            accepts_freelancers=True,
            accepts_individuals=True,
            accepts_ai_tools=False,
            asynchronous=True,
            technology_tags=["bug_bounty", "cantina", "web3", "smart_contract"] + group_names,
            employment_type=EmploymentType.BOUNTY,
        )

    async def _fetch_hackenproof(self) -> list[Opportunity]:
        """HackenProof programs — parsed from the Nuxt devalue payload."""
        import re as _re
        import urllib.request

        out: list[Opportunity] = []
        seen_slugs: set[str] = set()
        for page in range(1, _HACKENPROOF_MAX_PAGES + 1):
            url = _HACKENPROOF_URL if page == 1 else f"{_HACKENPROOF_URL}?page={page}"
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310 (public page)
                    html = resp.read().decode("utf-8", errors="replace")
            except Exception as exc:  # noqa: BLE001
                logger.warning("hackenproof page %s fetch failed: %s", page, exc)
                break
            m = _re.search(r'<script[^>]*id="__NUXT_DATA__"[^>]*>(.*?)</script>', html, _re.S)
            if not m:
                break
            try:
                flat = __import__("json").loads(m.group(1))
                programs = _hackenproof_programs(flat)
            except Exception as exc:  # noqa: BLE001
                logger.warning("hackenproof page %s parse failed: %s", page, exc)
                break
            if not programs:
                break
            new = 0
            for p in programs:
                slug = str(p.get("slug") or "")
                if not slug or slug in seen_slugs:
                    continue
                seen_slugs.add(slug)
                op = self._hackenproof_to_opportunity(p)
                if op is not None:
                    out.append(op)
                    new += 1
            if new == 0:
                break
        return out

    @staticmethod
    def _hackenproof_to_opportunity(item: dict[str, Any]) -> Opportunity | None:
        name = str(item.get("name") or "").strip()
        slug = str(item.get("slug") or "").strip()
        if not name or not slug:
            return None
        reward_raw = str(item.get("reward") or "")
        amounts = [float(x.replace(",", "")) for x in _re_findall_amounts(reward_raw)]
        payout = max(amounts) if amounts else 0.0
        langs: list[str] = []
        ptypes: list[str] = []
        meta = item.get("object") or item.get("metadata") or {}
        if isinstance(meta, dict):
            langs = [str(x) for x in (meta.get("languages") or [])]
            ptypes = [str(x) for x in (meta.get("project_types") or meta.get("types") or [])]
        status = str(item.get("status") or item.get("state") or "")

        desc_bits = [f"HackenProof bug bounty program (status: {status or 'active'})."]
        if reward_raw:
            desc_bits.append(f"Advertised reward: {reward_raw}.")
        desc_bits.append("Payout method/asset varies per program — verify before hunting.")
        if ptypes:
            desc_bits.append(f"Types: {', '.join(ptypes[:4])}.")

        return Opportunity(
            id=f"hackenproof_{slug}",
            title=f"{name} bug bounty (HackenProof)",
            platform=WorkPlatform.HACKENPROOF,
            category=_CATEGORY_DEFAULT,
            url=f"https://hackenproof.com/programs/{slug}",
            description=" ".join(desc_bits),
            remote=True,
            payment=payout,
            currency="USD",
            payment_method=PaymentMethod.CRYPTO,
            international_payment=True,
            difficulty=DifficultyLevel.INTERMEDIATE,
            language_required="english",
            estimated_time_hours=16.0,
            experience_required=ExperienceLevel.MID,
            portfolio_required=False,
            interview_required=False,
            technical_test_required=False,
            registration_required=True,
            time_to_payout_days=None,
            reputation=0.6,
            risk=0.5,
            payment_proven=False,
            stability=0.6,
            accepts_beginner=True,
            accepts_freelancers=True,
            accepts_individuals=True,
            accepts_ai_tools=False,
            asynchronous=True,
            technology_tags=["bug_bounty", "hackenproof", "web3"] + langs + ptypes,
            employment_type=EmploymentType.BOUNTY,
        )

    @staticmethod
    def _credentials_for(source: str) -> dict[str, str]:
        """Resolve vault credentials for a platform (empty when not configured)."""
        try:
            from core.credentials.vault import get_platform_credentials

            return get_platform_credentials(source) or {}
        except Exception as exc:  # pragma: no cover
            logger.warning("bugbounty credential lookup failed for %s: %s", source, exc)
            return {}

    def _program_to_opportunity(
        self,
        prog: dict[str, Any],
        platform: WorkPlatform,
        category: OpportunityCategory,
        source: str,
    ) -> Opportunity | None:
        name = str(prog.get("name") or prog.get("handle") or "").strip()
        handle = str(prog.get("handle") or "").strip()
        if not name and not handle:
            return None
        url = str(prog.get("url") or "")
        if not url:
            slug = handle or name.lower().replace(" ", "_")
            url = f"https://{source}.com/{slug}"

        max_payout = float(prog.get("max_payout") or 0.0)
        offers_bounties = bool(prog.get("offers_bounties") or prog.get("offersBounties"))
        submission = str(prog.get("submission_state") or "open")
        if max_payout <= 0 and not offers_bounties:
            # Honest signal: a program that publishes no reward is still open,
            # but treat payout as unknown (0) so the strict bank filters it.
            max_payout = 0.0

        targets = prog.get("targets") or {}
        in_scope = targets.get("in_scope") or []
        scope_desc = "; ".join(str(t.get("target") or t.get("uri") or t.get("name") or t.get("asset_identifier")) for t in in_scope[:3] if isinstance(t, dict))

        # Extra signals some datasets publish (e.g. HackerOne response stats).
        extra_bits: list[str] = []
        resp = prog.get("response_efficiency_percentage")
        if resp:
            extra_bits.append(f"response efficiency {resp}%")
        tta = prog.get("average_time_to_bounty_awarded")
        if tta:
            extra_bits.append(f"avg time to bounty {tta}")
        extra = f" Signals: {'; '.join(extra_bits)}." if extra_bits else ""

        easy = max_payout < 200
        return Opportunity(
            id=f"{source}_{handle or name}",
            title=f"{name} bug bounty",
            platform=platform,
            category=category,
            url=url,
            description=(f"Open bug bounty program. Scope: {scope_desc}{extra}".strip() or f"Open bug bounty program on {source}."),
            remote=True,
            payment=max_payout,
            currency="USD",
            payment_method=PaymentMethod.PLATFORM_CREDIT,
            international_payment=True,
            difficulty=DifficultyLevel.BEGINNER if easy else DifficultyLevel.INTERMEDIATE,
            language_required="english",
            estimated_time_hours=8.0 if easy else 16.0,
            experience_required=ExperienceLevel.NONE,
            portfolio_required=False,
            interview_required=False,
            technical_test_required=False,
            registration_required=(submission != "open"),
            time_to_payout_days=None,
            reputation=0.7,
            risk=0.3,
            payment_proven=False,
            stability=0.6,
            accepts_beginner=True,
            accepts_freelancers=True,
            accepts_individuals=True,
            accepts_ai_tools=True,
            asynchronous=True,
            technology_tags=["bug_bounty", source] + ([str(t) for t in in_scope[:3] if isinstance(t, dict)]),
            employment_type=EmploymentType.BOUNTY,
        )


def build_bugbounty_adapters() -> list[BugBountyDweAdapter]:
    """Build the bug-bounty discovery adapter(s) (one composite covering 4 sources)."""
    try:
        return [BugBountyDweAdapter()]
    except Exception as exc:  # pragma: no cover
        logger.warning("Could not build bugbounty adapter: %s", exc)
        return []
