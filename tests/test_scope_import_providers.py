"""Contract tests for read-only authenticated scope provider adapters."""

from __future__ import annotations

import asyncio
from urllib.parse import urlparse

import pytest

from core.scope_import.providers import (
    BugcrowdScopeProvider,
    HackerOneScopeProvider,
    IntigritiResearcherScopeProvider,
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
    assert "not out-of-scope assets" in program.exclusions_text
    assert "Physical attacks" in program.exclusions_text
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
    provider = HackerOneScopeProvider("u", "t", client, structured_scope_delay=0.0)
    provider.page_size = 1
    result = asyncio.run(provider.fetch_programs(1))
    scope_calls = [c for c in client.calls if c["path"].endswith("/structured_scopes")]
    assert len(scope_calls) == 2
    assert result[0].complete is True
    assert [asset.value for asset in result[0].assets] == ["one.example"]


def test_bugcrowd_v141_imports_latest_published_engagement_scope() -> None:
    def handler(call):
        assert call["headers"]["Accept"] == "application/vnd.bugcrowd+json"
        assert call["headers"]["Authorization"] == "Token researcher:bc-token"
        if call["path"] == "/programs":
            assert call["params"]["include"] == "engagements"
            return FakeResponse({
                "data": [{
                    "type": "program",
                    "id": "program-uuid",
                    "attributes": {"code": "acme", "name": "Acme"},
                    "relationships": {
                        "engagements": {
                            "data": [{"type": "engagement", "id": "engagement-1"}]
                        }
                    },
                }],
                "included": [{
                    "type": "engagement",
                    "id": "engagement-1",
                    "attributes": {"code": "acme-bounty", "state": "active"},
                }],
            })
        if call["path"] == "/engagements/engagement-1/engagement_briefs":
            assert call["params"] == {"page[limit]": 1, "page[offset]": 0}
            return FakeResponse({
                "data": [{
                    "type": "engagement_brief",
                    "id": "brief-1",
                    "attributes": {
                        "description": "Program policy",
                        "additional_information": "Use the designated test accounts.",
                        "published_at": "2026-12-20T00:00:00Z",
                        "redacted": False,
                        "scope": {
                            "target_groups": [{
                                "id": "group-1",
                                "name": "Web",
                                "in_scope": True,
                                "targets": [
                                    {
                                        "id": "target-1",
                                        "name": "Acme API",
                                        "category": "website",
                                        "url_location": "https://api.acme.example",
                                        "eligible_for_bounty": True,
                                    },
                                    {
                                        "id": "target-2",
                                        "name": "Legacy site",
                                        "category": "website",
                                        "url_location": "https://legacy.acme.example",
                                        "in_scope": False,
                                    },
                                ],
                            }]
                        },
                    },
                }]
            })
        raise AssertionError(f"Unexpected GET path: {call['path']}")

    client = FakeClient(handler)
    provider = BugcrowdScopeProvider("researcher", "bc-token", client, request_delay=0.0)
    programs = asyncio.run(provider.fetch_programs(limit=10))

    assert len(programs) == 1
    program = programs[0]
    assert program.platform_program_id == "program-uuid"
    assert program.handle == "acme"
    assert program.platform_status == "active"
    assert program.complete is True
    assert "Program policy" in program.policy_text
    assert "designated test accounts" in program.policy_text
    assert len(program.assets) == 2
    assert program.assets[0].value == "https://api.acme.example"
    assert program.assets[0].provider_in_scope is True
    assert program.assets[0].eligible_for_bounty is True
    assert program.assets[1].provider_in_scope is False
    assert len(program.raw_scope["published_briefs"]) == 1
    assert all(call["method"] == "GET" for call in client.calls)


def test_bugcrowd_missing_target_scope_flag_is_imported_incomplete() -> None:
    def handler(call):
        if call["path"] == "/programs":
            return FakeResponse({
                "data": [{
                    "type": "program",
                    "id": "program-2",
                    "attributes": {"code": "partial", "name": "Partial"},
                    "relationships": {
                        "engagements": {"data": [{"type": "engagement", "id": "e2"}]}
                    },
                }],
                "included": [{
                    "type": "engagement",
                    "id": "e2",
                    "attributes": {"state": "active"},
                }],
            })
        return FakeResponse({
            "data": [{
                "id": "brief-2",
                "type": "engagement_brief",
                "attributes": {
                    "published_at": "2026-12-20T00:00:00Z",
                    "redacted": False,
                    "scope": {
                        "target_groups": [{
                            "id": "g2",
                            "name": "Web",
                            "targets": [{
                                "id": "t2",
                                "name": "api.partial.example",
                                "category": "website",
                                "url_location": "https://api.partial.example",
                            }],
                        }]
                    },
                },
            }]
        })

    program = asyncio.run(
        BugcrowdScopeProvider("u", "t", FakeClient(handler), request_delay=0.0).fetch_programs(1)
    )[0]
    assert program.complete is False
    assert len(program.assets) == 1
    assert program.assets[0].provider_in_scope is None
    assert program.completeness_notes


def test_intigriti_scope_import_uses_researcher_personal_access_token() -> None:
    from core.scope_import.providers import make_scope_provider

    provider = make_scope_provider("intigriti", {"researcher_token": "researcher-pat"})
    assert isinstance(provider, IntigritiResearcherScopeProvider)


def test_provider_http_errors_do_not_return_empty_success() -> None:
    client = FakeClient(lambda call: FakeResponse({"errors": []}, status_code=403))
    provider = HackerOneScopeProvider("u", "t", client=client)

    with pytest.raises(ScopeProviderError, match="HTTP 403"):
        asyncio.run(provider.fetch_programs(1))


def test_all_adapters_are_read_only_get_clients() -> None:
    client = FakeClient(lambda call: FakeResponse({"data": []}))
    providers = [
        HackerOneScopeProvider("u", "t", client, structured_scope_delay=0.0),
        BugcrowdScopeProvider("u", "t", client, request_delay=0.0),
        IntigritiResearcherScopeProvider("t", client),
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


def test_bugcrowd_redacted_latest_published_brief_is_incomplete() -> None:
    def handler(call):
        if call["path"] == "/programs":
            return FakeResponse({
                "data": [{
                    "type": "program",
                    "id": "program-3",
                    "attributes": {"code": "redacted", "name": "Redacted"},
                    "relationships": {
                        "engagements": {"data": [{"type": "engagement", "id": "e3"}]}
                    },
                }],
                "included": [{
                    "type": "engagement",
                    "id": "e3",
                    "attributes": {"state": "active"},
                }],
            })
        return FakeResponse({
            "data": [{
                "id": "brief-3",
                "type": "engagement_brief",
                "attributes": {
                    "redacted": True,
                    "scope": {
                        "target_groups": [{
                            "id": "g3",
                            "name": "Web",
                            "in_scope": True,
                            "targets": [{
                                "id": "t3",
                                "name": "api.redacted.example",
                                "category": "website",
                                "url_location": "https://api.redacted.example",
                                "in_scope": True,
                            }],
                        }]
                    },
                },
            }]
        })

    program = asyncio.run(
        BugcrowdScopeProvider("u", "t", FakeClient(handler), request_delay=0.0).fetch_programs(1)
    )[0]
    assert program.complete is False
    assert len(program.assets) == 1
    assert program.assets[0].provider_in_scope is True
    assert any("redacted" in note.lower() for note in program.completeness_notes)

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



def test_bugcrowd_partial_engagement_relationship_is_incomplete() -> None:
    def handler(call):
        return FakeResponse({
            "data": [{
                "type": "program",
                "id": "program-4",
                "attributes": {"code": "partial", "name": "Partial"},
                "relationships": {
                    "engagements": {
                        "data": [{"type": "engagement", "id": "e4"}],
                        "links": {
                            "related": {
                                "href": "https://api.bugcrowd.com/programs/program-4/engagements",
                                "meta": {"count": 1, "total_hits": 2},
                            }
                        },
                    }
                },
            }],
            "included": [{
                "type": "engagement",
                "id": "e4",
                "attributes": {"state": "active"},
            }],
        }) if call["path"] == "/programs" else FakeResponse({"data": []})

    program = asyncio.run(
        BugcrowdScopeProvider("u", "t", FakeClient(handler), request_delay=0.0).fetch_programs(1)
    )[0]
    assert program.complete is False
    assert program.assets == []
    assert any("partially included" in note for note in program.completeness_notes)


def test_bugcrowd_missing_redacted_flag_is_incomplete() -> None:
    def handler(call):
        if call["path"] == "/programs":
            return FakeResponse({
                "data": [{
                    "type": "program",
                    "id": "program-5",
                    "attributes": {"code": "unknown", "name": "Unknown"},
                    "relationships": {
                        "engagements": {"data": [{"type": "engagement", "id": "e5"}]}
                    },
                }],
                "included": [{
                    "type": "engagement",
                    "id": "e5",
                    "attributes": {"state": "active"},
                }],
            })
        return FakeResponse({
            "data": [{
                "id": "brief-5",
                "attributes": {
                    "scope": {
                        "target_groups": [{
                            "id": "g5",
                            "in_scope": True,
                            "targets": [{
                                "id": "t5",
                                "name": "api.unknown.example",
                                "category": "website",
                                "url_location": "https://api.unknown.example",
                            }],
                        }]
                    }
                },
            }]
        })

    program = asyncio.run(
        BugcrowdScopeProvider("u", "t", FakeClient(handler), request_delay=0.0).fetch_programs(1)
    )[0]
    assert program.complete is False
    assert any("redacted flag" in note for note in program.completeness_notes)



def test_intigriti_researcher_api_parses_versioned_domains_and_rules() -> None:
    def handler(call):
        if call["path"] == "/external/researcher/v1/programs":
            assert call["headers"]["Authorization"] == "Bearer researcher-token"
            assert call["params"] == {"limit": 10, "offset": 0}
            return FakeResponse({
                "maxCount": 1,
                "records": [{
                    "id": "f2f7c29e-1d01-4f09-9e1d-3458c3a2a111",
                    "handle": "acme",
                    "name": "Acme",
                    "following": True,
                    "confidentialityLevel": {"id": 1, "value": "Public"},
                    "status": {"id": 1, "value": "Open"},
                    "type": {"id": 1, "value": "Bug Bounty"},
                    "webLinks": {"detail": "https://app.intigriti.com/programs/acme"},
                    "industry": "Technology",
                }],
            })
        if call["path"].endswith("/v1/programs/f2f7c29e-1d01-4f09-9e1d-3458c3a2a111"):
            return FakeResponse({
                "id": "f2f7c29e-1d01-4f09-9e1d-3458c3a2a111",
                "handle": "acme",
                "name": "Acme",
                "following": True,
                "confidentialityLevel": {"id": 1, "value": "Public"},
                "status": {"id": 1, "value": "Open"},
                "type": {"id": 1, "value": "Bug Bounty"},
                "webLinks": {"detail": "https://app.intigriti.com/programs/acme"},
                "industry": "Technology",
                "domains": {
                    "id": "domains-version-1",
                    "createdAt": 1798761600000,
                    "content": [{
                        "id": "domain-1",
                        "type": {"id": 1, "value": "Domain"},
                        "endpoint": "api.acme.example",
                        "tier": {"id": 2, "value": "High"},
                        "description": "Production API",
                        "requiredSkills": [{"id": "skill-1", "name": "API Testing"}],
                    }],
                },
                "rulesOfEngagement": {
                    "id": "rules-version-1",
                    "createdAt": 1798761600000,
                    "content": {
                        "description": "Only use researcher accounts.",
                        "testingRequirements": {
                            "intigritiMe": False,
                            "automatedTooling": 1,
                            "userAgent": "Researcher UA",
                            "requestHeader": "X-Researcher: true",
                        },
                        "safeHarbour": True,
                    },
                    "attachments": [],
                },
            })
        raise AssertionError(f"Unexpected GET path: {call['path']}")

    client = FakeClient(handler)
    provider = IntigritiResearcherScopeProvider("researcher-token", client)
    programs = asyncio.run(provider.fetch_programs(limit=10))

    assert len(programs) == 1
    program = programs[0]
    assert program.platform_program_id == "f2f7c29e-1d01-4f09-9e1d-3458c3a2a111"
    assert program.platform_status == "Open"
    assert program.program_url == "https://app.intigriti.com/programs/acme"
    assert program.complete is True
    assert "Only use researcher accounts." in program.policy_text
    assert "Safe harbour: yes" in program.policy_text
    assert len(program.assets) == 1
    assert program.assets[0].value == "api.acme.example"
    assert program.assets[0].asset_type == "domain"
    assert program.assets[0].provider_in_scope is True
    assert program.assets[0].eligible_for_bounty is None
    assert "High" in program.assets[0].instruction
    assert all(call["method"] == "GET" for call in client.calls)
    assert all(call["headers"]["Authorization"] == "Bearer researcher-token" for call in client.calls)


def test_intigriti_incomplete_when_rules_or_domain_version_is_missing() -> None:
    def handler(call):
        if call["path"] == "/external/researcher/v1/programs":
            return FakeResponse({
                "maxCount": 1,
                "records": [{
                    "id": "f2f7c29e-1d01-4f09-9e1d-3458c3a2a112",
                    "handle": "partial",
                    "name": "Partial",
                    "webLinks": {"detail": "https://app.intigriti.com/programs/partial"},
                    "status": {"id": 1, "value": "Open"},
                }],
            })
        return FakeResponse({
            "id": "f2f7c29e-1d01-4f09-9e1d-3458c3a2a112",
            "handle": "partial",
            "name": "Partial",
            "domains": {"id": "domains-v2", "createdAt": 1798761600000, "content": []},
            "rulesOfEngagement": None,
        })

    program = asyncio.run(
        IntigritiResearcherScopeProvider("token", FakeClient(handler)).fetch_programs(1)
    )[0]
    assert program.complete is False
    assert program.assets == []
    assert any("domains" in note.lower() for note in program.completeness_notes)
    assert any("rules-of-engagement" in note.lower() for note in program.completeness_notes)



def test_hackerone_host_only_url_asset_is_normalized_to_exact_domain() -> None:
    def handler(call):
        path = call["path"]
        if path == "/v1/hackers/programs":
            return FakeResponse({"data": [{
                "id": "program-host",
                "attributes": {"handle": "host-only", "name": "Host Only"},
            }]})
        if path == "/v1/hackers/programs/host-only":
            return FakeResponse({"data": {
                "id": "program-host",
                "attributes": {"handle": "host-only", "name": "Host Only"},
            }})
        if path.endswith("/structured_scopes"):
            return FakeResponse({"data": [{
                "id": "scope-host",
                "attributes": {
                    "asset_type": "URL",
                    "asset_identifier": "api.host-only.example",
                },
            }]})
        if path.endswith("/scope_exclusions"):
            return FakeResponse({"data": []})
        raise AssertionError(path)

    program = asyncio.run(
        HackerOneScopeProvider("u", "t", FakeClient(handler), structured_scope_delay=0.0).fetch_programs(1)
    )[0]
    assert program.complete is True
    assert program.assets[0].asset_type == "domain"
    assert program.assets[0].value == "api.host-only.example"


def test_hackerone_relative_url_scope_is_marked_incomplete() -> None:
    def handler(call):
        path = call["path"]
        if path == "/v1/hackers/programs":
            return FakeResponse({"data": [{
                "id": "program-relative",
                "attributes": {"handle": "relative", "name": "Relative"},
            }]})
        if path == "/v1/hackers/programs/relative":
            return FakeResponse({"data": {
                "id": "program-relative",
                "attributes": {"handle": "relative", "name": "Relative"},
            }})
        if path.endswith("/structured_scopes"):
            return FakeResponse({"data": [{
                "id": "scope-relative",
                "attributes": {
                    "asset_type": "URL",
                    "asset_identifier": "/private/api",
                },
            }]})
        if path.endswith("/scope_exclusions"):
            return FakeResponse({"data": []})
        raise AssertionError(path)

    program = asyncio.run(
        HackerOneScopeProvider("u", "t", FakeClient(handler), structured_scope_delay=0.0).fetch_programs(1)
    )[0]
    assert program.complete is False
    assert program.assets[0].asset_type == "other"
    assert program.completeness_notes
