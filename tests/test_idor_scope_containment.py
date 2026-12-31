"""Regression tests for IDOR replay containment."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException

from api.routers.idor import idor_scan
from cores.target_auth.idor_tester import IDORTester
from cores.validation.replayer import AuthContext


def test_idor_tester_returns_inconclusive_without_replaying() -> None:
    replayer = MagicMock()
    tester = IDORTester(replayer=replayer)

    report = tester.scan(
        target_id=1,
        endpoint_id=2,
        baseline_auth=AuthContext(token="baseline"),
        probe_auth=AuthContext(token="probe"),
        url="https://example.invalid/api/users/123",
        method="GET",
    )

    assert report.total_tests == 0
    assert report.vulnerable == []
    assert report.blocked == []
    assert report.inconclusive == []
    assert report.elapsed_ms == 0
    replayer.execute.assert_not_called()


def test_idor_api_route_is_disabled_before_database_or_identity_lookup() -> None:
    with pytest.raises(HTTPException) as exc:
        idor_scan(None)

    assert exc.value.status_code == 503
