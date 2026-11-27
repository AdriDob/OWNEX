"""Real remote-job feeds → remote_job_matcher (v12 Phase 4).

Public, documented, key-free job APIs only:
- Remotive:      https://remotive.com/api/remote-jobs
- Arbeitnow:     https://www.arbeitnow.com/api/job-board-api
- RemoteOK:      https://remoteok.com/api  (first element is metadata)
- Jobicy:        https://jobicy.com/api/v2/remote-jobs  (geo filter)
- WeWorkRemotely: https://weworkremotely.com/categories/remote-programming-jobs.rss
- Get on Board:  https://www.getonbrd.com/api/v0/categories/programming/jobs  (LatAm/AR)
- Working Nomads: https://www.workingnomads.com/api/exposed_jobs/
- Himalayas:     https://himalayas.app/jobs/api  (locationRestrictions = eligible countries)

Each fetcher returns normalized job dicts compatible with
remote_job_matcher.match_job(). Network failures return [] — never fake data.
"""

from __future__ import annotations

import logging
import re
from datetime import UTC, datetime
from typing import Any

import httpx

from cores.direct_work_engine.models import Opportunity  # noqa: F401  (annotation, future import)
from cores.opportunity.remote_job_matcher import JobPreferences, rank_jobs

logger = logging.getLogger(__name__)

TIMEOUT = 15.0
HEADERS = {"User-Agent": "OWNEX/12.0 (+personal job matcher)"}


def _norm(title: str, company: str, url: str, desc: str, source: str, **extra: Any) -> dict[str, Any]:
    return {
        "title": title,
        "company": company,
        "url": url,
        "description": (desc or "")[:2000],
        "source": source,
        "language": "es",  # feeds are EN-heavy; matcher penalizes via english_required/unknown fields
        "remote": True,
        "published_at": extra.pop("published_at", None),
        **extra,
    }


def fetch_remotive(query: str = "", limit: int = 50) -> list[dict[str, Any]]:
    """Remotive public API — remote jobs worldwide."""
    try:
        params = {"limit": min(limit, 100)}
        if query:
            params["search"] = query
        r = httpx.get("https://remotive.com/api/remote-jobs", params=params, headers=HEADERS, timeout=TIMEOUT)
        r.raise_for_status()
        jobs = []
        for j in (r.json().get("jobs") or [])[:limit]:
            tags = [t.lower() for t in (j.get("tags") or [])]
            salary = j.get("salary") or ""
            jobs.append(
                _norm(
                    j.get("title") or "",
                    j.get("company_name") or "",
                    j.get("url") or "",
                    j.get("description") or "",
                    "remotive",
                    published_at=j.get("publication_date"),
                    salary_raw=salary,
                    english_required=True,  # Remotive board is English-first
                    tags=tags,
                    candidate_ok="argentina" in (j.get("candidate_required_location") or "").lower()
                    or "worldwide" in (j.get("candidate_required_location") or "").lower(),
                )
            )
        return jobs
    except Exception as exc:
        logger.warning("remotive fetch failed: %s", exc)
        return []


def fetch_arbeitnow(query: str = "", limit: int = 50) -> list[dict[str, Any]]:
    """Arbeitnow free job board API."""
    try:
        r = httpx.get("https://www.arbeitnow.com/api/job-board-api", headers=HEADERS, timeout=TIMEOUT)
        r.raise_for_status()
        data = r.json().get("data") or []
        if query:
            q = query.lower()
            data = [j for j in data if q in (j.get("title") or "").lower() or q in (j.get("company_name") or "").lower()]
        jobs = []
        for j in data[:limit]:
            remote = "remote" in (j.get("remote") and "true" or str(j.get("location") or "")).lower() or bool(j.get("remote"))
            jobs.append(
                _norm(
                    j.get("title") or "",
                    j.get("company_name") or "",
                    j.get("url") or "",
                    j.get("description") or "",
                    "arbeitnow",
                    published_at=j.get("created_at"),
                    remote=remote,
                    tags=[t.lower() for t in (j.get("tags") or [])],
                )
            )
        return jobs
    except Exception as exc:
        logger.warning("arbeitnow fetch failed: %s", exc)
        return []


def fetch_remoteok(query: str = "", limit: int = 50) -> list[dict[str, Any]]:
    """RemoteOK public JSON API (first array element is metadata)."""
    try:
        r = httpx.get("https://remoteok.com/api", headers=HEADERS, timeout=TIMEOUT)
        r.raise_for_status()
        data = r.json()
        if isinstance(data, list) and data and isinstance(data[0], dict) and "legal" in data[0]:
            data = data[1:]
        jobs = []
        q = query.lower()
        for j in data[: limit * 2]:
            if len(jobs) >= limit:
                break
            title = j.get("position") or ""
            if q and q not in title.lower() and q not in (j.get("company") or "").lower():
                continue
            salary_min = j.get("salary_min")
            jobs.append(
                _norm(
                    title,
                    j.get("company") or "",
                    j.get("url") or f"https://remoteok.com/remote-jobs/{j.get('id')}",
                    j.get("description") or "",
                    "remoteok",
                    published_at=j.get("date"),
                    salary_min=salary_min,
                    tags=[str(t).lower() for t in (j.get("tags") or [])][:10],
                )
            )
        return jobs
    except Exception as exc:
        logger.warning("remoteok fetch failed: %s", exc)
        return []


def fetch_jobicy(query: str = "", geo: str = "argentina", tag: str = "", limit: int = 50) -> list[dict[str, Any]]:
    """Jobicy public API v2 — supports geo filter (argentina/worldwide/lonely etc)."""
    try:
        params: dict[str, Any] = {"count": min(limit * 2, 100), "geo": geo}
        if tag:
            params["tag"] = tag
        r = httpx.get("https://jobicy.com/api/v2/remote-jobs", params=params, headers=HEADERS, timeout=TIMEOUT)
        r.raise_for_status()
        jobs = []
        q = query.lower()
        for j in r.json().get("jobs") or []:
            title = j.get("jobTitle") or ""
            company = j.get("companyName") or ""
            if q and q not in title.lower() and q not in company.lower():
                continue
            if len(jobs) >= limit:
                break
            job_geo = str(j.get("jobGeo") or "")
            geo_l = job_geo.lower()
            jobs.append(
                _norm(
                    j.get("jobTitle") or "",
                    j.get("companyName") or "",
                    j.get("url") or "",
                    j.get("jobExcerpt") or "",
                    "jobicy",
                    published_at=j.get("pubDate"),
                    remote=True,
                    argentina_ok=("argentina" in geo_l or "latam" in geo_l or "worldwide" in geo_l or "global" in geo_l),
                    salary_min=(j.get("salaryMin") if isinstance(j.get("salaryMin"), (int, float)) else None),
                    tags=[str(t).lower() for t in (j.get("jobIndustry") or [])],
                )
            )
        return jobs
    except Exception as exc:
        logger.warning("jobicy fetch failed: %s", exc)
        return []


def fetch_weworkremotely(query: str = "", limit: int = 50) -> list[dict[str, Any]]:
    """WeWorkRemotely RSS — real programming/remote jobs feed."""
    import xml.etree.ElementTree as ET

    try:
        r = httpx.get(
            "https://weworkremotely.com/categories/remote-programming-jobs.rss",
            headers=HEADERS,
            timeout=TIMEOUT,
        )
        r.raise_for_status()
        root = ET.fromstring(r.text)
        jobs = []
        q = query.lower()
        for item in root.findall(".//item"):
            title = (item.findtext("title") or "").strip()
            if q and q not in title.lower():
                continue
            if len(jobs) >= limit:
                break
            link = (item.findtext("link") or "").strip()
            desc = (item.findtext("description") or "")[:2000]
            pub = item.findtext("pubDate") or ""
            # WWR titles look like "Company: Role"
            company, _, role = title.partition(":")
            jobs.append(
                _norm(
                    role.strip() or title,
                    company.strip() or "WeWorkRemotely",
                    link,
                    desc,
                    "weworkremotely",
                    published_at=pub,
                    remote=True,
                    tags=["programming"],
                )
            )
        return jobs
    except Exception as exc:
        logger.warning("weworkremotely fetch failed: %s", exc)
        return []


_HTML_TAG = re.compile(r"<[^>]+>")
_GOB_OK_GEO = {"argentina", "latam", "latin america", "latinoamérica", "worldwide", "global", "anywhere", "remote"}
_HIMALAYA_OK_GEO = {"argentina", "latam", "latin america", "latinoamérica", "worldwide", "global", "anywhere", "remote"}
_WN_OK_GEO = ("latam", "latin america", "argentina", "global", "worldwide", "anywhere")


def _strip_html(text: str) -> str:
    return _HTML_TAG.sub(" ", text or "").strip()


def _epoch_iso(ts: Any) -> str | None:
    try:
        return datetime.fromtimestamp(float(ts), tz=UTC).isoformat()
    except (TypeError, ValueError, OSError, OverflowError):
        return None


def fetch_getonbrd(query: str = "", limit: int = 50) -> list[dict[str, Any]]:
    """Get on Board public API — LatAm tech jobs incl. Argentina (JSON:API shape)."""
    try:
        r = httpx.get(
            "https://www.getonbrd.com/api/v0/categories/programming/jobs",
            params={"per_page": min(limit * 3, 100), "page": 1},
            headers=HEADERS,
            timeout=TIMEOUT,
        )
        r.raise_for_status()
        data = r.json().get("data") or []
        jobs: list[dict[str, Any]] = []
        q = query.lower()
        for item in data:
            if len(jobs) >= limit:
                break
            a = item.get("attributes") or {}
            title = a.get("title") or ""
            company_id = ((a.get("company") or {}).get("data") or {}).get("id")
            if q and q not in title.lower():
                continue
            geo_tokens = {str(c).lower() for c in (a.get("countries") or [])}
            rz = a.get("remote_zone")
            if isinstance(rz, str):
                geo_tokens.update(t.strip() for t in rz.lower().split(","))
            elif isinstance(rz, list):
                geo_tokens.update(str(t).lower() for t in rz)
            if geo_tokens & _GOB_OK_GEO:
                argentina_ok: bool | None = True
            elif geo_tokens:
                argentina_ok = False
            else:
                argentina_ok = None
            remote = bool(a.get("remote"))
            modality = a.get("remote_modality")
            lang = str(a.get("lang") or "")
            desc = _strip_html(str(a.get("description_headline") or "") + " " + str(a.get("description") or ""))
            # GoB tags are {"data": [{"id": N}]} — ids without names are not usable labels.
            jobs.append(
                _norm(
                    title,
                    "",
                    (item.get("links") or {}).get("public_url") or "",
                    desc,
                    "getonbrd",
                    published_at=_epoch_iso(a.get("published_at")),
                    remote=remote,
                    remote_modality=modality,
                    argentina_ok=argentina_ok,
                    countries_ok=argentina_ok,
                    language="en" if lang == "en" else "es",
                    salary_min=a.get("min_salary"),
                    salary_max=a.get("max_salary"),
                    currency="USD",
                    tags=[],
                    company_id=company_id,
                    applications_count=a.get("applications_count"),
                )
            )
        return jobs
    except Exception as exc:
        logger.warning("getonbrd fetch failed: %s", exc)
        return []


def candidate_to_opportunity(job: dict[str, Any]) -> Opportunity | None:
    """Convert a Get on Board job dict to a canonical Opportunity model.

    Rules:
    - Validate entrada
    - Normalizar campos
    - Conservar URL y procedencia
    - Conservar moneda y rango salarial
    - Distinguir remuneración mensual de recompensas
    - Mantener campos desconocidos como UNKNOWN
    - Ser idempotente
    - Evitar duplicados
    - No escribir ingresos en Ledger
    - No marcar pagos como verificados
    - Mantener catalog_only como nivel de adaptación de la
      fuente si sigue siendo el nivel correcto según sus capacidades
    - No elevarlo por haber demostrado una conversión manual
    """
    from cores.direct_work_engine.models import (
        CompensationType,
        DifficultyLevel,
        EligibilityStatus,
        EmploymentType,
        EntryMechanism,
        ExperienceLevel,
        Opportunity,
        OpportunityCategory,
        PaymentMethod,
        WorkPlatform,
    )

    # Validate entrada
    if not job or not isinstance(job, dict):
        return None

    a = job.get("attributes") or {}
    title = a.get("title")
    if not title:
        return None

    # Normalizar campos - usar valores por defecto canónicos
    company = ""
    url = (job.get("links") or {}).get("public_url") or ""
    description = a.get("description_headline") or a.get("description") or ""

    # País y geografía — todos los tokens, no solo el primero
    geo_tokens = {str(c).lower() for c in (a.get("countries") or [])}
    remote_zone = a.get("remote_zone")
    if isinstance(remote_zone, str):
        geo_tokens.update(t.strip() for t in remote_zone.lower().split(","))
    elif isinstance(remote_zone, list):
        geo_tokens.update(str(t).lower() for t in remote_zone)
    geo_ok = bool(geo_tokens & _GOB_OK_GEO)
    argentina_ok = True if geo_ok else (False if geo_tokens else None)
    remote_raw = a.get("remote")
    remote = remote_raw if isinstance(remote_raw, bool) else None  # tri-state: None = no informado

    # Compensación: distinguir salario mensual de recompensa única.
    # IMPORTANTE: GoB min_salary/max_salary son rangos salariales — NUNCA se
    # copian a `payment` (que representa recompensa por unidad de trabajo).
    # El rango completo se conserva en metadata.salary_min/max + currency.
    salary_min = a.get("min_salary")
    salary_max = a.get("max_salary")

    employment_type_raw = str(a.get("employment_type") or "").lower()
    if employment_type_raw in ("bounty", "bug_bounty"):
        compensation_type = CompensationType.BOUNTY_REWARD
    elif salary_min is not None and salary_max is not None and salary_min > 0:
        # Rangos altos → salario; bajos → probablemente recompensa horaria/tarea.
        # La heurística se documenta en metadata para auditoría.
        if salary_max >= 1000:
            compensation_type = CompensationType.SALARY_MONTHLY
        elif salary_max >= 200:
            compensation_type = CompensationType.HOURLY_COMPENSATION
        else:
            compensation_type = CompensationType.BOUNTY_REWARD
    elif salary_min is not None and salary_min > 0:
        compensation_type = CompensationType.HOURLY_COMPENSATION if salary_min >= 200 else CompensationType.BOUNTY_REWARD
    else:
        compensation_type = CompensationType.UNKNOWN

    currency = str(a.get("currency") or "USD")

    # Construir Opportunity con campos canónicos
    # Determinar employment_type heurísticamente
    employment_type = EmploymentType.CONTRACT  # default
    if a.get("employment_type"):
        et = a["employment_type"].lower()
        if et in ("full_time", "clt", "permanent"):
            employment_type = EmploymentType.FULL_TIME
        elif et in ("part_time", "half_time"):
            employment_type = EmploymentType.PART_TIME
        elif et in ("contract", "contracting"):
            employment_type = EmploymentType.CONTRACT
        elif et in ("freelance", "freelancer"):
            employment_type = EmploymentType.FREELANCE
        elif et in ("bounty", "bug_bounty"):
            employment_type = EmploymentType.BOUNTY
        elif et in ("challenge", "prize"):
            employment_type = EmploymentType.CHALLENGE
        elif et == "prize":
            employment_type = EmploymentType.PRIZE

    # experience_required: NONE por default, no inferir
    experience_required = ExperienceLevel.NONE

    # interview_required: False por defecto (getonbrd no informa)
    interview_required = False

    # language_required: del campo lang, vacío si desconocido
    lang = str(a.get("lang") or "")
    language_required = lang if lang else ""

    # hourly_rate_usd: derivar de salary_min/salary_max si son pequeños
    hourly_rate_usd = None
    if salary_min is not None and salary_max is not None and salary_min > 0 and salary_max > 0 and salary_max < 500:
        # Si el rango es bajo (<500), podría ser hourly
        hourly_rate_usd = (salary_min + salary_max) / 2

    # Elegibilidad: determinar basándose en campos críticos
    # Reglas: requisitos obligatorios desconocidos impiden FULLY_ELIGIBLE
    from cores.direct_work_engine.models import ExperienceRequirement

    # Geografía: argentina_ok deriva de TODOS los geo_tokens (no del primer país).
    country_ok = argentina_ok
    country = ", ".join(sorted(geo_tokens))[:120] if geo_tokens else ""

    # Determinar elegibilidad — UNKNOWN nunca se promueve a FULLY_ELIGIBLE.
    # interview_required=False aquí significa "la fuente no lo informa",
    # no "verificado que no hay entrevista"; por eso el tope es CONDITIONAL.
    # Hard blockers solo con hechos verificados: geo explícitamente excluye,
    # o remote explícitamente False. remote=None (no informado) NO es blocker.
    if argentina_ok is False or remote_raw is False:
        eligibility_status = EligibilityStatus.INELIGIBLE
    elif argentina_ok is True and remote_raw is not False:
        eligibility_status = EligibilityStatus.CONDITIONAL
    else:
        eligibility_status = EligibilityStatus.UNKNOWN

    # Id estable e idempotente, en orden de precedencia:
    # 1. id del item JSON:API  2. hash de URL canónica  3. hash de título.
    import hashlib

    opp_id = str(job.get("id") or "").strip()
    if not opp_id:
        url_key = url.strip().rstrip("/")
        basis = url_key if url_key else title.strip()
        opp_id = "gob-" + hashlib.sha256(basis.encode()).hexdigest()[:16]

    # payment = recompensa por unidad de trabajo. Rangos salararios NO van acá.
    reward_payment = 0.0
    if (
        compensation_type in (CompensationType.BOUNTY_REWARD, CompensationType.TASK_REWARD, CompensationType.PROJECT_BUDGET)
        and salary_max is not None
        and salary_max > 0
    ):
        reward_payment = float(salary_max)

    opp = Opportunity(
        id=opp_id,
        title=title,
        platform=WorkPlatform.GET_ON_BOARD,
        category=OpportunityCategory.SOFTWARE_ENGINEERING,  # se refina abajo
        url=url,
        description=description,
        source="getonbrd",
        source_ref=url,
        metadata={
            "salary_min": salary_min,
            "salary_max": salary_max,
            "currency": currency,
            "countries": sorted(geo_tokens),
            "remote_zone": remote_zone,
            "remote_modality": a.get("remote_modality"),
            "employment_type_raw": employment_type_raw or None,
            "applications_count": a.get("applications_count"),
            "lang": lang or None,
        },
        company=company,
        country=country if country_ok else "",
        remote=remote,
        payment=reward_payment,
        currency=currency,
        payment_method=PaymentMethod.OTHER,
        international_payment=None,  # rail de pago desconocido — no se infiere
        difficulty=DifficultyLevel.INTERMEDIATE,
        language_required=language_required,
        estimated_time_hours=0.0,
        experience_required=experience_required,
        portfolio_required=False,
        interview_required=interview_required,
        technical_test_required=False,
        registration_required=False,
        time_to_payout_days=None,
        reputation=0.5,
        risk=0.5,
        payment_proven=False,  # Nunca marcado True desde getonbrd
        stability=0.5,
        compatibility=0.5,
        accepts_beginner=True,
        accepts_freelancers=True,
        accepts_individuals=True,
        accepts_ai_tools=True,
        asynchronous=True,
        specialization=None,
        technology_tags=[],
        employment_type=employment_type,
        entry_mechanism=EntryMechanism.DIRECT,
        experience_requirement=ExperienceRequirement.NONE,
        hourly_rate_usd=hourly_rate_usd,
        rate_source="getonbrd",
        compensation_type=compensation_type,
        eligibility_status=eligibility_status,
    )

    # Normalizar categoría basada en employment_type y compensation_type
    if employment_type == EmploymentType.BOUNTY or compensation_type == CompensationType.BOUNTY_REWARD:
        opp.category = OpportunityCategory.BUG_BOUNTY
    elif (
        employment_type in (EmploymentType.FULL_TIME, EmploymentType.CONTRACT, EmploymentType.PART_TIME)
        and compensation_type == CompensationType.SALARY_MONTHLY
    ):
        opp.category = OpportunityCategory.SOFTWARE_ENGINEERING
    elif compensation_type == CompensationType.PROJECT_BUDGET:
        opp.category = OpportunityCategory.OPEN_SOURCE

    # kind canónico: la heurística de derive_kind() decide; GoB es empleo
    # salvo bounty/challenge explícitos.
    opp.kind = opp.derive_kind()

    return opp


def fetch_workingnomads(query: str = "", limit: int = 50) -> list[dict[str, Any]]:
    """Working Nomads public jobs API — remote roles, geo in free-text `location`."""
    try:
        r = httpx.get("https://www.workingnomads.com/api/exposed_jobs/", headers=HEADERS, timeout=TIMEOUT)
        r.raise_for_status()
        data = r.json()
        if not isinstance(data, list):
            return []
        jobs: list[dict[str, Any]] = []
        q = query.lower()
        for j in data:
            if len(jobs) >= limit:
                break
            title = j.get("title") or ""
            if q and q not in title.lower() and q not in str(j.get("company_name") or "").lower():
                continue
            loc = str(j.get("location") or "").lower()
            if any(tok in loc for tok in _WN_OK_GEO):
                argentina_ok: bool | None = True
            elif re.search(r"\bonly\b", loc):
                argentina_ok = False
            else:
                argentina_ok = None
            tags = [t.strip().lower() for t in str(j.get("tags") or "").split(",") if t.strip()]
            jobs.append(
                _norm(
                    title,
                    j.get("company_name") or "",
                    j.get("url") or "",
                    _strip_html(str(j.get("description") or "")),
                    "workingnomads",
                    published_at=j.get("pub_date"),
                    remote=True,
                    language="en",
                    english_required=True,
                    argentina_ok=argentina_ok,
                    countries_ok=argentina_ok,
                    geo_restriction=j.get("location"),
                    tags=tags[:10],
                    category=j.get("category_name"),
                )
            )
        return jobs
    except Exception as exc:
        logger.warning("workingnomads fetch failed: %s", exc)
        return []


def fetch_himalayas(query: str = "", limit: int = 50) -> list[dict[str, Any]]:
    """Himalayas public jobs API — locationRestrictions lists eligible countries."""
    try:
        r = httpx.get(
            "https://himalayas.app/jobs/api",
            params={"limit": min(limit * 3, 100), "offset": 0},
            headers=HEADERS,
            timeout=TIMEOUT,
        )
        r.raise_for_status()
        data = r.json().get("jobs") or []
        jobs: list[dict[str, Any]] = []
        q = query.lower()
        for j in data:
            if len(jobs) >= limit:
                break
            title = j.get("title") or ""
            company = j.get("companyName") or ""
            if q and q not in title.lower() and q not in company.lower():
                continue
            restrictions = [str(c).lower() for c in (j.get("locationRestrictions") or [])]
            if not restrictions:
                argentina_ok: bool | None = True  # no restrictions = worldwide
            elif set(restrictions) & _HIMALAYA_OK_GEO:
                argentina_ok = True
            else:
                argentina_ok = False
            desc = j.get("excerpt") or _strip_html(str(j.get("description") or ""))
            jobs.append(
                _norm(
                    title,
                    company,
                    j.get("applicationLink") or "",
                    desc,
                    "himalayas",
                    published_at=_epoch_iso(j.get("pubDate")),
                    remote=True,
                    argentina_ok=argentina_ok,
                    countries_ok=argentina_ok,
                    geo_restrictions=j.get("locationRestrictions") or [],
                    timezone_restrictions=j.get("timezoneRestrictions") or [],
                    salary_min=j.get("minSalary"),
                    salary_max=j.get("maxSalary"),
                    currency=j.get("currency"),
                    employment_type=j.get("employmentType"),
                    seniority=j.get("seniority"),
                    tags=[str(t).lower() for t in (j.get("categories") or [])][:10],
                )
            )
        return jobs
    except Exception as exc:
        logger.warning("himalayas fetch failed: %s", exc)
        return []


FEEDS = {
    "remotive": fetch_remotive,
    "arbeitnow": fetch_arbeitnow,
    "remoteok": fetch_remoteok,
    "jobicy": fetch_jobicy,
    "weworkremotely": fetch_weworkremotely,
    "getonbrd": fetch_getonbrd,
    "workingnomads": fetch_workingnomads,
    "himalayas": fetch_himalayas,
}


def fetch_all(query: str = "", limit_per_feed: int = 50, feeds: list[str] | None = None) -> list[dict[str, Any]]:
    """Fetch from all (or selected) feeds and merge."""
    out: list[dict[str, Any]] = []
    for name, fn in FEEDS.items():
        if feeds and name not in feeds:
            continue
        out.extend(fn(query=query, limit=limit_per_feed))
    return out


def search_remote_jobs(query: str = "", profile: dict[str, Any] | None = None, prefs: JobPreferences | None = None, limit: int = 50) -> list[dict[str, Any]]:
    """Fetch real jobs, score with remote_job_matcher, return ranked list."""
    jobs = fetch_all(query=query, limit_per_feed=max(limit, 50))
    return rank_jobs(jobs, profile=profile, prefs=prefs)[:limit]
