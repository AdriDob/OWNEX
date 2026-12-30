"""Probe Engine — orchestrates hypothesis → probe → analysis → evidence pipeline."""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any

from core.auth.provider import AuthConfig
from core.capabilities.registry import get_capability_registry
from core.http_probe.analyzer import AnalysisResult, Analyzer
from core.http_probe.probes import (
    AuthBypassProbe,
    BaseProbe,
    HttpResponse,
    IDORProbe,
    ProbeResult,
    SQLiProbe,
    SSRFProbe,
    XSSProbe,
)

logger = logging.getLogger("ownex.http_probe.engine")

# ── HTTP client abstraction ───────────────────────────────────


@dataclass
class ProbeRequest:
    """A request to send."""

    url: str
    method: str = "GET"
    params: dict[str, str] = field(default_factory=dict)
    headers: dict[str, str] = field(default_factory=dict)
    body: dict[str, Any] | None = None
    timeout: float = 10.0


class HTTPClient:
    """HTTP client for sending probe requests.

    Wraps httpx with retry, timeout, and redirect control.
    Falls back to urllib if httpx is unavailable.
    """

    def __init__(self, timeout: float = 10.0, follow_redirects: bool = False, auth_config: AuthConfig | None = None) -> None:
        self._timeout = timeout
        self._follow_redirects = follow_redirects
        self._auth_config = auth_config
        self._client: Any = None
        self._init_client()

    def _init_client(self) -> None:
        try:
            import httpx

            self._client = httpx.Client(
                timeout=self._timeout,
                follow_redirects=self._follow_redirects,
                verify=False,
            )

            if self._auth_config is not None:
                from core.auth.injector import inject_into_client

                inject_into_client(self._client, self._auth_config)

        except ImportError:
            self._client = None

    def send(self, request: ProbeRequest) -> HttpResponse:
        """Fail closed: no HTTP requests without verified program scope."""
        return HttpResponse(
            status_code=0,
            error="HTTP probing is disabled until verified program scope is enforced.",
            url=request.url,
        )

    def _send_with_httpx(self, request: ProbeRequest) -> HttpResponse:
        """Block direct calls to the private httpx transport."""
        return HttpResponse(
            status_code=0,
            error="HTTP probing is disabled until verified program scope is enforced.",
            url=request.url,
        )

    def _send_with_urllib(self, request: ProbeRequest) -> HttpResponse:
        """Block direct calls to the private urllib transport."""
        return HttpResponse(
            status_code=0,
            error="HTTP probing is disabled until verified program scope is enforced.",
            url=request.url,
        )

    def close(self) -> None:
        if self._client and hasattr(self._client, "close"):
            self._client.close()


# ── Probe Engine ──────────────────────────────────────────────


class ProbeEngine:
    """Main engine that orchestrates hypothesis probing.

    Flow:
    1. Accept a hypothesis (with endpoint, method, vuln_type, params)
    2. Select the appropriate probe based on vulnerability type
    3. Send baseline request (clean) + probe requests (with payloads)
    4. Analyze responses for vulnerability indicators
    5. Return structured ProbeResult + AnalysisResult

    Integration:
    - Registers capabilities in CapabilityRegistry
    - Publishes events (probe:started, probe:completed, probe:failed)
    - Returns data compatible with EvidenceComposer
    """

    PROBE_MAP: dict[str, type[BaseProbe]] = {
        "idor": IDORProbe,
        "ssrf": SSRFProbe,
        "xss": XSSProbe,
        "sqli": SQLiProbe,
        "auth_bypass": AuthBypassProbe,
    }

    def __init__(self, http_client: HTTPClient | None = None, auth_config: AuthConfig | None = None) -> None:
        self._client = http_client or HTTPClient(timeout=10.0, follow_redirects=False, auth_config=auth_config)
        self._analyzer = Analyzer()
        self._register_capabilities()

    def _register_capabilities(self) -> None:
        reg = get_capability_registry()
        reg.register(
            "probe_idor",
            "http_probe",
            {"vuln_type": "idor", "description": "Probe for IDOR vulnerabilities"},
            description="Probe endpoints for Insecure Direct Object Reference vulnerabilities",
        )
        reg.register(
            "probe_ssrf",
            "http_probe",
            {"vuln_type": "ssrf", "description": "Probe for SSRF vulnerabilities"},
            description="Probe endpoints for Server-Side Request Forgery vulnerabilities",
        )
        reg.register(
            "probe_xss",
            "http_probe",
            {"vuln_type": "xss", "description": "Probe for XSS vulnerabilities"},
            description="Probe endpoints for Cross-Site Scripting vulnerabilities",
        )
        reg.register(
            "probe_sqli",
            "http_probe",
            {"vuln_type": "sqli", "description": "Probe for SQL injection vulnerabilities"},
            description="Probe endpoints for SQL Injection vulnerabilities",
        )
        reg.register(
            "probe_auth_bypass",
            "http_probe",
            {"vuln_type": "auth_bypass", "description": "Probe for authentication bypass vulnerabilities"},
            description="Probe endpoints for authentication bypass vulnerabilities",
        )
        logger.info("HTTP Probe capabilities registered")

    def _publish_event(self, event_type: str, payload: dict[str, Any]) -> None:
        """Publish an event to the EventBus if available."""
        try:
            from cores.events.event_bus import get_event_bus as _get_bus

            bus = _get_bus()
            bus.publish(event_type, **payload)
        except Exception:  # noqa: BLE001
            pass  # Event bus may not be initialized

    def probe(
        self,
        hypothesis_id: str,
        endpoint: str,
        method: str,
        vulnerability_type: str,
        params: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
    ) -> AnalysisResult:
        """Do not probe arbitrary endpoints until verified program scope exists."""
        if vulnerability_type not in self.PROBE_MAP:
            return AnalysisResult(
                hypothesis_id=hypothesis_id,
                vulnerability_type=vulnerability_type,
                endpoint=endpoint,
                method=method,
                status="unknown",
                confidence=0.0,
                indicators=[f"Unsupported vulnerability type: {vulnerability_type}"],
            )
        logger.warning(
            "HTTP probe blocked for hypothesis %s: verified program scope and evidence provenance are unavailable",
            hypothesis_id,
        )
        return AnalysisResult(
            hypothesis_id=hypothesis_id,
            vulnerability_type=vulnerability_type,
            endpoint=endpoint,
            method=method,
            status="unknown",
            confidence=0.0,
            indicators=[
                "Active HTTP probing is disabled until verified program scope and "
                "request-bound evidence provenance are enforced."
            ],
        )

    def probe_batch(
        self,
        hypotheses: list[dict[str, Any]],
    ) -> list[AnalysisResult]:
        """Probe multiple hypotheses in sequence.

        Each hypothesis dict must contain:
            hypothesis_id, endpoint, method, vulnerability_type
            Optional: params, headers
        """
        results: list[AnalysisResult] = []
        for hyp in hypotheses:
            result = self.probe(
                hypothesis_id=hyp.get("hypothesis_id", ""),
                endpoint=hyp.get("endpoint", ""),
                method=hyp.get("method", "GET"),
                vulnerability_type=hyp.get("vulnerability_type", "generic"),
                params=hyp.get("params"),
                headers=hyp.get("headers"),
            )
            results.append(result)
        return results

    def supported_types(self) -> list[str]:
        """Return list of supported vulnerability types."""
        return list(self.PROBE_MAP.keys())

    def _send(self, req: dict[str, Any]) -> HttpResponse:
        """Send a request dict via the HTTP client."""
        probe_req = ProbeRequest(
            url=req.get("url", ""),
            method=req.get("method", "GET"),
            params=req.get("params", {}),
            headers=req.get("headers", {}),
            body=req.get("body"),
        )
        return self._client.send(probe_req)

    def close(self) -> None:
        """Close the HTTP client."""
        self._client.close()
