"""Investment Engine v2 — mounted at /api/investment-v2 alongside legacy.

Verifies the engine router (ownex_investment_engine package) responds on its
own prefix without shadowing /api/investment (legacy router).
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    from api.main import app

    return TestClient(app)


@pytest.fixture()
def auth_headers():
    from cores.auth.auth import create_session_token

    return {"Authorization": f"Bearer {create_session_token('test-device')}"}


class TestInvestmentV2Mounted:
    @pytest.mark.parametrize(
        "path",
        [
            "/api/investment-v2/status",
            "/api/investment-v2/metrics",
            "/api/investment-v2/strategies",
            "/api/investment-v2/allocation",
            "/api/investment-v2/portfolio",
        ],
    )
    def test_v2_get_endpoints_200(self, client, auth_headers, path):
        resp = client.get(path, headers=auth_headers)
        assert resp.status_code == 200, f"{path} → {resp.status_code}: {resp.text[:200]}"
        assert resp.json()["success"] is True

    def test_legacy_prefix_untouched(self, client, auth_headers):
        """Legacy /api/investment must keep its own contract (not v2's)."""
        resp = client.get("/api/investment/status", headers=auth_headers)
        assert resp.status_code == 200
        data = resp.json()
        assert "status" in data  # legacy contract, not {"snapshot": ...}

    def test_no_prefix_collision(self, client, auth_headers):
        """/api/investment-v2/* must not leak into /api/investment/*."""
        resp = client.get("/api/investment-v2/status", headers=auth_headers)
        assert "snapshot" in resp.json()
        resp = client.get("/api/investment/status", headers=auth_headers)
        assert "snapshot" not in resp.json()
