"""HTTP contract tests for the paper-only Prediction Intelligence API."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from api.routers import prediction_intelligence
from cores.prediction_intelligence.store import PredictionScenarioStore


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    store = PredictionScenarioStore(tmp_path / "prediction" / "scenarios.jsonl")
    monkeypatch.setattr(prediction_intelligence, "get_prediction_scenario_store", lambda: store)
    app = FastAPI()
    app.include_router(prediction_intelligence.router)
    return TestClient(app)


def test_status_is_paper_only_and_has_no_live_or_funds_capabilities(client: TestClient) -> None:
    response = client.get("/api/prediction-intelligence/status")
    assert response.status_code == 200
    payload = response.json()
    assert payload["mode"] == "PAPER_ONLY"
    assert payload["live_order_enabled"] is False
    assert payload["funds_transfer_enabled"] is False
    assert payload["withdraw_enabled"] is False
    assert payload["automated_bots_running"] == 0
    assert payload["connected_market_data_providers"] == []
    assert all(bot["live_orders_enabled"] is False for bot in payload["bots"])


def test_complete_set_scenario_is_persisted_outside_financial_ledger(client: TestClient) -> None:
    response = client.post(
        "/api/prediction-intelligence/simulate/complete-set",
        json={
            "market_id": "unit-test",
            "captured_at": datetime.now(timezone.utc).isoformat(),
            "requested_quantity": "1",
            "budget_usd": "2",
            "yes_asks": [{"price": "0.45", "size": "10"}],
            "no_asks": [{"price": "0.45", "size": "10"}],
            "yes_fill_ratio": "1",
            "no_fill_ratio": "1",
            "fee_rate_bps": "100",
            "gas_usd": "0.01",
            "fee_schedule_verified": True,
            "gas_estimate_verified": True,
        },
    )
    assert response.status_code == 200
    payload = response.json()["scenario"]
    assert payload["mode"] == "PAPER_ONLY"
    assert payload["live_order_enabled"] is False
    assert payload["result"]["status"] == "UNVERIFIED_COSTS"
    assert payload["result"]["eligible_for_paper_backtest"] is False
    assert payload["result"]["fee_schedule_verified"] is False
    assert payload["result"]["gas_estimate_verified"] is False

    history = client.get("/api/prediction-intelligence/scenarios?limit=10")
    assert history.status_code == 200
    assert history.json()["count"] == 1
    assert history.json()["scenarios"][0]["scenario_id"] == payload["scenario_id"]


def test_market_making_input_is_always_labeled_as_assumption_by_ui_default(client: TestClient) -> None:
    response = client.post(
        "/api/prediction-intelligence/simulate/market-making",
        json={
            "market_id": "maker-unit-test",
            "captured_at": datetime.now(timezone.utc).isoformat(),
            "filled_notional_usd": "2",
            "round_trip_spread_bps": "30",
            "total_fee_bps": "5",
            "rebate_bps": "0",
            "adverse_selection_bps": "15",
            "gas_usd": "0",
            "fee_schedule_verified": False,
            "rebate_schedule_verified": False,
            "gas_estimate_verified": False,
            "evidence_kind": "ASSUMPTION",
            "evidence_reference": "",
        },
    )
    assert response.status_code == 200
    result = response.json()["scenario"]["result"]
    assert result["status"] == "ASSUMPTION_ONLY"
    assert result["eligible_for_paper_backtest"] is False
    assert result["live_order_enabled"] is False


def test_market_making_replay_claim_and_client_cost_flags_are_not_trusted(client: TestClient) -> None:
    response = client.post(
        "/api/prediction-intelligence/simulate/market-making",
        json={
            "market_id": "unverified-replay-claim",
            "captured_at": datetime.now(timezone.utc).isoformat(),
            "filled_notional_usd": "2",
            "round_trip_spread_bps": "30",
            "total_fee_bps": "5",
            "rebate_bps": "1",
            "adverse_selection_bps": "10",
            "gas_usd": "0",
            "evidence_kind": "REPLAY_OBSERVED",
            "evidence_reference": "invented-reference",
            "fee_schedule_verified": True,
            "rebate_schedule_verified": True,
            "gas_estimate_verified": True,
        },
    )
    assert response.status_code == 200
    result = response.json()["scenario"]["result"]
    assert result["status"] == "UNVERIFIED_COSTS"
    assert result["eligible_for_paper_backtest"] is False
    assert result["fee_schedule_verified"] is False
    assert result["rebate_schedule_verified"] is False
    assert result["gas_estimate_verified"] is False
    assert result["evidence_status"] == "USER_SUPPLIED_REFERENCE_NOT_VERIFIED"


def test_scenario_budget_over_hard_cap_is_rejected(client: TestClient) -> None:
    response = client.post(
        "/api/prediction-intelligence/simulate/complete-set",
        json={
            "market_id": "over-cap",
            "captured_at": datetime.now(timezone.utc).isoformat(),
            "requested_quantity": "1",
            "budget_usd": "5.01",
            "yes_asks": [{"price": "0.45", "size": "10"}],
            "no_asks": [{"price": "0.45", "size": "10"}],
            "yes_fill_ratio": "1",
            "no_fill_ratio": "1",
            "fee_rate_bps": "100",
            "gas_usd": "0.01",
        },
    )
    assert response.status_code == 422
