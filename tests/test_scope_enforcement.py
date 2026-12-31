"""Tests for cores/scope_enforcement — capa unificada de cumplimiento de alcance."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from cores.scope_enforcement import (
    AssetType,
    ProgramScopePolicy,
    ScopeDecision,
    ScopeEnforcer,
    ScopeRule,
    ScopeViolationError,
)

WILDCARD_SCOPE = ProgramScopePolicy(
    program_id="h1-1",
    program_name="Test Program",
    platform="hackerone",
    rules=[
        ScopeRule(asset_type=AssetType.WILDCARD, pattern="*.example.com", is_in_scope=True),
        ScopeRule(asset_type=AssetType.DOMAIN, pattern="example.com", is_in_scope=True),
        ScopeRule(asset_type=AssetType.DOMAIN, pattern="sub.example.com", is_in_scope=False),
        ScopeRule(asset_type=AssetType.URL, pattern="https://api.example.com/v1", is_in_scope=True),
        ScopeRule(asset_type=AssetType.URL, pattern="https://app.example.com/internal/admin", is_in_scope=False),
        ScopeRule(asset_type=AssetType.IP, pattern="10.0.0.5", is_in_scope=True),
    ],
)


def make_enforcer(policy: ProgramScopePolicy | None = None) -> ScopeEnforcer:
    enforcer = ScopeEnforcer(event_bus=MagicMock())
    if policy:
        enforcer.register_policy(policy)
    return enforcer


class TestScopeDecision:
    def test_in_scope_wildcard(self) -> None:
        assert WILDCARD_SCOPE.is_endpoint_in_scope("https://app.example.com/x") == ScopeDecision.IN_SCOPE

    def test_in_scope_exact_domain(self) -> None:
        assert WILDCARD_SCOPE.is_endpoint_in_scope("https://example.com") == ScopeDecision.IN_SCOPE

    def test_out_of_scope_excluded_subdomain(self) -> None:
        assert WILDCARD_SCOPE.is_endpoint_in_scope("https://sub.example.com") == ScopeDecision.OUT_OF_SCOPE

    def test_out_of_scope_excluded_path(self) -> None:
        assert WILDCARD_SCOPE.is_endpoint_in_scope("https://app.example.com/internal/admin") == ScopeDecision.OUT_OF_SCOPE

    def test_unknown_domain(self) -> None:
        assert WILDCARD_SCOPE.is_endpoint_in_scope("https://otherdomain.com") == ScopeDecision.UNKNOWN

    def test_api_endpoint_in_scope(self) -> None:
        assert WILDCARD_SCOPE.is_endpoint_in_scope("https://api.example.com/v1/data") == ScopeDecision.IN_SCOPE

    def test_ip_in_scope(self) -> None:
        assert WILDCARD_SCOPE.is_endpoint_in_scope("https://10.0.0.5/") == ScopeDecision.IN_SCOPE


class TestEnforcer:
    def test_unknown_program_returns_unknown(self) -> None:
        enforcer = make_enforcer()
        assert enforcer.check_endpoint("nope", "https://example.com") == ScopeDecision.UNKNOWN

    def test_enforce_in_scope_passes(self) -> None:
        enforcer = make_enforcer(WILDCARD_SCOPE)
        enforcer.enforce_endpoint("h1-1", "https://app.example.com/")  # should not raise

    def test_enforce_out_of_scope_raises(self) -> None:
        enforcer = make_enforcer(WILDCARD_SCOPE)
        with pytest.raises(ScopeViolationError):
            enforcer.enforce_endpoint("h1-1", "https://sub.example.com/")

    def test_enforce_unknown_endpoint_raises(self) -> None:
        enforcer = make_enforcer()
        with pytest.raises(ScopeViolationError):
            enforcer.enforce_endpoint("unknown-program", "https://unknown.example/")

    def test_enforce_unknown_asset_raises(self) -> None:
        enforcer = make_enforcer()
        with pytest.raises(ScopeViolationError):
            enforcer.enforce_asset("unknown-program", AssetType.DOMAIN, "unknown.example")

    def test_url_scope_rule_is_applied_to_endpoint(self) -> None:
        policy = ProgramScopePolicy(
            program_id="url-program",
            program_name="URL scoped",
            platform="hackerone",
            rules=[
                ScopeRule(
                    asset_type=AssetType.URL,
                    pattern="https://api.example.com/health",
                    is_in_scope=True,
                )
            ],
        )
        assert policy.is_endpoint_in_scope("https://api.example.com/health") == ScopeDecision.IN_SCOPE

    def test_enforce_asset_raises(self) -> None:
        enforcer = make_enforcer(WILDCARD_SCOPE)
        with pytest.raises(ScopeViolationError):
            enforcer.enforce_asset("h1-1", AssetType.DOMAIN, "sub.example.com")

    def test_event_emitted_on_check(self) -> None:
        bus = MagicMock()
        policy = WILDCARD_SCOPE
        enforcer = ScopeEnforcer(event_bus=bus)
        enforcer.register_policy(policy)
        enforcer.check_endpoint("h1-1", "https://app.example.com/")
        bus.publish.assert_called_once()
        args = bus.publish.call_args
        assert args[0][0] == "scope.check"

    def test_get_policy(self) -> None:
        enforcer = make_enforcer(WILDCARD_SCOPE)
        assert enforcer.get_policy("h1-1") is WILDCARD_SCOPE
        assert enforcer.get_policy("other") is None

    def test_singleton(self) -> None:
        from cores.scope_enforcement import get_scope_enforcer

        assert get_scope_enforcer() is get_scope_enforcer()


class TestPlatformParsers:
    def test_hackerone_parse(self) -> None:
        data = {
            "id": 10,
            "name": "H1 Program",
            "structured_scope": [
                {"asset_type": "URL", "asset_identifier": "app.example.com", "eligible_for_submission": True},
                {
                    "asset_type": "DOMAIN",
                    "asset_identifier": "forbidden.example.com",
                    "eligible_for_submission": False,
                },
            ],
        }
        policy = ScopeEnforcer.parse_from_platform("hackerone", data)
        assert policy.platform == "hackerone"
        assert len(policy.rules) == 2
        assert policy.rules[0].is_in_scope is True
        # eligible_for_submission is a reward/report property, not asset scope.
        assert policy.rules[1].is_in_scope is True

    def test_bugcrowd_parse(self) -> None:
        data = {
            "id": 20,
            "name": "BC Program",
            "targets": [
                {"category": "website", "uri": "https://example.com", "in_scope": True},
                {"category": "api", "uri": "https://api.example.com/v1", "in_scope": False},
            ],
        }
        policy = ScopeEnforcer.parse_from_platform("bugcrowd", data)
        assert len(policy.rules) == 2
        assert policy.rules[0].is_in_scope is True

    def test_intigriti_parse(self) -> None:
        data = {
            "id": 30,
            "name": "Intigriti Program",
            "scope": [
                {"type": "wildcard", "endpoint": "*.example.com", "in_scope": True},
                {"type": "url", "endpoint": "old.example.com", "in_scope": False},
            ],
        }
        policy = ScopeEnforcer.parse_from_platform("intigriti", data)
        assert len(policy.rules) == 2
        assert policy.rules[0].asset_type == AssetType.WILDCARD

    def test_unknown_platform_raises(self) -> None:
        with pytest.raises(ValueError):
            ScopeEnforcer.parse_from_platform("unknown", {})



class TestStrictScopeMatching:
    def test_domain_matches_host_without_confusing_port(self) -> None:
        assert WILDCARD_SCOPE.is_endpoint_in_scope("https://example.com:8443/") == ScopeDecision.IN_SCOPE
        assert WILDCARD_SCOPE.is_endpoint_in_scope("https://notexample.com/") == ScopeDecision.UNKNOWN

    def test_wildcard_excludes_apex_and_suffix_lookalikes(self) -> None:
        wildcard_only = ProgramScopePolicy(
            program_id="wildcard-only",
            program_name="Wildcard only",
            platform="hackerone",
            rules=[ScopeRule(AssetType.WILDCARD, "*.example.com", True)],
        )
        assert wildcard_only.is_endpoint_in_scope("https://api.example.com/") == ScopeDecision.IN_SCOPE
        assert wildcard_only.is_endpoint_in_scope("https://example.com/") == ScopeDecision.UNKNOWN
        assert wildcard_only.is_endpoint_in_scope("https://example.com.evil/") == ScopeDecision.UNKNOWN

    def test_url_scope_checks_scheme_port_and_path_boundary(self) -> None:
        policy = ProgramScopePolicy(
            program_id="url-boundary",
            program_name="URL boundary",
            platform="hackerone",
            rules=[ScopeRule(AssetType.URL, "https://api.example.com:8443/v1", True)],
        )
        assert policy.is_endpoint_in_scope("https://api.example.com:8443/v1/users") == ScopeDecision.IN_SCOPE
        assert policy.is_endpoint_in_scope("https://api.example.com/v1/users") == ScopeDecision.UNKNOWN
        assert policy.is_endpoint_in_scope("https://api.example.com:8443/v10") == ScopeDecision.UNKNOWN
        assert policy.is_endpoint_in_scope("http://api.example.com:8443/v1/users") == ScopeDecision.UNKNOWN

    def test_url_rule_normalizes_default_port_and_ignores_unscoped_query(self) -> None:
        policy = ProgramScopePolicy(
            program_id="url-default-port",
            program_name="URL default port",
            platform="hackerone",
            rules=[ScopeRule(AssetType.URL, "https://api.example.com:443/v1", True)],
        )
        assert policy.is_endpoint_in_scope("https://api.example.com/v1?x=1") == ScopeDecision.IN_SCOPE

    def test_url_exclusion_wins_over_domain_inclusion(self) -> None:
        policy = ProgramScopePolicy(
            program_id="exclude-url",
            program_name="Exclusion wins",
            platform="hackerone",
            rules=[
                ScopeRule(AssetType.DOMAIN, "api.example.com", True),
                ScopeRule(AssetType.URL, "https://api.example.com/admin", False),
            ],
        )
        assert policy.is_endpoint_in_scope("https://api.example.com/users") == ScopeDecision.IN_SCOPE
        assert policy.is_endpoint_in_scope("https://api.example.com/admin/config") == ScopeDecision.OUT_OF_SCOPE

    def test_invalid_or_non_http_endpoint_is_unknown(self) -> None:
        policy = ProgramScopePolicy(
            program_id="invalid-url",
            program_name="Invalid URL",
            platform="hackerone",
            rules=[ScopeRule(AssetType.WILDCARD, "*.example.com", True)],
        )
        assert policy.is_endpoint_in_scope("ftp://api.example.com/") == ScopeDecision.UNKNOWN
        assert policy.is_endpoint_in_scope("https://user:pass@api.example.com/") == ScopeDecision.UNKNOWN
        assert policy.is_endpoint_in_scope("api.example.com") == ScopeDecision.UNKNOWN

    def test_cidr_ipv4_and_ipv6_exact_ip(self) -> None:
        policy = ProgramScopePolicy(
            program_id="ip-scope",
            program_name="IP scope",
            platform="hackerone",
            rules=[
                ScopeRule(AssetType.CIDR, "10.10.0.0/16", True),
                ScopeRule(AssetType.IP, "2001:db8::1", True),
            ],
        )
        assert policy.is_endpoint_in_scope("https://10.10.2.4/") == ScopeDecision.IN_SCOPE
        assert policy.is_endpoint_in_scope("https://10.11.2.4/") == ScopeDecision.UNKNOWN
        assert policy.is_endpoint_in_scope("https://[2001:db8::1]:8443/") == ScopeDecision.IN_SCOPE

    def test_unicode_domain_is_normalized_to_idna(self) -> None:
        policy = ProgramScopePolicy(
            program_id="idna",
            program_name="IDNA",
            platform="hackerone",
            rules=[ScopeRule(AssetType.DOMAIN, "xn--bcher-kva.example", True)],
        )
        assert policy.is_endpoint_in_scope("https://bücher.example/") == ScopeDecision.IN_SCOPE

    def test_cidr_asset_check_is_exactly_network_contained(self) -> None:
        policy = ProgramScopePolicy(
            program_id="cidr-asset",
            program_name="CIDR asset",
            platform="hackerone",
            rules=[ScopeRule(AssetType.CIDR, "192.0.2.0/24", True)],
        )
        assert policy.is_asset_in_scope(AssetType.CIDR, "192.0.2.0/24") == ScopeDecision.IN_SCOPE
        assert policy.is_asset_in_scope(AssetType.CIDR, "192.0.3.0/24") == ScopeDecision.UNKNOWN



def test_wildcard_asset_rule_matches_a_literal_wildcard_and_subdomain() -> None:
    policy = ProgramScopePolicy(
        program_id="wildcard-assets",
        program_name="Wildcard assets",
        platform="hackerone",
        rules=[ScopeRule(AssetType.WILDCARD, "*.example.com", True)],
    )
    assert policy.is_asset_in_scope(AssetType.WILDCARD, "*.example.com") == ScopeDecision.IN_SCOPE
    assert policy.is_asset_in_scope(AssetType.WILDCARD, "api.example.com") == ScopeDecision.IN_SCOPE
    assert policy.is_asset_in_scope(AssetType.WILDCARD, "example.com") == ScopeDecision.UNKNOWN


def test_cidr_asset_rule_accepts_only_networks_contained_by_the_scope() -> None:
    policy = ProgramScopePolicy(
        program_id="cidr-subnets",
        program_name="CIDR subnets",
        platform="hackerone",
        rules=[ScopeRule(AssetType.CIDR, "10.0.0.0/8", True)],
    )
    assert policy.is_asset_in_scope(AssetType.CIDR, "10.10.0.0/16") == ScopeDecision.IN_SCOPE
    assert policy.is_asset_in_scope(AssetType.CIDR, "10.0.0.1") == ScopeDecision.IN_SCOPE
    assert policy.is_asset_in_scope(AssetType.CIDR, "10.0.0.0/7") == ScopeDecision.UNKNOWN


def test_asset_type_is_not_ignored_when_checking_scope() -> None:
    policy = ProgramScopePolicy(
        program_id="typed-asset",
        program_name="Typed asset",
        platform="hackerone",
        rules=[ScopeRule(AssetType.DOMAIN, "example.com", True)],
    )
    assert policy.is_asset_in_scope(AssetType.DOMAIN, "example.com") == ScopeDecision.IN_SCOPE
    assert policy.is_asset_in_scope(AssetType.SUBDOMAIN, "example.com") == ScopeDecision.UNKNOWN



def test_noncanonical_url_paths_fail_closed() -> None:
    policy = ProgramScopePolicy(
        program_id="canonical-url",
        program_name="Canonical URL",
        platform="hackerone",
        rules=[ScopeRule(AssetType.URL, "https://api.example.com/v1", True)],
    )
    assert policy.is_endpoint_in_scope("https://api.example.com/v1/users") == ScopeDecision.IN_SCOPE
    assert policy.is_endpoint_in_scope("https://api.example.com/v1/../admin") == ScopeDecision.UNKNOWN
    assert policy.is_endpoint_in_scope("https://api.example.com/v1/%2e%2e/admin") == ScopeDecision.UNKNOWN
    assert policy.is_endpoint_in_scope("https://api.example.com/v1%2f..%2fadmin") == ScopeDecision.UNKNOWN
    assert policy.is_endpoint_in_scope("https://api.example.com/v1\\admin") == ScopeDecision.UNKNOWN



class TestPersistedProviderSnapshotParsers:
    def test_hackerone_snapshot_wrapper_uses_structured_scope_not_reward_eligibility(self) -> None:
        snapshot = {
            "provider": "hackerone",
            "program": {
                "id": "program-record",
                "attributes": {"handle": "acme", "name": "Acme"},
            },
            "scope": {
                "program_detail": {
                    "data": {
                        "id": "program-record",
                        "attributes": {"handle": "acme", "name": "Acme", "policy": "Rules"},
                    }
                },
                "structured_scopes": [{
                    "id": "scope-1",
                    "attributes": {
                        "asset_type": "DOMAIN",
                        "asset_identifier": "api.acme.example",
                        "eligible_for_submission": False,
                    },
                }],
                "scope_exclusions": [],
            },
        }
        policy = ScopeEnforcer.parse_from_platform("hackerone", snapshot)
        assert policy.program_id == "acme"
        assert len(policy.rules) == 1
        assert policy.rules[0].asset_type == AssetType.DOMAIN
        assert policy.rules[0].is_in_scope is True
        assert policy.raw_policy_text == "Rules"

    def test_bugcrowd_published_brief_snapshot_uses_group_flags(self) -> None:
        snapshot = {
            "provider": "bugcrowd",
            "program": {
                "id": "program-uuid",
                "attributes": {"code": "acme", "name": "Acme"},
            },
            "scope": {
                "engagements": [{"id": "engagement-1"}],
                "published_briefs": [{
                    "id": "brief-1",
                    "attributes": {
                        "redacted": False,
                        "description": "Use designated test accounts.",
                        "scope": {
                            "target_groups": [{
                                "id": "group-1",
                                "name": "Web",
                                "in_scope": True,
                                "targets": [{
                                    "id": "target-1",
                                    "category": "website",
                                    "url_location": "https://api.acme.example",
                                }],
                            }]
                        },
                    },
                }],
            },
        }
        policy = ScopeEnforcer.parse_from_platform("bugcrowd", snapshot)
        assert policy.program_id == "program-uuid"
        assert len(policy.rules) == 1
        assert policy.rules[0].asset_type == AssetType.URL
        assert policy.rules[0].pattern == "https://api.acme.example"
        assert policy.rules[0].is_in_scope is True
        assert "designated test accounts" in policy.raw_policy_text

    def test_bugcrowd_snapshot_missing_both_scope_flags_creates_no_allow_rule(self) -> None:
        snapshot = {
            "program": {"id": "p", "attributes": {"name": "Acme"}},
            "scope": {
                "published_briefs": [{
                    "attributes": {
                        "redacted": False,
                        "scope": {"target_groups": [{
                            "targets": [{
                                "id": "t",
                                "category": "website",
                                "url_location": "https://api.acme.example",
                            }]
                        }]},
                    }
                }]
            },
        }
        policy = ScopeEnforcer.parse_from_platform("bugcrowd", snapshot)
        assert policy.rules == []

    def test_intigriti_snapshot_wrapper_uses_versioned_domains(self) -> None:
        snapshot = {
            "provider": "intigriti",
            "program": {"id": "program-uuid", "name": "Acme"},
            "scope": {
                "program_detail": {"id": "program-uuid", "name": "Acme"},
                "domains_version": {
                    "id": "domains-v2",
                    "content": [{
                        "id": "domain-1",
                        "type": {"value": "Domain"},
                        "endpoint": "api.acme.example",
                    }],
                },
                "rules_of_engagement_version": {
                    "id": "roe-v2",
                    "content": {"description": "Use researcher accounts only."},
                },
            },
        }
        policy = ScopeEnforcer.parse_from_platform("intigriti", snapshot)
        assert policy.program_id == "program-uuid"
        assert len(policy.rules) == 1
        assert policy.rules[0].asset_type == AssetType.DOMAIN
        assert policy.rules[0].is_in_scope is True
        assert policy.raw_policy_text == "Use researcher accounts only."



def test_invalid_domain_values_never_match_each_other_as_none() -> None:
    policy = ProgramScopePolicy(
        program_id="invalid-domain",
        program_name="Invalid domain",
        platform="hackerone",
        rules=[ScopeRule(AssetType.DOMAIN, "https://bad host", True)],
    )
    assert policy.is_asset_in_scope(AssetType.DOMAIN, "https://also bad") == ScopeDecision.UNKNOWN
    assert policy.is_asset_in_scope(AssetType.DOMAIN, "example.com") == ScopeDecision.UNKNOWN



def test_bugcrowd_parser_conflicting_target_and_group_flags_creates_no_rule() -> None:
    snapshot = {
        "provider": "bugcrowd",
        "program": {
            "id": "program-uuid",
            "attributes": {"code": "acme", "name": "Acme"},
        },
        "scope": {
            "published_briefs": [{
                "id": "brief-1",
                "attributes": {
                    "redacted": False,
                    "scope": {
                        "target_groups": [{
                            "id": "group-1",
                            "in_scope": True,
                            "targets": [{
                                "id": "target-1",
                                "category": "website",
                                "url_location": "https://api.acme.example",
                                "in_scope": False,
                            }],
                        }]
                    },
                },
            }]
        },
    }
    policy = ScopeEnforcer.parse_from_platform("bugcrowd", snapshot)
    assert policy.rules == []
    assert policy.is_endpoint_in_scope("https://api.acme.example/") == ScopeDecision.UNKNOWN



def test_encoded_path_separators_and_dots_are_unknown() -> None:
    policy = ProgramScopePolicy(
        program_id="encoded-path",
        program_name="Encoded path",
        platform="hackerone",
        rules=[ScopeRule(AssetType.URL, "https://api.example.com/v1", True)],
    )
    assert policy.is_endpoint_in_scope("https://api.example.com/v1/%2fadmin") == ScopeDecision.UNKNOWN
    assert policy.is_endpoint_in_scope("https://api.example.com/v1/%5cadmin") == ScopeDecision.UNKNOWN
    assert policy.is_endpoint_in_scope("https://api.example.com/v1/%2econfig") == ScopeDecision.UNKNOWN
