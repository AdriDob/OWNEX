"""Scope Enforcement — capa unificada de cumplimiento de alcance por programa.

Esta capa centraliza toda la lógica de verificación de alcance (scope) que hoy
está dispersa en planners, validators, notificaciones y LLM scanners.

Responsabilidades:
1. Parsear scope policy de un programa (assets in-scope / out-of-scope, rules)
2. Verificar si un target/endpoint/asset está en alcance
3. Bloquear operaciones fuera de alcance antes de ejecutar
4. Emitir eventos para que otras capas reaccionen

No reemplaza validaciones existentes; es la fuente de verdad única de scope.
"""

from __future__ import annotations

import ipaddress
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from urllib.parse import unquote, urlsplit

from cores.events.event_bus import EventBus, get_event_bus

LOG = logging.getLogger("ownex.scope_enforcement")


class ScopeDecision(StrEnum):
    """Resultado de verificación de alcance."""

    IN_SCOPE = "in_scope"
    OUT_OF_SCOPE = "out_of_scope"
    UNKNOWN = "unknown"  # programa sin policy configurada


class AssetType(StrEnum):
    """Tipos de asset que pueden estar en scope."""

    DOMAIN = "domain"
    SUBDOMAIN = "subdomain"
    URL = "url"
    IP = "ip"
    CIDR = "cidr"
    WILDCARD = "wildcard"
    MOBILE_APP = "mobile_app"
    API_ENDPOINT = "api_endpoint"
    MOBILE_APP_ID = "mobile_app_id"


@dataclass(frozen=True, slots=True)
class ScopeRule:
    """Una regla de alcance individual (in-scope o out-of-scope)."""

    asset_type: AssetType
    pattern: str  # canonical exact value; URL rules use origin + path-prefix semantics
    is_in_scope: bool  # True = in-scope, False = out-of-scope
    description: str = ""
    severity: str = "medium"  # critical/high/medium/low/info


@dataclass(frozen=True, slots=True)
class ProgramScopePolicy:
    """Policy completa de alcance de un programa."""

    program_id: str
    program_name: str
    platform: str  # hackerone, bugcrowd, intigriti, etc.
    rules: list[ScopeRule] = field(default_factory=list)
    raw_policy_text: str = ""
    last_updated: datetime = field(default_factory=lambda: datetime.now(UTC))
    version: int = 1

    def is_asset_in_scope(self, asset_type: AssetType, value: str) -> ScopeDecision:
        """Resolve an asset using exact host/IP/CIDR semantics; exclusions win."""
        for rule in self.rules:
            if rule.asset_type == asset_type and not rule.is_in_scope and self._matches(rule, value):
                return ScopeDecision.OUT_OF_SCOPE
        for rule in self.rules:
            if rule.asset_type == asset_type and rule.is_in_scope and self._matches(rule, value):
                return ScopeDecision.IN_SCOPE
        return ScopeDecision.UNKNOWN

    def is_endpoint_in_scope(self, url: str) -> ScopeDecision:
        """Match an HTTP(S) endpoint by host, effective port and path boundaries."""
        parsed = _parse_http_url(url)
        if parsed is None:
            return ScopeDecision.UNKNOWN
        _scheme, host, _port, _path, _query = parsed

        # Exclusions always win, regardless of the order in the policy.
        for rule in self.rules:
            if not rule.is_in_scope and self._matches_endpoint_rule(rule, url, host):
                return ScopeDecision.OUT_OF_SCOPE
        for rule in self.rules:
            if rule.is_in_scope and self._matches_endpoint_rule(rule, url, host):
                return ScopeDecision.IN_SCOPE
        return ScopeDecision.UNKNOWN

    @staticmethod
    def _matches(rule: ScopeRule, value: str) -> bool:
        candidate = value.strip()
        if not candidate:
            return False

        if rule.asset_type in (AssetType.DOMAIN, AssetType.SUBDOMAIN):
            return _normalise_host(rule.pattern) == _normalise_host(candidate)
        if rule.asset_type == AssetType.WILDCARD:
            return _wildcard_matches(rule.pattern, candidate)
        if rule.asset_type == AssetType.IP:
            try:
                return ipaddress.ip_address(rule.pattern.strip()) == ipaddress.ip_address(candidate)
            except ValueError:
                return False
        if rule.asset_type == AssetType.CIDR:
            try:
                scope_network = ipaddress.ip_network(rule.pattern.strip(), strict=False)
                candidate_network = ipaddress.ip_network(candidate, strict=False)
                return candidate_network.subnet_of(scope_network)
            except ValueError:
                return False
        if rule.asset_type in (AssetType.URL, AssetType.API_ENDPOINT):
            return _url_rule_matches(rule.pattern, candidate)
        return rule.pattern.strip().casefold() == candidate.casefold()

    @staticmethod
    def _matches_endpoint_rule(rule: ScopeRule, url: str, host: str) -> bool:
        if rule.asset_type in (AssetType.DOMAIN, AssetType.SUBDOMAIN):
            return _normalise_host(rule.pattern) == host
        if rule.asset_type == AssetType.WILDCARD:
            return _wildcard_matches(rule.pattern, host)
        if rule.asset_type == AssetType.IP:
            try:
                return ipaddress.ip_address(rule.pattern.strip()) == ipaddress.ip_address(host)
            except ValueError:
                return False
        if rule.asset_type == AssetType.CIDR:
            try:
                return ipaddress.ip_address(host) in ipaddress.ip_network(rule.pattern.strip(), strict=False)
            except ValueError:
                return False
        if rule.asset_type in (AssetType.URL, AssetType.API_ENDPOINT):
            return _url_rule_matches(rule.pattern, url)
        return False


def _normalise_host(value: str | None) -> str | None:
    """Return a canonical IDNA hostname or compressed IP address."""
    if not isinstance(value, str):
        return None
    host = value.strip().rstrip(".").lower()
    if not host or any(ch.isspace() for ch in host):
        return None
    if host.startswith("[") and host.endswith("]"):
        host = host[1:-1]
    try:
        return ipaddress.ip_address(host).compressed.lower()
    except ValueError:
        try:
            ascii_host = host.encode("idna").decode("ascii").lower()
        except UnicodeError:
            return None
        if not ascii_host or len(ascii_host) > 253:
            return None
        labels = ascii_host.split(".")
        if any(not label or len(label) > 63 for label in labels):
            return None
        if any(label.startswith("-") or label.endswith("-") for label in labels):
            return None
        if any(not all(ch.isalnum() or ch == "-" for ch in label) for ch in labels):
            return None
        return ascii_host


def _parse_http_url(value: str) -> tuple[str, str, int, str, str] | None:
    if (
        not isinstance(value, str)
        or not value
        or value != value.strip()
        or "\\" in value
        or any(ord(character) < 32 for character in value)
    ):
        return None
    try:
        parsed = urlsplit(value)
        scheme = parsed.scheme.lower()
        if scheme not in {"http", "https"} or not parsed.netloc or parsed.username or parsed.password:
            return None
        raw_hostname = parsed.hostname or ""
        if "%" in raw_hostname:
            return None
        host = _normalise_host(raw_hostname)
        if host is None:
            return None
        explicit_port = parsed.port
        port = explicit_port if explicit_port is not None else (443 if scheme == "https" else 80)
        if not 1 <= port <= 65535:
            return None
        raw_path = parsed.path or "/"
        if not raw_path.startswith("/"):
            return None
        path = unquote(raw_path, errors="strict")
        if "\\" in path or "//" in path:
            return None
        if any(segment in {".", ".."} for segment in path.split("/")):
            return None
        return scheme, host, port, path, parsed.query
    except (ValueError, UnicodeError):
        return None


def _wildcard_matches(pattern: str, value: str) -> bool:
    """A *.example.com rule matches subdomains, never the apex or evil suffixes."""
    if not isinstance(pattern, str) or not pattern.startswith("*."):
        return False
    suffix = _normalise_host(pattern[2:])
    if suffix is None:
        return False
    if value.startswith("*."):
        return _normalise_host(value[2:]) == suffix
    host = _normalise_host(value)
    return bool(host and host != suffix and host.endswith("." + suffix))


def _url_rule_matches(pattern: str, candidate_url: str) -> bool:
    """Match a URL rule by exact scheme/host/port and segment-safe path prefix."""
    scope_parts = _parse_http_url(pattern)
    candidate_parts = _parse_http_url(candidate_url)
    if scope_parts is None or candidate_parts is None:
        return False
    scope_scheme, scope_host, scope_port, scope_path, scope_query = scope_parts
    candidate_scheme, candidate_host, candidate_port, candidate_path, candidate_query = candidate_parts
    if (scope_scheme, scope_host, scope_port) != (candidate_scheme, candidate_host, candidate_port):
        return False

    base_path = scope_path.rstrip("/") or "/"
    if base_path != "/" and candidate_path != base_path and not candidate_path.startswith(base_path + "/"):
        return False
    if scope_query and scope_query != candidate_query:
        return False
    return True


class ScopeEnforcer:
    """Motor central de cumplimiento de alcance.

    Unifica checks que hoy están en planners, validators, notificaciones y LLM scanners.
    """

    def __init__(self, event_bus: EventBus | None = None):
        self._policies: dict[str, ProgramScopePolicy] = {}
        self._event_bus = event_bus or get_event_bus()

    def register_policy(self, policy: ProgramScopePolicy) -> None:
        """Registra/actualiza la policy de un programa."""
        self._policies[policy.program_id] = policy
        LOG.info("Scope policy registered: %s (%s)", policy.program_name, policy.platform)

    def get_policy(self, program_id: str) -> ProgramScopePolicy | None:
        return self._policies.get(program_id)

    def check_endpoint(self, program_id: str, url: str) -> ScopeDecision:
        """Verifica si un endpoint está en alcance para un programa."""
        policy = self._policies.get(program_id)
        if not policy:
            return ScopeDecision.UNKNOWN
        decision = policy.is_endpoint_in_scope(url)
        self._emit_event(program_id, url, decision, "endpoint")
        return decision

    def check_asset(self, program_id: str, asset_type: AssetType, value: str) -> ScopeDecision:
        """Verifica si un asset (dominio, IP, etc.) está en alcance."""
        policy = self._policies.get(program_id)
        if not policy:
            return ScopeDecision.UNKNOWN
        decision = policy.is_asset_in_scope(asset_type, value)
        self._emit_event(program_id, value, decision, f"asset:{asset_type.value}")
        return decision

    def enforce_endpoint(self, program_id: str, url: str) -> None:
        """Fuerza la verificación: lanza excepción si está out-of-scope."""
        decision = self.check_endpoint(program_id, url)
        if decision != ScopeDecision.IN_SCOPE:
            raise ScopeViolationError(
                f"Endpoint {url} no tiene autorización IN_SCOPE verificada para programa {program_id} "
                f"(decision={decision.value})"
            )

    def enforce_asset(self, program_id: str, asset_type: AssetType, value: str) -> None:
        """Fuerza la verificación de asset: lanza excepción si está out-of-scope."""
        decision = self.check_asset(program_id, asset_type, value)
        if decision != ScopeDecision.IN_SCOPE:
            raise ScopeViolationError(
                f"Asset {value} ({asset_type.value}) no tiene autorización IN_SCOPE verificada "
                f"para programa {program_id} (decision={decision.value})"
            )

    def _emit_event(self, program_id: str, target: str, decision: ScopeDecision, check_type: str) -> None:
        self._event_bus.publish(
            "scope.check",
            program_id=program_id,
            target=target,
            decision=decision.value,
            check_type=check_type,
            timestamp=datetime.now(UTC).isoformat(),
        )

    @staticmethod
    def parse_from_platform(platform: str, raw_data: dict[str, Any]) -> ProgramScopePolicy:
        """Factory: parsea scope policy desde datos crudos de una plataforma."""
        if platform == "hackerone":
            return ScopeEnforcer._parse_hackerone(raw_data)
        if platform == "bugcrowd":
            return ScopeEnforcer._parse_bugcrowd(raw_data)
        if platform == "intigriti":
            return ScopeEnforcer._parse_intigriti(raw_data)
        raise ValueError(f"Plataforma no soportada: {platform}")

    @staticmethod
    def _parse_hackerone(data: dict) -> ProgramScopePolicy:
        """Parsea scope desde estructura HackerOne."""
        rules = []
        structured_scope = data.get("structured_scope", [])
        for item in structured_scope:
            asset_type = ScopeEnforcer._map_h1_asset_type(item.get("asset_type", ""))
            identifier = item.get("asset_identifier", "")
            if asset_type == AssetType.URL and isinstance(identifier, str) and "://" not in identifier and "/" not in identifier:
                # Older H1 scopes sometimes serialize a host under URL type.
                # Treat that value as an exact domain rather than an invalid URL regex.
                asset_type = AssetType.DOMAIN
            if asset_type and isinstance(identifier, str) and identifier.strip():
                rules.append(
                    ScopeRule(
                        asset_type=asset_type,
                        pattern=identifier.strip(),
                        # Membership in structured_scopes establishes provider
                        # scope; bounty/report eligibility is a separate fact.
                        is_in_scope=True,
                        description=item.get("instruction", ""),
                        severity=item.get("severity", "medium"),
                    )
                )
        return ProgramScopePolicy(
            program_id=str(data.get("id", "")),
            program_name=data.get("name", ""),
            platform="hackerone",
            rules=rules,
            raw_policy_text=data.get("policy", ""),
        )

    @staticmethod
    def _parse_bugcrowd(data: dict) -> ProgramScopePolicy:
        """Parse the current published Engagement Brief shape or an explicit legacy target list."""
        rules: list[ScopeRule] = []

        def add_target(target: dict, group_flag: bool | None = None) -> None:
            target_flag = target.get("in_scope")
            if not isinstance(target_flag, bool):
                target_flag = target.get("is_in_scope")
            if not isinstance(target_flag, bool):
                target_flag = group_flag
            if not isinstance(target_flag, bool):
                return

            value = (
                target.get("url_location")
                or target.get("uri")
                or target.get("ip_address")
                or target.get("url")
                or target.get("target")
                or target.get("name")
                or ""
            )
            if not isinstance(value, str) or not value.strip():
                return
            category = str(target.get("category") or target.get("type") or "")
            asset_type = ScopeEnforcer._map_bc_asset_type(category)
            if category.lower() in {"website", "api"} and not value.strip().lower().startswith(("http://", "https://")):
                asset_type = AssetType.DOMAIN
            if asset_type is None:
                return
            rules.append(
                ScopeRule(
                    asset_type=asset_type,
                    pattern=value.strip(),
                    is_in_scope=target_flag,
                    description=str(target.get("description") or ""),
                )
            )

        published_briefs = data.get("published_briefs", [])
        for brief in published_briefs if isinstance(published_briefs, list) else []:
            brief = brief if isinstance(brief, dict) else {}
            attrs = brief.get("attributes", brief)
            scope = attrs.get("scope", {}) if isinstance(attrs, dict) else {}
            groups = scope.get("target_groups", []) if isinstance(scope, dict) else []
            for group in groups if isinstance(groups, list) else []:
                group = group if isinstance(group, dict) else {}
                group_attrs = group.get("attributes", group)
                group_flag = group_attrs.get("in_scope") if isinstance(group_attrs, dict) else None
                targets = group_attrs.get("targets", []) if isinstance(group_attrs, dict) else []
                for target in targets if isinstance(targets, list) else []:
                    add_target(target if isinstance(target, dict) else {}, group_flag if isinstance(group_flag, bool) else None)

        # Backward compatibility for archived normalized target arrays.
        targets = data.get("targets", [])
        if not rules and isinstance(targets, list):
            for target in targets:
                if isinstance(target, dict):
                    add_target(target)

        return ProgramScopePolicy(
            program_id=str(data.get("id", "")),
            program_name=data.get("name", ""),
            platform="bugcrowd",
            rules=rules,
            raw_policy_text=str(data.get("brief", data.get("description", "")) or ""),
        )

    @staticmethod
    def _parse_intigriti(data: dict) -> ProgramScopePolicy:
        """Parsea scope desde estructura Intigriti."""
        rules = []
        domains = data.get("domains", {})
        versioned_domains = domains.get("content", []) if isinstance(domains, dict) else []
        if isinstance(versioned_domains, list) and versioned_domains:
            # Researcher API domains are the published provider scope. The
            # provider does not expose a separate out-of-scope flag here.
            for domain in versioned_domains:
                raw_type = domain.get("type", "")
                if isinstance(raw_type, dict):
                    raw_type = raw_type.get("value", "")
                asset_type = ScopeEnforcer._map_intigriti_asset_type(str(raw_type))
                endpoint = domain.get("endpoint", "")
                if asset_type and endpoint:
                    rules.append(
                        ScopeRule(
                            asset_type=asset_type,
                            pattern=endpoint,
                            is_in_scope=True,
                            description=domain.get("description", ""),
                        )
                    )
        else:
            # Backward-compatible parser for archived legacy scope records.
            scopes = data.get("scope", [])
            for scope in scopes:
                asset_type = ScopeEnforcer._map_intigriti_asset_type(scope.get("type", ""))
                if asset_type:
                    explicit_flag = scope.get("in_scope")
                    if not isinstance(explicit_flag, bool):
                        continue
                    rules.append(
                        ScopeRule(
                            asset_type=asset_type,
                            pattern=scope.get("endpoint", ""),
                            is_in_scope=explicit_flag,
                            description=scope.get("description", ""),
                        )
                    )
        return ProgramScopePolicy(
            program_id=str(data.get("id", "")),
            program_name=data.get("name", ""),
            platform="intigriti",
            rules=rules,
            raw_policy_text=data.get("description", ""),
        )

    @staticmethod
    def _map_h1_asset_type(h1_type: str) -> AssetType | None:
        mapping = {
            "URL": AssetType.URL,
            "DOMAIN": AssetType.DOMAIN,
            "SUBDOMAIN": AssetType.SUBDOMAIN,
            "IP": AssetType.IP,
            "CIDR": AssetType.CIDR,
            "WILDCARD": AssetType.WILDCARD,
            "MOBILE": AssetType.MOBILE_APP,
            "API": AssetType.API_ENDPOINT,
        }
        return mapping.get(h1_type.upper())

    @staticmethod
    def _map_bc_asset_type(bc_type: str) -> AssetType | None:
        mapping = {
            "website": AssetType.URL,
            "api": AssetType.API_ENDPOINT,
            "mobile": AssetType.MOBILE_APP,
            "domain": AssetType.DOMAIN,
            "ip": AssetType.IP,
        }
        return mapping.get(bc_type.lower())

    @staticmethod
    def _map_intigriti_asset_type(intigriti_type: str) -> AssetType | None:
        mapping = {
            "url": AssetType.URL,
            "domain": AssetType.DOMAIN,
            "wildcard": AssetType.WILDCARD,
            "api": AssetType.API_ENDPOINT,
            "mobile": AssetType.MOBILE_APP,
        }
        return mapping.get(intigriti_type.lower())


class ScopeViolationError(Exception):
    """Excepción lanzada cuando se intenta operar fuera de alcance."""

    pass


# Singleton
_enforcer: ScopeEnforcer | None = None


def get_scope_enforcer() -> ScopeEnforcer:
    global _enforcer
    if _enforcer is None:
        _enforcer = ScopeEnforcer()
    return _enforcer
