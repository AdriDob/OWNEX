"""Regression tests for the offensive HTTP ProbeEngine scope guard."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from core.offensive.probe.engine import ProbeEngine as CoreProbeEngine
from cores.offensive.probe.engine import ProbeEngine as CoresProbeEngine


@pytest.mark.parametrize("engine_cls", [CoreProbeEngine, CoresProbeEngine])
def test_probe_returns_unexecuted_result_without_scope(engine_cls) -> None:
    engine = engine_cls()
    hypothesis = SimpleNamespace(
        id="hyp-1",
        vulnerability_type="idor",
        endpoint="https://example.invalid/api/users/1",
        method="GET",
    )

    result = engine.probe(hypothesis)

    assert result.confirmed is False
    assert result.confidence == 0.0
    assert result.evidence == []
    assert "verified program scope" in result.error.lower()


@pytest.mark.parametrize("engine_cls", [CoreProbeEngine, CoresProbeEngine])
def test_probe_raw_does_not_send_unscoped_request(engine_cls) -> None:
    result = engine_cls().probe_raw("https://example.invalid/admin")

    assert result.status_code == 0
    assert result.body_size == 0
    assert "verified program scope" in result.body.lower()


@pytest.mark.parametrize("engine_cls", [CoreProbeEngine, CoresProbeEngine])
def test_execute_plan_does_not_send_unscoped_requests(engine_cls) -> None:
    plan = SimpleNamespace(
        hypothesis_id="hyp-2",
        vulnerability_type="sqli",
        endpoint_path="/search",
        target="https://example.invalid",
        steps=[SimpleNamespace(method="GET")],
    )

    result = engine_cls().execute_plan(plan)

    assert result.confirmed is False
    assert result.confidence == 0.0
    assert result.evidence == []
    assert "verified program scope" in result.error.lower()


@pytest.mark.parametrize("engine_cls", [CoreProbeEngine, CoresProbeEngine])
def test_private_transport_helper_refuses_direct_request(engine_cls) -> None:
    engine = engine_cls()

    with pytest.raises(RuntimeError, match="verified program scope"):
        engine._send_request(
            client=MagicMock(),
            label="test",
            method="GET",
            url="https://example.invalid/",
            params={},
            headers={},
        )
