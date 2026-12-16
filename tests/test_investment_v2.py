"""Investment Engine v2 — mounted at /api/investment-v2 alongside legacy.

Verifies the engine router (ownex_investment_engine package) responds on its
own prefix without shadowing /api/investment (legacy router).

Contract note: ``tests/test_investment_v2_parity.py`` is authoritative. v2
returns the SAME top-level JSON shape as legacy, so endpoints other than
``/portfolio`` are wrapped in ``success`` and ``/portfolio`` returns the
snapshot ``to_dict()`` unwrapped — exactly like the legacy handler.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

# Endpoints whose legacy handler wraps the payload in ``{"success": True, ...}``.
WRAPPED_ENDPOINTS = [
    "/api/investment-v2/status",
    "/api/investment-v2/metrics",
    "/api/investment-v2/strategies",
    "/api/investment-v2/allocation",
]


@pytest.fixture(scope="module")
def client():
    from api.main import app

    return TestClient(app)


@pytest.fixture()
def auth_headers():
    from cores.auth.auth import create_session_token

    return {"Authorization": f"Bearer {create_session_token('test-device')}"}


class TestInvestmentV2Mounted:
    @pytest.mark.parametrize("path", WRAPPED_ENDPOINTS)
    def test_v2_get_endpoints_200(self, client, auth_headers, path):
        resp = client.get(path, headers=auth_headers)
        assert resp.status_code == 200, f"{path} → {resp.status_code}: {resp.text[:200]}"
        assert resp.json()["success"] is True

    def test_v2_portfolio_returns_unwrapped_snapshot(self, client, auth_headers):
        """Legacy parity: /portfolio is the snapshot dict, not a ``success`` envelope."""
        resp = client.get("/api/investment-v2/portfolio", headers=auth_headers)
        assert resp.status_code == 200, resp.text[:200]
        data = resp.json()
        assert "success" not in data
        assert {"total_capital", "deployed", "available", "strategies"} <= set(data)

    def test_legacy_prefix_untouched(self, client, auth_headers):
        """Legacy /api/investment must keep its own contract."""
        resp = client.get("/api/investment/status", headers=auth_headers)
        assert resp.status_code == 200
        data = resp.json()
        assert {"success", "status", "provenance_level"} <= set(data)

    def test_no_prefix_collision(self, client, auth_headers):
        """/api/investment-v2/* and /api/investment/* are separate mounts with
        identical contracts; neither shadows the other."""
        v2 = client.get("/api/investment-v2/status", headers=auth_headers)
        legacy = client.get("/api/investment/status", headers=auth_headers)
        assert v2.status_code == 200 and legacy.status_code == 200
        assert set(v2.json()) == set(legacy.json())
