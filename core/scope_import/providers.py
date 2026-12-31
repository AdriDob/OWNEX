"""Read-only provider adapters for authenticated bug-bounty scope imports.

These adapters only retrieve program metadata and scope documents. They never
probe program assets, mutate platform records, or infer authorization from a
public discovery feed.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote, urlparse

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
    exclusions_text: str = ""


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


def _provider_asset_type(raw_type: Any, identifier: str) -> str:
    """Normalize host-only URL entries to domains; reject ambiguous relative URLs."""
    asset_type = _asset_type(raw_type)
    value = identifier.strip()
    if asset_type != "url" or not value or "://" in value:
        return asset_type
    if value.startswith("*.") and "/" not in value:
        return "wildcard"
    if not any(character in value for character in ("/", "?", "#", ":")):
        return "domain"
    return "other"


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

    def __init__(
        self,
        username: str,
        token: str,
        client: Any | None = None,
        structured_scope_delay: float = 1.25,
    ):
        self.username = username
        self.token = token
        self.client = client
        self.structured_scope_delay = max(0.0, structured_scope_delay)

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
                    raise ScopeProviderError("HackerOne program listing row is missing its handle")
                programs.append(await self._fetch_program(client, raw, handle))
            if len(rows) < self.page_size:
                break
            page += 1
        if page > self.max_pages:
            raise ScopeProviderError("HackerOne program pagination exceeded safety limit")
        return programs

    async def _fetch_paginated(
        self,
        client: Any,
        path: str,
        *,
        delay_seconds: float = 0.0,
    ) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        page = 1
        while page <= self.max_pages:
            if delay_seconds > 0:
                await asyncio.sleep(delay_seconds)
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
        path = f"/hackers/programs/{quote(handle, safe='')}"
        detail = await _get_json(
            client,
            f"{self.api_base}{path}",
            auth=(self.username, self.token),
            headers={"Accept": "application/json"},
        )
        detail_resource = _as_dict(detail.get("data")) or raw_program
        attrs = _resource_attributes(detail_resource)
        scope_rows = await self._fetch_paginated(
            client,
            f"{path}/structured_scopes",
            delay_seconds=self.structured_scope_delay,
        )
        # HackerOne scope_exclusions are reward/report-category exclusions,
        # not an out-of-scope asset list. Preserve them separately in the raw
        # snapshot; never turn them into asset inclusion/exclusion rules.
        exclusions = await self._fetch_paginated(
            client,
            f"{path}/scope_exclusions",
            delay_seconds=self.structured_scope_delay,
        )

        assets: list[ScopeAssetData] = []
        scope_complete = bool(scope_rows)
        scope_notes: list[str] = []
        if not scope_rows:
            scope_notes.append("HackerOne returned no structured-scope records.")
        latest_update = _parse_datetime(attrs.get("updated_at"))
        for row in scope_rows:
            item_attrs = _resource_attributes(row)
            value = str(item_attrs.get("asset_identifier") or "").strip()
            if not value:
                scope_complete = False
                scope_notes.append("A structured-scope row did not expose asset_identifier.")
                continue
            updated = _parse_datetime(item_attrs.get("updated_at"))
            if updated and (latest_update is None or updated > latest_update):
                latest_update = updated
            normalized_asset_type = _provider_asset_type(item_attrs.get("asset_type"), value)
            if normalized_asset_type == "other":
                scope_complete = False
                scope_notes.append("A structured-scope URL is relative or ambiguous and cannot be normalized safely.")
            assets.append(
                ScopeAssetData(
                    source_id=str(row.get("id") or ""),
                    asset_type=normalized_asset_type,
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
        exclusion_lines: list[str] = []
        for exclusion in exclusions:
            exclusion_attrs = _resource_attributes(exclusion)
            category = str(
                exclusion_attrs.get("category")
                or exclusion_attrs.get("name")
                or exclusion.get("id")
                or "Uncategorized exclusion"
            )
            details = str(
                exclusion_attrs.get("details")
                or exclusion_attrs.get("description")
                or ""
            )
            exclusion_lines.append(f"{category}: {details}".rstrip(": "))
        exclusions_text = "HackerOne report/category exclusions (not out-of-scope assets):"
        if exclusion_lines:
            exclusions_text += "\n" + "\n".join(exclusion_lines)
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
            complete=scope_complete,
            completeness_notes=tuple(scope_notes),
            exclusions_text=exclusions_text,
        )

    async def fetch_programs(self, limit: int = 100) -> list[ProgramScopeData]:
        if not self.username or not self.token:
            raise ScopeProviderError("HackerOne requires HACKERONE_API_USERNAME and HACKERONE_API_TOKEN")
        if self.client is not None:
            return await self._fetch(self.client, limit)
        async with httpx.AsyncClient(timeout=20.0) as client:
            return await self._fetch(client, limit)


class BugcrowdScopeProvider:
    """Read-only adapter for the current Bugcrowd Researcher API.

    The current API exposes Programs -> Engagements -> published
    Engagement Briefs. The latest published brief contains a nested scope
    document with target groups and targets. Imported flags are preserved as
    provider facts only; the persistence layer still requires OWNEX review.
    """

    platform = "bugcrowd"
    api_base = "https://api.bugcrowd.com"
    page_size = 100
    max_pages = 100

    def __init__(
        self,
        username: str,
        token: str,
        client: Any | None = None,
        request_delay: float = 1.05,
    ):
        self.username = username
        self.token = token
        self.client = client
        self.request_delay = max(0.0, request_delay)

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Token {self.username}:{self.token}",
            "Accept": "application/vnd.bugcrowd+json",
        }

    async def _fetch_engagement_brief(
        self,
        client: Any,
        engagement_id: str,
    ) -> dict[str, Any] | None:
        if self.request_delay > 0:
            await asyncio.sleep(self.request_delay)
        payload = await _get_json(
            client,
            f"{self.api_base}/engagements/{quote(engagement_id, safe='')}/engagement_briefs",
            params={"page[limit]": 1, "page[offset]": 0},
            headers=self._headers(),
        )
        rows = _as_list(payload.get("data"))
        if not rows:
            return None
        return _as_dict(rows[0])

    def _normalise_scope(
        self,
        brief: dict[str, Any],
        engagement: dict[str, Any],
    ) -> tuple[list[ScopeAssetData], bool, list[str], str]:
        brief_attrs = _resource_attributes(brief)
        scope = _as_dict(brief_attrs.get("scope"))
        groups = _as_list(scope.get("target_groups"))
        redacted = _bool_or_none(brief_attrs.get("redacted"))
        complete = bool(groups) and redacted is False
        notes: list[str] = []
        assets: list[ScopeAssetData] = []

        if redacted is True:
            notes.append("Latest published engagement brief is redacted.")
        elif redacted is None:
            complete = False
            notes.append("Published engagement brief did not expose an explicit redacted flag.")
        if not groups:
            notes.append("Published engagement brief did not expose scope.target_groups.")

        for group in groups:
            group = _as_dict(group)
            group_attrs = _resource_attributes(group)
            group_in_scope = _bool_or_none(group_attrs.get("in_scope"))
            group_name = str(group_attrs.get("name") or "")
            target_rows = _as_list(group_attrs.get("targets")) or _as_list(group.get("targets"))
            if not target_rows:
                complete = False
                notes.append(f"Target group '{group_name or 'unnamed'}' has no targets.")
                continue

            for target in target_rows:
                target = _as_dict(target)
                target_attrs = _resource_attributes(target)
                value = str(
                    target_attrs.get("url_location")
                    or target_attrs.get("uri")
                    or target_attrs.get("ip_address")
                    or target_attrs.get("url")
                    or target_attrs.get("target")
                    or ""
                ).strip()
                if not value:
                    complete = False
                    notes.append("A published target row did not contain a recognized identifier.")
                    continue

                target_in_scope = _bool_or_none(target_attrs.get("in_scope"))
                if target_in_scope is None:
                    target_in_scope = _bool_or_none(target_attrs.get("is_in_scope"))
                # A target-level flag is the most specific provider fact.
                # It may intentionally override the containing group's default
                # (for example, one excluded host inside an included web group).
                provider_in_scope = target_in_scope if target_in_scope is not None else group_in_scope
                if provider_in_scope is None:
                    complete = False
                    notes.append(f"Target '{value}' has no unambiguous in-scope flag at target or group level.")

                bounty_eligible = _bool_or_none(target_attrs.get("eligible_for_bounty"))
                if bounty_eligible is None:
                    bounty_eligible = _bool_or_none(target_attrs.get("bounty_eligible"))
                submission_eligible = _bool_or_none(target_attrs.get("eligible_for_submission"))
                if submission_eligible is None:
                    submission_eligible = _bool_or_none(target_attrs.get("submission_eligible"))

                engagement_id = str(engagement.get("id") or "")
                target_id = str(target.get("id") or target_attrs.get("id") or "")
                group_id = str(group.get("id") or group_attrs.get("id") or "")
                source_id = ":".join(part for part in (engagement_id, group_id, target_id) if part)
                normalized_asset_type = _provider_asset_type(
                    target_attrs.get("category") or target_attrs.get("type"),
                    value,
                )
                if normalized_asset_type == "other":
                    complete = False
                    notes.append(f"Target '{value}' is a relative or ambiguous URL.")
                assets.append(
                    ScopeAssetData(
                        source_id=source_id,
                        asset_type=normalized_asset_type,
                        value=value,
                        provider_in_scope=provider_in_scope,
                        eligible_for_bounty=bounty_eligible,
                        eligible_for_submission=submission_eligible,
                        max_severity=str(target_attrs.get("max_severity") or group_attrs.get("max_severity") or "") or None,
                        instruction=str(
                            target_attrs.get("description")
                            or group_attrs.get("description")
                            or ""
                        ),
                        group_name=group_name,
                        source_updated_at=_parse_datetime(
                            brief_attrs.get("published_at") or brief_attrs.get("updated_at")
                        ),
                        raw={
                            "engagement": engagement,
                            "brief_id": brief.get("id"),
                            "group": group,
                            "target": target,
                        },
                    )
                )

        policy_parts = [
            str(brief_attrs.get(key) or "").strip()
            for key in ("description", "additional_information", "targets_overview")
        ]
        policy_parts = [part for part in policy_parts if part]
        return assets, complete, notes, "\n\n".join(policy_parts)

    def _normalise_relationship_brief(
        self,
        brief: dict[str, Any],
        resource_index: dict[tuple[str, str], dict[str, Any]],
    ) -> tuple[list[ScopeAssetData], bool, list[str], str, dict[str, Any]]:
        """Normalize older JSON:API program_brief relationships without assuming missing scope."""
        brief_attrs = _resource_attributes(brief)
        relationships = _as_dict(brief.get("relationships"))
        group_relationship = _as_dict(relationships.get("target_groups"))
        group_refs = _as_list(group_relationship.get("data"))
        assets: list[ScopeAssetData] = []
        notes: list[str] = []
        redacted = _bool_or_none(brief_attrs.get("redacted"))
        complete = redacted is False

        if redacted is True:
            notes.append("Current program brief is redacted.")
        elif redacted is None:
            notes.append("Current program brief did not expose an explicit redacted flag.")
        if not group_refs:
            complete = False
            notes.append("Current program brief did not expose target-group relationships.")

        normalized_groups: list[dict[str, Any]] = []
        for group_ref in group_refs:
            group_ref = _as_dict(group_ref)
            group_id = str(group_ref.get("id") or "").strip()
            group = resource_index.get(("target_group", group_id)) if group_id else None
            if group is None:
                complete = False
                notes.append("A current program brief target group could not be resolved.")
                continue

            group_attrs = _resource_attributes(group)
            group_name = str(group_attrs.get("name") or "")
            group_flag = _bool_or_none(group_attrs.get("in_scope"))
            target_relationship = _as_dict(_as_dict(group.get("relationships")).get("targets"))
            target_refs = _as_list(target_relationship.get("data"))
            target_meta = _as_dict(target_relationship.get("meta"))
            expected_count = target_meta.get("total_hits")
            returned_count = target_meta.get("count")
            if expected_count is not None:
                try:
                    if int(expected_count) > len(target_refs):
                        complete = False
                        notes.append(
                            f"Target group '{group_name or group_id}' is only partially represented."
                        )
                except (TypeError, ValueError):
                    complete = False
                    notes.append("A current program brief target count was invalid.")
            elif target_relationship.get("links"):
                complete = False
                notes.append("A target group advertises additional targets without a verifiable count.")
            if not target_refs:
                complete = False
                notes.append(f"Target group '{group_name or group_id}' has no resolved target references.")

            normalized_targets: list[dict[str, Any]] = []
            for target_ref in target_refs:
                target_ref = _as_dict(target_ref)
                target_id = str(target_ref.get("id") or "").strip()
                target = resource_index.get(("target", target_id)) if target_id else None
                if target is None:
                    complete = False
                    notes.append("A current program brief target could not be resolved.")
                    continue
                target_attrs = _resource_attributes(target)
                category = target_attrs.get("category") or target_attrs.get("type") or ""
                value = str(
                    target_attrs.get("url_location")
                    or target_attrs.get("uri")
                    or target_attrs.get("ip_address")
                    or target_attrs.get("url")
                    or target_attrs.get("target")
                    or target_attrs.get("endpoint")
                    or target_attrs.get("hostname")
                    or ""
                ).strip()
                # The legacy Researcher API represents website targets by their
                # DNS-looking name field. Only accept that fallback for an
                # unambiguous hostname; display labels are not scope entries.
                if not value:
                    name_candidate = str(target_attrs.get("name") or "").strip()
                    if "." in name_candidate and not any(ch.isspace() for ch in name_candidate):
                        value = name_candidate
                if not value:
                    complete = False
                    notes.append("A current program brief target had no canonical asset identifier.")
                    continue

                target_flag = _bool_or_none(target_attrs.get("in_scope"))
                if target_flag is None:
                    target_flag = _bool_or_none(target_attrs.get("is_in_scope"))
                provider_flag = target_flag if target_flag is not None else group_flag
                if provider_flag is None:
                    complete = False
                    notes.append(f"Target '{value}' has no unambiguous provider in-scope flag.")

                normalized_type = _provider_asset_type(category, value)
                if normalized_type == "other":
                    complete = False
                    notes.append(f"Target '{value}' is a relative or ambiguous URL.")
                normalized_targets.append(
                    {
                        "id": target_id,
                        "attributes": {
                            **target_attrs,
                            "url_location": value,
                            "in_scope": provider_flag,
                        },
                    }
                )
                assets.append(
                    ScopeAssetData(
                        source_id=f"program-brief:{brief.get('id') or ''}:{group_id}:{target_id}",
                        asset_type=normalized_type,
                        value=value,
                        provider_in_scope=provider_flag,
                        eligible_for_bounty=_bool_or_none(target_attrs.get("eligible_for_bounty")),
                        eligible_for_submission=_bool_or_none(target_attrs.get("eligible_for_submission")),
                        max_severity=str(target_attrs.get("max_severity") or group_attrs.get("max_severity") or "") or None,
                        instruction=str(target_attrs.get("description") or group_attrs.get("description") or ""),
                        group_name=group_name,
                        source_updated_at=_parse_datetime(brief_attrs.get("published_at") or brief_attrs.get("updated_at")),
                        raw={"brief": brief, "group": group, "target": target},
                    )
                )
            normalized_groups.append(
                {
                    "id": group_id,
                    "attributes": {
                        **group_attrs,
                        "in_scope": group_flag,
                        "targets": normalized_targets,
                    },
                }
            )

        normalized_brief = {
            **brief,
            "attributes": {
                **brief_attrs,
                "scope": {"target_groups": normalized_groups},
            },
        }
        policy_parts = [
            str(brief_attrs.get(key) or "").strip()
            for key in ("description", "additional_information", "targets_overview")
        ]
        policy_parts = [part for part in policy_parts if part]
        return assets, complete and bool(assets), notes, "\n\n".join(policy_parts), normalized_brief

    async def _fetch(self, client: Any, limit: int) -> list[ProgramScopeData]:
        programs: list[ProgramScopeData] = []
        offset = 0
        for _page in range(self.max_pages):
            payload = await _get_json(
                client,
                f"{self.api_base}/programs",
                params={
                    "include": "engagements",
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
                raw_program = _as_dict(row)
                program_id = str(raw_program.get("id") or "").strip()
                if not program_id:
                    continue

                attrs = _resource_attributes(raw_program)
                relationships = _as_dict(raw_program.get("relationships"))
                engagement_relationship = _as_dict(relationships.get("engagements"))
                engagement_refs = _as_list(engagement_relationship.get("data"))
                engagement_links = _as_dict(engagement_relationship.get("links"))
                raw_related = engagement_links.get("related")
                engagement_related = _as_dict(raw_related)
                engagement_meta = _as_dict(engagement_related.get("meta")) or _as_dict(engagement_relationship.get("meta"))
                expected_engagement_count = engagement_meta.get("total_hits") or engagement_meta.get("count")
                if not engagement_refs:
                    current_brief_ref = _as_dict(
                        _as_dict(relationships.get("current_brief")).get("data")
                    )
                    current_brief_id = str(current_brief_ref.get("id") or "").strip()
                    current_brief = (
                        resource_index.get(("program_brief", current_brief_id))
                        or resource_index.get(("engagement_brief", current_brief_id))
                    ) if current_brief_id else None
                    if current_brief is not None:
                        brief_assets, brief_complete, brief_notes, brief_policy, normalized_brief = (
                            self._normalise_relationship_brief(current_brief, resource_index)
                        )
                        brief_updated = _parse_datetime(
                            _resource_attributes(current_brief).get("published_at")
                            or _resource_attributes(current_brief).get("updated_at")
                        )
                        programs.append(
                            ProgramScopeData(
                                platform=self.platform,
                                platform_program_id=program_id,
                                name=str(attrs.get("name") or attrs.get("code") or program_id),
                                handle=str(attrs.get("code") or ""),
                                program_url=f"https://bugcrowd.com/{attrs.get('code')}" if attrs.get("code") else "",
                                description=str(attrs.get("tagline") or attrs.get("description") or ""),
                                platform_status="unknown",
                                private=bool(attrs.get("private", False)),
                                source_version="bugcrowd-api-v1.4.1",
                                source_updated_at=brief_updated or _parse_datetime(attrs.get("updated_at")),
                                policy_text=brief_policy,
                                assets=brief_assets,
                                raw_program=raw_program,
                                raw_scope={
                                    "engagements": [],
                                    "published_briefs": [normalized_brief],
                                },
                                complete=brief_complete,
                                completeness_notes=tuple(brief_notes),
                            )
                        )
                    else:
                        programs.append(
                            ProgramScopeData(
                                platform=self.platform,
                                platform_program_id=program_id,
                                name=str(attrs.get("name") or attrs.get("code") or program_id),
                                handle=str(attrs.get("code") or ""),
                                program_url=f"https://bugcrowd.com/{attrs.get('code')}" if attrs.get("code") else "",
                                description=str(attrs.get("tagline") or attrs.get("description") or ""),
                                platform_status="unknown",
                                private=False,
                                source_version="bugcrowd-api-v1.4.1",
                                source_updated_at=_parse_datetime(attrs.get("updated_at")),
                                policy_text="",
                                assets=[],
                                raw_program=raw_program,
                                raw_scope={"engagements": [], "published_briefs": []},
                                complete=False,
                                completeness_notes=("Program response did not expose accessible engagements or a resolvable current brief.",),
                            )
                        )
                    continue

                assets: list[ScopeAssetData] = []
                raw_engagements: list[dict[str, Any]] = []
                raw_briefs: list[dict[str, Any]] = []
                notes: list[str] = []
                complete = True
                if expected_engagement_count is not None:
                    try:
                        if int(expected_engagement_count) > len(engagement_refs):
                            complete = False
                            notes.append("Program engagement relationship was only partially included.")
                    except (TypeError, ValueError):
                        complete = False
                        notes.append("Program engagement relationship count was invalid.")
                elif engagement_related.get("href") or isinstance(raw_related, str):
                    complete = False
                    notes.append("Program advertises a related engagements page without a complete count.")
                engagement_states: list[str] = []
                policy_parts: list[str] = []
                latest_updated = _parse_datetime(attrs.get("updated_at"))

                for engagement_ref in engagement_refs:
                    engagement_ref = _as_dict(engagement_ref)
                    engagement_id = str(engagement_ref.get("id") or "").strip()
                    if not engagement_id:
                        complete = False
                        notes.append("Program contained an engagement relationship without an ID.")
                        continue
                    engagement = resource_index.get(("engagement", engagement_id))
                    if engagement is None:
                        # Do not follow untrusted relationship hrefs. Fetch the
                        # canonical provider endpoint using the validated ID.
                        if self.request_delay > 0:
                            await asyncio.sleep(self.request_delay)
                        engagement_payload = await _get_json(
                            client,
                            f"{self.api_base}/engagements/{quote(engagement_id, safe='')}",
                            headers=self._headers(),
                        )
                        engagement = _as_dict(engagement_payload.get("data"))
                    if not engagement:
                        complete = False
                        notes.append(f"Engagement '{engagement_id}' could not be resolved.")
                        continue

                    raw_engagements.append(engagement)
                    engagement_attrs = _resource_attributes(engagement)
                    engagement_state = str(engagement_attrs.get("state") or "unknown")
                    engagement_states.append(engagement_state)
                    brief = await self._fetch_engagement_brief(client, engagement_id)
                    if brief is None:
                        complete = False
                        notes.append(f"Engagement '{engagement_id}' has no published brief.")
                        continue

                    raw_briefs.append(brief)
                    brief_assets, brief_complete, brief_notes, brief_policy = self._normalise_scope(
                        brief,
                        engagement,
                    )
                    assets.extend(brief_assets)
                    complete = complete and brief_complete
                    notes.extend(brief_notes)
                    if brief_policy:
                        policy_parts.append(brief_policy)
                    published_at = _parse_datetime(_resource_attributes(brief).get("published_at"))
                    if published_at and (latest_updated is None or published_at > latest_updated):
                        latest_updated = published_at

                code = str(attrs.get("code") or "")
                name = str(attrs.get("name") or code or program_id)
                status = "active" if any(state.lower() in {"active", "open", "running"} for state in engagement_states) else (
                    "paused" if engagement_states and all(state.lower() in {"cancelled", "canceled", "completed", "ended"} for state in engagement_states) else "unknown"
                )
                programs.append(
                    ProgramScopeData(
                        platform=self.platform,
                        platform_program_id=program_id,
                        name=name,
                        handle=code,
                        program_url=f"https://bugcrowd.com/{code}" if code else "",
                        description=str(attrs.get("tagline") or attrs.get("description") or ""),
                        platform_status=status,
                        private=bool(attrs.get("private", False)),
                        source_version="bugcrowd-api-v1.4.1",
                        source_updated_at=latest_updated,
                        policy_text="\n\n".join(policy_parts),
                        assets=assets,
                        raw_program=raw_program,
                        raw_scope={
                            "engagements": raw_engagements,
                            "published_briefs": raw_briefs,
                        },
                        complete=complete and bool(raw_engagements) and bool(raw_briefs),
                        completeness_notes=tuple(dict.fromkeys(notes)),
                    )
                )

            if len(rows) < self.page_size or len(programs) >= limit:
                break
            offset += len(rows)
        else:
            raise ScopeProviderError("Bugcrowd program pagination exceeded safety limit")
        return programs

    async def fetch_programs(self, limit: int = 100) -> list[ProgramScopeData]:
        if not self.username or not self.token:
            raise ScopeProviderError("Bugcrowd requires BUGCROWD_API_USERNAME and BUGCROWD_API_TOKEN")
        if self.client is not None:
            return await self._fetch(self.client, limit)
        async with httpx.AsyncClient(timeout=25.0) as client:
            return await self._fetch(client, limit)


class IntigritiResearcherScopeProvider:
    """Read-only adapter for Intigriti's documented Researcher API v1 beta."""

    platform = "intigriti"
    api_base = "https://api.intigriti.com/external/researcher"

    def __init__(self, token: str, client: Any | None = None):
        self.token = token
        self.client = client

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}", "Accept": "application/json"}

    @staticmethod
    def _enum_value(value: Any) -> str:
        if isinstance(value, dict):
            return str(value.get("value") or value.get("id") or "")
        return str(value or "")

    @staticmethod
    def _timestamp(value: Any) -> datetime | None:
        if isinstance(value, (int, float)):
            try:
                number = float(value)
                seconds = number / 1000.0 if abs(number) >= 1_000_000_000_000 else number
                return datetime.fromtimestamp(seconds, tz=UTC)
            except (OverflowError, OSError, ValueError):
                return None
        return _parse_datetime(value)

    def _normalise_program(
        self,
        overview: dict[str, Any],
        detail: dict[str, Any],
    ) -> ProgramScopeData:
        program_id = str(detail.get("id") or overview.get("id") or "").strip()
        if not program_id:
            raise ScopeProviderError("Intigriti researcher program detail omitted its stable UUID")

        domains_version = _as_dict(detail.get("domains"))
        domains_content = domains_version.get("content")
        domains_present = isinstance(domains_content, list) and bool(domains_version.get("id"))
        domains = _as_list(domains_content)

        rules_version = _as_dict(detail.get("rulesOfEngagement"))
        rules_content = _as_dict(rules_version.get("content"))
        # Program detail returns the version's content directly. Accept the
        # wrapper form as well for compatibility with the dedicated endpoint.
        rules = _as_dict(rules_content.get("rulesOfEngagement")) or rules_content
        rules_present = bool(rules_version.get("id")) and bool(rules) and bool(rules.get("description"))

        assets: list[ScopeAssetData] = []
        notes: list[str] = []
        complete = domains_present and rules_present
        if not domains_present:
            notes.append("Intigriti response did not expose a versioned domains collection.")
        elif not domains:
            complete = False
            notes.append("Intigriti current domains version contains no domain records.")
        if not rules_present:
            notes.append("Intigriti response did not expose a versioned rules-of-engagement document.")

        for domain in domains:
            domain = _as_dict(domain)
            endpoint = str(domain.get("endpoint") or "").strip()
            domain_id = str(domain.get("id") or "").strip()
            domain_type = self._enum_value(domain.get("type"))
            if not endpoint or not domain_id or not domain_type:
                complete = False
                notes.append("An Intigriti domain row is missing endpoint, ID or type.")
                continue
            description = str(domain.get("description") or "")
            tier = self._enum_value(domain.get("tier"))
            skills = [
                str(_as_dict(skill).get("name") or "")
                for skill in _as_list(domain.get("requiredSkills"))
                if _as_dict(skill).get("name")
            ]
            instruction_parts = [description] if description else []
            if tier:
                instruction_parts.append(f"Intigriti bounty tier: {tier}")
            if skills:
                instruction_parts.append("Required skills: " + ", ".join(skills))
            normalized_asset_type = _provider_asset_type(domain_type, endpoint)
            if normalized_asset_type == "other":
                complete = False
                notes.append(f"Intigriti domain '{endpoint}' is a relative or ambiguous URL.")
            assets.append(
                ScopeAssetData(
                    source_id=domain_id,
                    asset_type=normalized_asset_type,
                    value=endpoint,
                    # The Researcher API's current domains version is the
                    # program's published domain scope. It has no separate
                    # structured out-of-scope flag on DomainViewModel.
                    provider_in_scope=True,
                    eligible_for_bounty=None,
                    eligible_for_submission=None,
                    instruction="\n".join(instruction_parts),
                    source_updated_at=self._timestamp(domains_version.get("createdAt")),
                    raw={"domain": domain, "domains_version": domains_version},
                )
            )

        roe_description = str(rules.get("description") or "")
        testing = _as_dict(rules.get("testingRequirements"))
        policy_parts = [roe_description] if roe_description else []
        if testing:
            import json
            policy_parts.append(
                "Testing requirements: "
                + json.dumps(testing, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
            )
        if rules:
            policy_parts.append(
                "Safe harbour: " + ("yes" if rules.get("safeHarbour") is True else "no/unspecified")
            )

        status = self._enum_value(detail.get("status") or overview.get("status"))
        confidentiality = self._enum_value(
            detail.get("confidentialityLevel") or overview.get("confidentialityLevel")
        )
        web_links = _as_dict(detail.get("webLinks")) or _as_dict(overview.get("webLinks"))
        program_url = str(web_links.get("detail") or "").strip()
        name = str(detail.get("name") or overview.get("name") or program_id)
        handle = str(detail.get("handle") or overview.get("handle") or "")
        timestamps = [
            self._timestamp(domains_version.get("createdAt")),
            self._timestamp(rules_version.get("createdAt")),
        ]
        timestamps = [value for value in timestamps if value is not None]

        return ProgramScopeData(
            platform=self.platform,
            platform_program_id=program_id,
            name=name,
            handle=handle,
            program_url=program_url,
            description="",
            platform_status=status or "unknown",
            private="invite" in confidentiality.lower() or "private" in confidentiality.lower(),
            source_version="intigriti-researcher-api-v1.0-beta",
            source_updated_at=max(timestamps) if timestamps else None,
            policy_text="\n\n".join(policy_parts),
            assets=assets,
            raw_program=overview,
            raw_scope={
                "program_detail": detail,
                "domains_version": domains_version,
                "rules_of_engagement_version": rules_version,
            },
            complete=complete,
            completeness_notes=tuple(dict.fromkeys(notes)),
        )

    async def _fetch(self, client: Any, limit: int) -> list[ProgramScopeData]:
        safe_limit = max(1, min(int(limit), 25))
        payload = await _get_json(
            client,
            f"{self.api_base}/v1/programs",
            params={"limit": safe_limit, "offset": 0},
            headers=self._headers(),
        )
        records = _as_list(payload.get("records"))
        max_count = payload.get("maxCount")
        if not isinstance(max_count, int):
            raise ScopeProviderError("Intigriti researcher API omitted pagination maxCount")

        programs: list[ProgramScopeData] = []
        for overview in records[:safe_limit]:
            overview = _as_dict(overview)
            program_id = str(overview.get("id") or "").strip()
            if not program_id:
                raise ScopeProviderError("Intigriti program overview omitted its UUID")
            detail_payload = await _get_json(
                client,
                f"{self.api_base}/v1/programs/{quote(program_id, safe='')}",
                headers=self._headers(),
            )
            detail = _as_dict(detail_payload.get("program")) or _as_dict(detail_payload.get("record")) or detail_payload
            programs.append(self._normalise_program(overview, detail))
        return programs

    async def fetch_programs(self, limit: int = 100) -> list[ProgramScopeData]:
        if not self.token:
            raise ScopeProviderError("Intigriti requires INTIGRITI_RESEARCHER_TOKEN")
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
            # An injected client is used for deterministic offline tests/tools.
            # The production-owned client uses the provider's conservative rate pacing.
            structured_scope_delay=0.0 if client is not None else 1.25,
        )
    if name == "bugcrowd":
        return BugcrowdScopeProvider(
            username=credentials.get("api_username", ""),
            token=credentials.get("api_token", ""),
            client=client,
        )
    if name == "intigriti":
        return IntigritiResearcherScopeProvider(
            token=credentials.get("researcher_token", ""),
            client=client,
        )
    raise ScopeProviderError(f"Unsupported scope provider: {name}")
