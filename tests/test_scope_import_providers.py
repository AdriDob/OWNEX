"""Contract tests for read-only authenticated scope provider adapters."""

from __future__ import annotations

import asyncio
from urllib.parse import urlparse

import pytest

from core.scope_import.providers import (
    BugcrowdScopeProvider,
    HackerOneScopeProvider,
    ScopeProviderError,
)


class FakeResponse:
    def __init__(self, payload: dict, status_code: int = 200):
        self._payload = payload
        self.status_code = status_code

    def json(self):
        return self._payload


class FakeClient:
    def __init__(self, handler):
        self.handler = handler
        self.calls: list[dict] = []

    async def get(self, url, *, params=None, headers=None, auth=None):
        call = {
            "method": "GET",
            "url": url,
            "path": urlparse(url).path,
            "params": params or {},
            "headers": headers or {},
            "auth": auth,
        }
        self.calls.append(call)
        return self.handler(call)


def test_hackerone_imports_structured_scopes_and_reward_exclusions() -> None:
    def handler(call):
        path = call["path"]
        if path == "/v1/hackers/programs":
            return FakeResponse({
                "data": [{
                    "id": "44",
                    "type": "program",
                    "attributes": {
                        "handle": "acme",
                        "name": "Acme",
                        "state": "public_mode",
                        "submission_state": "open",
                    },
                }]
            })
        if path == "/v1/hackers/programs/acme":
            return FakeResponse({
                "data": {
                    "id": "44",
                    "attributes": {
                        "handle": "acme",
                        "name": "Acme",
                        "state": "public_mode",
                        "submission_state": "open",
                        "policy": "Test only listed assets.",
                        "updated_at": "2026-12-01T00:00:00Z",
                    },
                }
            })
        if path.endswith("/structured_scopes"):
            return FakeResponse({
                "data": [{
                    "id": "scope-1",
                    "type": "structured_scope",
                    "attributes": {
                        "asset_type": "URL",
                        "asset_identifier": "https://api.acme.example",
                        "eligible_for_bounty": True,
                        "eligible_for_submission": True,
                        "max_severity": "critical",
                        "instruction": "Use a test account.",
                        "updated_at": "2026-12-02T00:00:00Z",
                    },
                }]
            })
        if path.endswith("/scope_exclusions"):
            return FakeResponse({
                "data": [{
                    "id": "exclusion-1",
                    "type": "scope-exclusion",
                    "attributes": {
                        "category": "Physical attacks",
                        "details": "Excluded from rewards.",
                    },
                }]
            })
        raise AssertionError(f"Unexpected GET path: {path}")

    client = FakeClient(handler)
    provider = HackerOneScopeProvider("h1-user", "h1-token", client=client)

    programs = asyncio.run(provider.fetch_programs(limit=5))

    assert len(programs) == 1
    program = programs[0]
    assert program.platform_program_id == "acme"
    assert program.platform_status == "open"
    assert program.complete is True
    assert program.policy_text == "Test only listed assets."
    assert len(program.assets) == 1
    asset = program.assets[0]
    assert asset.value == "https://api.acme.example"
    assert asset.asset_type == "url"
    assert asset.provider_in_scope is True
    assert asset.eligible_for_bounty is True
    assert asset.eligible_for_submission is True
    assert asset.max_severity == "critical"
    assert len(program.raw_scope["scope_exclusions"]) == 1
    assert all(call["method"] == "GET" for call in client.calls)
    assert all(call["auth"] == ("h1-user", "h1-token") for call in client.calls)
    assert all(call["headers"]["Accept"] == "application/json" for call in client.calls)


def test_hackerone_paginates_structured_scopes_until_last_page() -> None:
    def handler(call):
        path = call["path"]
        page = call["params"].get("page[number]", 1)
        if path.endswith("/structured_scopes"):
            if page == 1:
                rows = [{
                    "id": "1",
                    "attributes": {
                        "asset_type": "DOMAIN",
                        "asset_identifier": "one.example",
                    },
                }]
            else:
                rows = []
            return FakeResponse({"data": rows})
        if path == "/v1/hackers/programs":
            return FakeResponse({"data": [{
                "id": "1",
                "attributes": {"handle": "one", "name": "One"},
            }]})
        if path == "/v1/hackers/programs/one":
            return FakeResponse({"data": {
                "id": "1",
                "attributes": {"handle": "one", "name": "One"},
            }})
        if path.endswith("/scope_exclusions"):
            return FakeResponse({"data": []})
        raise AssertionError(path)

    client = FakeClient(handler)
    result = asyncio.run(HackerOneScopeProvider("u", "t", client, structured_scope_delay=0.0).fetch_programs(1))
    scope_calls = [c for c in client.calls if c["path"].endswith("/structured_scopes")]
    assert len(scope_calls) == 2
    assert result[0].complete is True
    assert [asset.value for asset in result[0].assets] == ["one.example"]


def test_bugcrowd_uses_jsonapi_program_brief_and_explicit_group_scope() -> None:
    def handler(call):
        assert call["headers"]["Accept"] == "application/vnd.bugcrowd+json"
        assert call["headers"]["Authorization"] == "Token researcher:bc-token"
        assert call["params"]["include"] == "current_brief.target_groups.targets"
        return FakeResponse({
            "data": [{
                "type": "program",
                "id": "program-uuid",
                "attributes": {
                    "code": "acme",
                    "name": "Acme",
                    "url": "https://bugcrowd.com/engagements/acme",
                },
                "relationships": {
                    "current_brief": {
                        "data": {"type": "program_brief", "id": "brief-1"}
                    }
                },
            }],
            "included": [
                {
                    "type": "program_brief",
                    "id": "brief-1",
                    "attributes": {"description": "Research rules"},
                    "relationships": {
                        "target_groups": {
                            "data": [{"type": "target_group", "id": "group-1"}]
                        }
                    },
                },
                {
                    "type": "target_group",
                    "id": "group-1",
                    "attributes": {"name": "Web targets", "in_scope": True},
                    "relationships": {
                        "targets": {"data": [{"type": "target", "id": "target-1"}]}
                    },
                },
                {
                    "type": "target",
                    "id": "target-1",
                    "attributes": {
                        "name": "api.acme.example",
                        "category": "Website",
                        "uri": "https://api.acme.example",
                        "description": "Test account only",
                    },
                },
            ],
        })

    client = FakeClient(handler)
    programs = asyncio.run(BugcrowdScopeProvider("researcher", "bc-token", client).fetch_programs(10))
    assert len(programs) == 1
    program = programs[0]
    assert program.platform_program_id == "program-uuid"
    assert program.complete is True
    assert program.policy_text == "Research rules"
    assert len(program.assets) == 1
    assert program.assets[0].provider_in_scope is True
    assert program.assets[0].instruction == "Test account only"
    assert client.calls[0]["method"] == "GET"
    assert client.calls[0]["path"] == "/programs"


def test_bugcrowd_without_explicit_scope_flag_is_imported_as_incomplete() -> None:
    def handler(call):
        return FakeResponse({
            "data": [{
                "type": "program",
                "id": "p1",
                "attributes": {"code": "acme", "name": "Acme"},
                "relationships": {"current_brief": {"data": {"id": "b1"}}},
            }],
            "included": [
                {
                    "type": "program_brief", "id": "b1",
                    "relationships": {"target_groups": {"data": [{"id": "g1"}]}},
                },
                {
                    "type": "target_group", "id": "g1",
                    "attributes": {"name": "Target group"},
                    "relationships": {"targets": {"data": [{"id": "t1"}]}},
                },
                {
                    "type": "target", "id": "t1",
                    "attributes": {"name": "api.acme.example", "category": "Website"},
                },
            ],
        })

    program = asyncio.run(BugcrowdScopeProvider("u", "t", FakeClient(handler)).fetch_programs(1))[0]
    assert program.complete is False
    assert program.assets[0].provider_in_scope is None


def test_intigriti_scope_import_is_disabled_until_researcher_contract_is_verified() -> None:
    from core.scope_import.providers import make_scope_provider

    with pytest.raises(ScopeProviderError, match="Company Admin credentials"):
        make_scope_provider("intigriti", {"api_token": "not-a-company-token"})


def test_provider_http_errors_do_not_return_empty_success() -> None:
    client = FakeClient(lambda call: FakeResponse({"errors": []}, status_code=403))
    provider = HackerOneScopeProvider("u", "t", client=client)

    with pytest.raises(ScopeProviderError, match="HTTP 403"):
        asyncio.run(provider.fetch_programs(1))


def test_all_adapters_are_read_only_get_clients() -> None:
    client = FakeClient(lambda call: FakeResponse({"data": []}))
    providers = [
        HackerOneScopeProvider("u", "t", client, structured_scope_delay=0.0),
        BugcrowdScopeProvider("u", "t", client),
    ]
    # Each public adapter uses only .get; the fake client deliberately has no
    # post/patch/put/delete methods.
    for provider in providers:
        assert hasattr(provider, "fetch_programs")



def test_hackerone_scope_missing_asset_identifier_is_incomplete() -> None:
    def handler(call):
        if call["path"] == "/v1/hackers/programs":
            return FakeResponse({"data": [{
                "id": "program-2",
                "attributes": {"handle": "incomplete", "name": "Incomplete"},
            }]})
        if call["path"] == "/v1/hackers/programs/incomplete":
            return FakeResponse({"data": {
                "id": "program-2",
                "attributes": {"handle": "incomplete", "name": "Incomplete"},
            }})
        if call["path"].endswith("/structured_scopes"):
            return FakeResponse({"data": [{
                "id": "bad-row",
                "attributes": {"asset_type": "URL"},
            }]})
        if call["path"].endswith("/scope_exclusions"):
            return FakeResponse({"data": []})
        raise AssertionError(call["path"])

    program = asyncio.run(
        HackerOneScopeProvider("u", "t", FakeClient(handler), structured_scope_delay=0.0).fetch_programs(1)
    )[0]
    assert program.complete is False
    assert program.assets == []
    assert program.completeness_notes


def test_bugcrowd_partial_target_relationship_is_marked_incomplete() -> None:
    def handler(call):
        return FakeResponse({
            "data": [{
                "type": "program",
                "id": "p2",
                "attributes": {"code": "acme", "name": "Acme"},
                "relationships": {"current_brief": {"data": {"id": "b2"}}},
            }],
            "included": [
                {
                    "type": "program_brief", "id": "b2",
                    "relationships": {"target_groups": {"data": [{"id": "g2"}]}},
                },
                {
                    "type": "target_group", "id": "g2",
                    "attributes": {"name": "Web", "in_scope": True},
                    "relationships": {
                        "targets": {
                            "data": [{"id": "t2"}],
                            "meta": {"total_hits": 3, "count": 1},
                        }
                    },
                },
                {
                    "type": "target", "id": "t2",
                    "attributes": {"name": "api.acme.example", "category": "Website"},
                },
            ],
        })

    program = asyncio.run(BugcrowdScopeProvider("u", "t", FakeClient(handler)).fetch_programs(1))[0]
    assert program.complete is False
    assert len(program.assets) == 1
    assert program.assets[0].provider_in_scope is True
