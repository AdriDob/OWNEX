"""Read-only provider adapters for authenticated bug-bounty scope imports.

These adapters only retrieve program metadata and scope documents. They never
probe program assets, mutate platform records, or infer authorization from a
public discovery feed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlparse

import httpx


class ScopeProviderError(RuntimeError):
    """Raised when a provider scope fetch is incomplete or unauthorized."""


@dataclass(frozen=True, slots=True)
class ScopeAssetData:
    source_id: str
    asset_type: str
    value: str
    provider_in_scope: bool | None
    eligible_for_bounty: bool | None = None
    eligible_for_submission: bool | None = None
    max_severity: str | None = None
    instruction: str = ""
    group_name: str = ""
    source_updated_at: datetime | None = None
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ProgramScopeData:
    platform: str
    platform_program_id: str
    name: str
    handle: str
    program_url: str
    description: str
    platform_status: str
    private: bool
    source_version: str
    source_updated_at: datetime | None
    policy_text: str
    assets: list[ScopeAssetData]
    raw_program: dict[str, Any]
    raw_scope: dict[str, Any]
    complete: bool
    completeness_notes: tuple[str, ...] = ()


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _resource_attributes(resource: Any) -> dict[str, Any]:
    resource = _as_dict(resource)
    return _as_dict(resource.get("attributes")) or resource


def _parse_datetime(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=UTC)
        return parsed.astimezone(UTC)
    except ValueError:
        return None


def _bool_or_none(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    return None


def _asset_type(value: Any) -> str:
    original = str(value or "other").strip()
    normalized = original.lower().replace("-", "_").replace(" ", "_")
    aliases = {
        "url": "url",
        "website": "url",
        "web_application": "url",
        "domain": "domain",
        "subdomain": "domain",
        "wildcard": "wildcard",
        "ip": "ip",
        "ip_address": "ip",
        "cidr": "ip_range",
        "ip_range": "ip_range",
        "api": "api_endpoint",
        "api_endpoint": "api_endpoint",
        "mobile": "mobile_app",
        "mobile_app": "mobile_app",
        "android": "mobile_app",
        "ios": "mobile_app",
        "smart_contract": "smart_contract",
        "blockchain": "smart_contract",
        "source_code": "source_code",
        "repository": "source_code",
        "binary": "binary",
        "graphql": "graphql",
    }
    return aliases.get(normalized, "other")


def _same_provider_url(url: str, expected_host: str) -> bool:
    parsed = urlparse(url)
    return parsed.scheme == "https" and parsed.hostname == expected_host and not parsed.username and not parsed.password


async def _get_json(
    client: Any,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    auth: tuple[str, str] | None = None,
) -> dict[str, Any]:
    response = await client.get(url, params=params, headers=headers, auth=auth)
    status = int(getattr(response, "status_code", 0))
    if status < 200 or status >= 300:
        # Keep error output free of auth headers and response body contents.
        raise ScopeProviderError(f"Provider GET failed with HTTP {status}: {urlparse(url).path}")
    try:
        payload = response.json()
    except Exception as exc:
        raise ScopeProviderError(f"Provider returned invalid JSON: {urlparse(url).path}") from exc
    if not isinstance(payload, dict):
        raise ScopeProviderError(f"Provider returned an unexpected JSON root: {urlparse(url).path}")
    return payload


class HackerOneScopeProvider:
    platform = "hackerone"
    api_base = "https://api.hackerone.com/v1"
    page_size = 100
    max_pages = 100

    def __init__(self, username: str, token: str, client: Any | None = None):
        self.username = username
        self.token = token
        self.client = client

    async def _fetch(self, client: Any, limit: int) -> list[ProgramScopeData]:
        programs: list[ProgramScopeData] = []
        page = 1
        while page <= self.max_pages and len(programs) < limit:
            listing = await _get_json(
                client,
                f"{self.api_base}/hackers/programs",
                params={"page[number]": page, "page[size]": self.page_size},
                auth=(self.username, self.token),
                headers={"Accept": "application/json"},
            )
            rows = _as_list(listing.get("data"))
            for row in rows:
                if len(programs) >= limit:
                    break
                raw = _as_dict(row)
                attrs = _resource_attributes(raw)
                handle = str(attrs.get("handle") or "").strip()
                if not handle:
                    continue
                programs.append(await self._fetch_program(client, raw, handle))
            if len(rows) < self.page_size:
                break
            page += 1
        if page > self.max_pages:
            raise ScopeProviderError("HackerOne program pagination exceeded safety limit")
        return programs

    async def _fetch_paginated(self, client: Any, path: str) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        page = 1
        while page <= self.max_pages:
            payload = await _get_json(
                client,
                f"{self.api_base}{path}",
                params={"page[number]": page, "page[size]": self.page_size},
                auth=(self.username, self.token),
                headers={"Accept": "application/json"},
            )
            rows = _as_list(payload.get("data"))
            results.extend(_as_dict(item) for item in rows)
            if len(rows) < self.page_size:
                return results
            page += 1
        raise ScopeProviderError(f"HackerOne pagination exceeded safety limit: {path}")

    async def _fetch_program(self, client: Any, raw_program: dict[str, Any], handle: str) -> ProgramScopeData:
        path = f"/hackers/programs/{handle}"
        detail = await _get_json(
            client,
            f"{self.api_base}{path}",
            auth=(self.username, self.token),
            headers={"Accept": "application/json"},
        )
        detail_resource = _as_dict(detail.get("data")) or raw_program
        attrs = _resource_attributes(detail_resource)
        scope_rows = await self._fetch_paginated(client, f"{path}/structured_scopes")
        exclusions = await self._fetch_paginated(client, f"{path}/scope_exclusions")

        assets: list[ScopeAssetData] = []
        latest_update = _parse_datetime(attrs.get("updated_at"))
        for row in scope_rows:
            item_attrs = _resource_attributes(row)
            value = str(item_attrs.get("asset_identifier") or "").strip()
            if not value:
                continue
            updated = _parse_datetime(item_attrs.get("updated_at"))
            if updated and (latest_update is None or updated > latest_update):
                latest_update = updated
            assets.append(
                ScopeAssetData(
                    source_id=str(row.get("id") or ""),
                    asset_type=_asset_type(item_attrs.get("asset_type")),
                    value=value,
                    # Membership in structured_scopes is kept separately from
                    # bounty/submission eligibility. No scan authorization is set here.
                    provider_in_scope=True,
                    eligible_for_bounty=_bool_or_none(item_attrs.get("eligible_for_bounty")),
                    eligible_for_submission=_bool_or_none(item_attrs.get("eligible_for_submission")),
                    max_severity=str(item_attrs.get("max_severity") or "") or None,
                    instruction=str(item_attrs.get("instruction") or ""),
                    source_updated_at=updated,
                    raw=row,
                )
            )

        policy_text = str(attrs.get("policy") or "")
        raw_scope = {
            "structured_scopes": scope_rows,
            "scope_exclusions": exclusions,
            "program_detail": detail,
        }
        name = str(attrs.get("name") or attrs.get("handle") or handle)
        return ProgramScopeData(
            platform=self.platform,
            platform_program_id=handle,
            name=name,
            handle=handle,
            program_url=f"https://hackerone.com/{handle}",
            description=str(attrs.get("description") or ""),
            platform_status=str(attrs.get("submission_state") or attrs.get("state") or "unknown"),
            private=str(attrs.get("state") or "").lower() in {"private_mode", "invitation_only"},
            source_version="hacker-api-v1",
            source_updated_at=latest_update,
            policy_text=policy_text,
            assets=assets,
            raw_program=raw_program,
            raw_scope=raw_scope,
            complete=True,
        )

    async def fetch_programs(self, limit: int = 100) -> list[ProgramScopeData]:
        if not self.username or not self.token:
            raise ScopeProviderError("HackerOne requires HACKERONE_API_USERNAME and HACKERONE_API_TOKEN")
        if self.client is not None:
            return await self._fetch(self.client, limit)
        async with httpx.AsyncClient(timeout=20.0) as client:
            return await self._fetch(client, limit)


class BugcrowdScopeProvider:
    platform = "bugcrowd"
    api_base = "https://api.bugcrowd.com"
    page_size = 100
    max_pages = 100

    def __init__(self, username: str, token: str, client: Any | None = None):
        self.username = username
        self.token = token
        self.client = client

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Token {self.username}:{self.token}",
            "Accept": "application/vnd.bugcrowd+json",
        }

    async def _fetch(self, client: Any, limit: int) -> list[ProgramScopeData]:
        programs: list[ProgramScopeData] = []
        offset = 0
        for _page in range(self.max_pages):
            payload = await _get_json(
                client,
                f"{self.api_base}/programs",
                params={
                    "include": "current_brief.target_groups.targets",
                    "fields[program]": "code,name,current_brief",
                    "fields[program_brief]": "target_groups",
                    "fields[target_group]": "name,targets",
                    "fields[target]": "name,category,description,uri,ip_address",
                    "page[limit]": self.page_size,
                    "page[offset]": offset,
                },
                headers=self._headers(),
            )
            rows = _as_list(payload.get("data"))
            included = _as_list(payload.get("included"))
            resource_index = {
                (str(item.get("type") or ""), str(item.get("id") or "")): _as_dict(item)
                for item in included
                if isinstance(item, dict)
            }
            for row in rows:
                if len(programs) >= limit:
                    break
                parsed = self._normalise_program(_as_dict(row), resource_index, included)
                if parsed is not None:
                    programs.append(parsed)
            if len(rows) < self.page_size or len(programs) >= limit:
                break
            offset += len(rows)
        else:
            raise ScopeProviderError("Bugcrowd program pagination exceeded safety limit")
        return programs

    def _normalise_program(
        self,
        row: dict[str, Any],
        resource_index: dict[tuple[str, str], dict[str, Any]],
        included: list[Any],
    ) -> ProgramScopeData | None:
        attrs = _resource_attributes(row)
        program_id = str(row.get("id") or "").strip()
        if not program_id:
            return None
        relationships = _as_dict(row.get("relationships"))
        brief_ref = _as_dict(_as_dict(relationships.get("current_brief")).get("data"))
        brief = resource_index.get(("program_brief", str(brief_ref.get("id") or "")), {})
        brief_attrs = _resource_attributes(brief)
        brief_relationships = _as_dict(brief.get("relationships"))
        group_refs = _as_list(_as_dict(brief_relationships.get("target_groups")).get("data"))

        assets: list[ScopeAssetData] = []
        complete = bool(brief and group_refs)
        raw_groups: list[dict[str, Any]] = []
        raw_targets: list[dict[str, Any]] = []
        for group_ref in group_refs:
            group_ref = _as_dict(group_ref)
            group_id = str(group_ref.get("id") or "")
            group = resource_index.get(("target_group", group_id), {})
            if not group:
                complete = False
                continue
            raw_groups.append(group)
            group_attrs = _resource_attributes(group)
            group_in_scope = _bool_or_none(group_attrs.get("in_scope"))
            if group_in_scope is None:
                group_in_scope = _bool_or_none(group_attrs.get("is_in_scope"))
            group_name = str(group_attrs.get("name") or "")
            group_relationships = _as_dict(group.get("relationships"))
            target_refs = _as_list(_as_dict(group_relationships.get("targets")).get("data"))
            embedded_targets = _as_list(group_attrs.get("targets"))
            if not target_refs and embedded_targets:
                target_rows = [(_as_dict(item), _as_dict(item)) for item in embedded_targets]
            else:
                target_rows = []
                for target_ref in target_refs:
                    target_id = str(_as_dict(target_ref).get("id") or "")
                    target = resource_index.get(("target", target_id), {})
                    if not target:
                        complete = False
                        continue
                    target_rows.append((target, _as_dict(target_ref)))
            for target, target_ref in target_rows:
                target_id = str(target.get("id") or target_ref.get("id") or "")
                raw_targets.append(target)
                target_attrs = _resource_attributes(target)
                value = str(
                    target_attrs.get("uri")
                    or target_attrs.get("ip_address")
                    or target_attrs.get("name")
                    or ""
                ).strip()
                if not value:
                    complete = False
                    continue
                own_in_scope = _bool_or_none(target_attrs.get("in_scope"))
                if own_in_scope is None:
                    own_in_scope = _bool_or_none(target_attrs.get("is_in_scope"))
                provider_in_scope = own_in_scope if own_in_scope is not None else group_in_scope
                if provider_in_scope is None:
                    complete = False
                assets.append(
                    ScopeAssetData(
                        source_id=target_id,
                        asset_type=_asset_type(target_attrs.get("category")),
                        value=value,
                        provider_in_scope=provider_in_scope,
                        instruction=str(target_attrs.get("description") or ""),
                        group_name=group_name,
                        raw=target,
                    )
                )

        url = str(attrs.get("url") or "")
        code = str(attrs.get("code") or "")
        name = str(attrs.get("name") or code or program_id)
        policy_text = str(brief_attrs.get("description") or brief_attrs.get("content") or "")
        return ProgramScopeData(
            platform=self.platform,
            platform_program_id=program_id,
            name=name,
            handle=code,
            program_url=url or (f"https://bugcrowd.com/{code}" if code else ""),
            description=str(attrs.get("tagline") or attrs.get("description") or ""),
            platform_status=str(attrs.get("state") or attrs.get("status") or "unknown"),
            private=bool(attrs.get("private", False)),
            source_version="bugcrowd-api-v1-jsonapi",
            source_updated_at=_parse_datetime(attrs.get("updated_at")),
            policy_text=policy_text,
            assets=assets,
            raw_program=row,
            raw_scope={"brief": brief, "groups": raw_groups, "targets": raw_targets},
            complete=complete,
            completeness_notes=() if complete else ("Some target groups or explicit in-scope flags were unavailable.",),
        )

    async def fetch_programs(self, limit: int = 100) -> list[ProgramScopeData]:
        if not self.username or not self.token:
            raise ScopeProviderError("Bugcrowd requires BUGCROWD_API_USERNAME and BUGCROWD_API_TOKEN")
        if self.client is not None:
            return await self._fetch(self.client, limit)
        async with httpx.AsyncClient(timeout=25.0) as client:
            return await self._fetch(client, limit)


class IntigritiResearcherScopeProvider:
    """Legacy researcher API adapter; imported snapshots remain unverified.

    This adapter intentionally does not use the company-admin API or its
    credentials. The researcher-v1 endpoint may be unavailable for some
    accounts/programs; failures are surfaced rather than falling back to a
    public scraper or inventing an authorization decision.
    """

    platform = "intigriti"
    api_base = "https://api.intigriti.com/external/researcher/v1"
    page_size = 100
    max_pages = 100

    def __init__(self, token: str, client: Any | None = None):
        self.token = token
        self.client = client

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}", "Accept": "application/json"}

    async def _fetch(self, client: Any, limit: int) -> list[ProgramScopeData]:
        programs: list[ProgramScopeData] = []
        offset = 0
        for _page in range(self.max_pages):
            payload = await _get_json(
                client,
                f"{self.api_base}/programs",
                params={"offset": offset, "limit": self.page_size},
                headers=self._headers(),
            )
            rows = _as_list(payload.get("data")) or _as_list(payload.get("programs"))
            if not rows and isinstance(payload.get("data"), dict):
                rows = _as_list(payload["data"].get("items"))
            for row in rows:
                if len(programs) >= limit:
                    break
                raw = _as_dict(row)
                program_id = str(raw.get("id") or _resource_attributes(raw).get("id") or "").strip()
                if not program_id:
                    continue
                detail = await _get_json(
                    client,
                    f"{self.api_base}/programs/{program_id}",
                    headers=self._headers(),
                )
                programs.append(self._normalise_program(raw, detail))
            if len(rows) < self.page_size or len(programs) >= limit:
                break
            offset += len(rows)
        else:
            raise ScopeProviderError("Intigriti program pagination exceeded safety limit")
        return programs

    def _normalise_program(self, raw: dict[str, Any], detail_payload: dict[str, Any]) -> ProgramScopeData:
        detail = _as_dict(detail_payload.get("data")) or detail_payload
        attrs = _resource_attributes(detail)
        scope = _as_dict(attrs.get("scope") or detail.get("scope"))
        in_scope_rows = _as_list(scope.get("in_scope") or scope.get("inScope"))
        out_scope_rows = _as_list(scope.get("out_of_scope") or scope.get("outOfScope"))
        complete = bool(in_scope_rows or out_scope_rows)
        assets: list[ScopeAssetData] = []
        for included, provider_in_scope in ((in_scope_rows, True), (out_scope_rows, False)):
            for item in included:
                item = _as_dict(item)
                value = str(
                    item.get("target")
                    or item.get("endpoint")
                    or item.get("value")
                    or item.get("asset")
                    or ""
                ).strip()
                if not value:
                    complete = False
                    continue
                eligible = _bool_or_none(item.get("bounty_eligible"))
                if eligible is None:
                    eligible = _bool_or_none(item.get("eligible_for_bounty"))
                assets.append(
                    ScopeAssetData(
                        source_id=str(item.get("id") or ""),
                        asset_type=_asset_type(item.get("type") or item.get("asset_type")),
                        value=value,
                        provider_in_scope=provider_in_scope,
                        eligible_for_bounty=eligible,
                        eligible_for_submission=_bool_or_none(item.get("eligible_for_submission")),
                        max_severity=str(item.get("max_severity") or "") or None,
                        instruction=str(item.get("description") or ""),
                        group_name=str(item.get("group") or ""),
                        source_updated_at=_parse_datetime(item.get("updated_at")),
                        raw=item,
                    )
                )
        program_id = str(raw.get("id") or attrs.get("id") or "")
        handle = str(attrs.get("handle") or raw.get("handle") or "")
        name = str(attrs.get("name") or raw.get("name") or handle or program_id)
        latest_update = _parse_datetime(attrs.get("updated_at"))
        return ProgramScopeData(
            platform=self.platform,
            platform_program_id=program_id,
            name=name,
            handle=handle,
            program_url=str(attrs.get("url") or raw.get("url") or ""),
            description=str(attrs.get("description") or ""),
            platform_status=str(attrs.get("status") or raw.get("status") or "unknown"),
            private=bool(attrs.get("private", raw.get("private", False))),
            source_version="intigriti-researcher-v1",
            source_updated_at=latest_update,
            policy_text=str(attrs.get("rules_of_engagement") or attrs.get("rulesOfEngagement") or ""),
            assets=assets,
            raw_program=raw,
            raw_scope=detail_payload,
            complete=complete,
            completeness_notes=() if complete else ("Researcher API response did not expose a recognized in_scope/out_of_scope collection.",),
        )

    async def fetch_programs(self, limit: int = 100) -> list[ProgramScopeData]:
        if not self.token:
            raise ScopeProviderError("Intigriti researcher import requires INTIGRITI_API_TOKEN")
        if self.client is not None:
            return await self._fetch(self.client, limit)
        async with httpx.AsyncClient(timeout=25.0) as client:
            return await self._fetch(client, limit)


def make_scope_provider(platform: str, credentials: dict[str, str], client: Any | None = None) -> Any:
    name = platform.strip().lower()
    if name == "hackerone":
        return HackerOneScopeProvider(
            username=credentials.get("api_username", ""),
            token=credentials.get("api_token", ""),
            client=client,
        )
    if name == "bugcrowd":
        return BugcrowdScopeProvider(
            username=credentials.get("api_username", ""),
            token=credentials.get("api_token", ""),
            client=client,
        )
    if name == "intigriti":
        return IntigritiResearcherScopeProvider(token=credentials.get("api_token", ""), client=client)
    raise ScopeProviderError(f"Unsupported scope provider: {name}")
