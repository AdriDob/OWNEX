"""Parity tests: /api/investment (legacy) vs /api/investment-v2 (engine).

Batch 1–2 of the investment migration. Each v2 handler must return the same
top-level JSON shape as its legacy counterpart so the frontend can be switched
per endpoint with no adapter. Tests run against an isolated FastAPI app so the
auth middleware of ``api.main`` does not mask handler-level contract drift.
"""

from __future__ import annotations

import pytest

pytest.importorskip("ownex_investment_engine", reason="investment engine not installed")

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from api.routers.investments import router  # noqa: E402

# Legacy contract: top-level keys declared by api/routers/investment.py handlers.
LEGACY_GET_CONTRACTS = {
    "/status": {"success", "status", "provenance_level", "provenance_trades"},
    "/metrics": {"success", "metrics", "strategy_attribution", "pnl_chart"},
    "/strategies": {"success", "strategies"},
    "/allocation": {"success", "allocation", "config"},
    # Legacy /portfolio returns snapshot.to_dict() unwrapped.
    "/portfolio": {
        "total_capital",
        "deployed",
        "available",
        "total_pnl",
        "total_pnl_pct",
        "deployment_rate",
        "strategies",
        "timestamp",
    },
}


@pytest.fixture(scope="module")
def client() -> TestClient:
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def test_v2_exposes_expected_routes() -> None:
    paths = {route.path for route in router.routes}
    expected = {f"/api/investment-v2{path}" for path in LEGACY_GET_CONTRACTS}
    expected |= {
        "/api/investment-v2/allocation/update-capital",
        "/api/investment-v2/allocation/allocate-payout",
    }
    assert paths == expected


@pytest.mark.parametrize(("path", "keys"), sorted(LEGACY_GET_CONTRACTS.items()))
def test_v2_get_matches_legacy_contract(client: TestClient, path: str, keys: set[str]) -> None:
    response = client.get(f"/api/investment-v2{path}")
    assert response.status_code == 200, response.text
    assert set(response.json()) == keys


def test_v2_update_capital_contract(client: TestClient) -> None:
    response = client.post("/api/investment-v2/allocation/update-capital", json={"total_usd": 1234.0})
    assert response.status_code == 200, response.text
    assert response.json() == {"success": True, "total_capital_usd": 1234.0}


def test_v2_allocate_payout_contract(client: TestClient) -> None:
    response = client.post(
        "/api/investment-v2/allocation/allocate-payout",
        json={"amount": 50.0, "source": "pytest"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["success"] is True
    assert body["allocation"]["allocated"] == 50.0


def test_v2_allocate_payout_rejects_non_positive(client: TestClient) -> None:
    response = client.post("/api/investment-v2/allocation/allocate-payout", json={"amount": -1})
    assert response.status_code == 400


def test_v2_does_not_shadow_legacy_mount() -> None:
    """The real app must keep /api/investment on the legacy router.

    Checked against api/main.py source instead of booting the full app: booting
    loads every core router and is too slow/noisy for a contract test.
    """
    from pathlib import Path

    source = (Path(__file__).resolve().parents[1] / "api" / "main.py").read_text()
    legacy_at = source.index("app.include_router(investment.router)")
    v2_at = source.index("app.include_router(investments.router)")
    assert legacy_at < v2_at, "legacy router must stay mounted"
    assert router.prefix == "/api/investment-v2"
