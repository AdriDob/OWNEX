from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

from cores.validation.replayer import AuthContext, RequestReplayer, RequestSpec

logger = logging.getLogger("ownex.idor_tester")

IDOR_PARAM_PATTERNS = [
    re.compile(
        r"\b(id|uid|user_id|account_id|customer_id|profile_id|order_id|invoice_id|document_id|file_id|ticket_id|msg_id|post_id|article_id|product_id|sku|reference|token|key)\b",
        re.I,
    ),
    re.compile(r"/api/(?:v\d+/)?(?:users|accounts|customers|profiles|orders|invoices|documents|files|tickets|messages|posts|articles|products)/(\d+)"),
    re.compile(
        r"/api/(?:v\d+/)?(?:users|accounts|customers|profiles|orders|invoices|documents|files|tickets|messages|posts|articles|products)/([a-f0-9-]{36})"
    ),
]

SENSITIVE_PATTERNS: dict[str, re.Pattern] = {
    "email": re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}"),
    "ssn": re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    "phone": re.compile(r"\b\d{3}[-.]?\d{3}[-.]?\d{4}\b"),
    "credit_card": re.compile(r"\b\d{4}[- ]?\d{4}[- ]?\d{4}[- ]?\d{4}\b"),
    "jwt": re.compile(r"eyJ[A-Za-z0-9_-]+\.eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+"),
}


@dataclass
class IDORTestResult:
    parameter: str
    original_value: str
    probe_value: str
    baseline_status: int
    probe_status: int
    body_diff_ratio: float
    sensitive_fields_leaked: list[str]
    verdict: str  # vulnerable, blocked, inconclusive
    reason: str


@dataclass
class IDORScanReport:
    target_id: int
    endpoint_id: int
    identity_baseline_id: int
    identity_probe_id: int
    total_tests: int
    vulnerable: list[IDORTestResult]
    blocked: list[IDORTestResult]
    inconclusive: list[IDORTestResult]
    elapsed_ms: int


class IDORTester:
    def __init__(self, replayer: RequestReplayer | None = None):
        self._replayer = replayer or RequestReplayer()

    def _extract_idor_candidates(self, url: str, method: str) -> list[dict[str, str]]:
        parsed = urlparse(url)
        candidates: list[dict[str, str]] = []

        for pattern in IDOR_PARAM_PATTERNS[1:]:
            match = pattern.search(url)
            if match and len(match.groups()) > 0:
                candidates.append(
                    {
                        "type": "path",
                        "name": "path_id",
                        "original": match.group(1),
                        "location": "path",
                    }
                )

        query_params = parse_qs(parsed.query)
        for key, values in query_params.items():
            if IDOR_PARAM_PATTERNS[0].search(key):
                for val in values:
                    if val and len(val) > 1 and val != "0":
                        candidates.append(
                            {
                                "type": "query",
                                "name": key,
                                "original": val,
                                "location": "query",
                            }
                        )

        return candidates

    def _generate_probe_value(self, original: str) -> str:
        stripped = original.strip()
        if stripped.isdigit():
            val = int(stripped)
            if val <= 1:
                return str(val + 100)
            if val <= 100:
                return str(val + 1000)
            return str(val + 1)
        uuid_match = re.match(r"([a-f0-9-]{36})", stripped, re.I)
        if uuid_match:
            parts = list(uuid_match.group(1))
            for i in range(len(parts) - 1, -1, -1):
                if parts[i] != "f" and parts[i] != "F":
                    parts[i] = hex(int(parts[i], 16) + 1)[2:]
                    break
            return "".join(parts)
        return f"{stripped}_other"

    def _build_probe_spec(self, spec: RequestSpec, candidate: dict[str, str], probe_val: str) -> RequestSpec:
        url = spec.url
        if candidate["location"] == "path":
            url = url.replace(candidate["original"], probe_val, 1)
        elif candidate["location"] == "query":
            parsed = urlparse(url)
            params = parse_qs(parsed.query, keep_blank_values=True)
            params[candidate["name"]] = [probe_val]
            new_query = urlencode(params, doseq=True)
            url = urlunparse(parsed._replace(query=new_query))

        return RequestSpec(
            url=url,
            method=spec.method,
            headers=dict(spec.headers),
            params=dict(spec.params),
            body=spec.body,
        )

    def _detect_sensitive_leaks(self, body: str) -> list[str]:
        found: list[str] = []
        for label, pattern in SENSITIVE_PATTERNS.items():
            if pattern.search(body):
                found.append(label)
        return found

    def scan(
        self,
        target_id: int,
        endpoint_id: int,
        baseline_auth: AuthContext,
        probe_auth: AuthContext,
        url: str,
        method: str = "GET",
        headers: dict[str, str] | None = None,
        params: dict[str, str] | None = None,
        body: str | None = None,
    ) -> IDORScanReport:
        """Fail closed until this endpoint has verified program scope."""
        logger.warning(
            "IDOR testing blocked for endpoint %s: verified program scope and evidence provenance are unavailable",
            endpoint_id,
        )
        return IDORScanReport(
            target_id=target_id,
            endpoint_id=endpoint_id,
            identity_baseline_id=0,
            identity_probe_id=0,
            total_tests=0,
            vulnerable=[],
            blocked=[],
            inconclusive=[],
            elapsed_ms=0,
        )

