"""HTTP contract tests for the paper-only Prediction Intelligence API."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.routers import prediction_intelligence
from cores.prediction_intelligence.store import PredictionScenarioStore


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    store = PredictionScenarioStore(
        tmp_path / "prediction" / "scenarios.jsonl",
        tmp_path / "prediction" / "market_snapshots.jsonl",
    )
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
            "captured_at": datetime.now(UTC).isoformat(),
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
            "captured_at": datetime.now(UTC).isoformat(),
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
            "captured_at": datetime.now(UTC).isoformat(),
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
            "captured_at": datetime.now(UTC).isoformat(),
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



def test_limitless_public_data_is_blocked_until_both_gates_are_enabled(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OWNEX_PREDICTION_LIMITLESS_LEGAL_REVIEW_APPROVED", "0")
    status = client.get("/api/prediction-intelligence/status")
    assert status.status_code == 200
    provider = status.json()["limitless_read_only"]
    assert provider["enabled"] is False
    assert provider["live_orders_enabled"] is False
    assert provider["funds_transfer_enabled"] is False

    response = client.get("/api/prediction-intelligence/providers/limitless/markets")
    assert response.status_code == 403


def test_limitless_stays_blocked_when_legal_flag_exists_but_connection_permission_is_missing(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OWNEX_PREDICTION_LIMITLESS_LEGAL_REVIEW_APPROVED", "1")
    monkeypatch.setattr(prediction_intelligence.permissions, "allows", lambda *_args: False)
    response = client.get("/api/prediction-intelligence/providers/limitless/markets")
    assert response.status_code == 403


def test_limitless_capture_is_read_only_and_persists_raw_snapshot(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OWNEX_PREDICTION_LIMITLESS_LEGAL_REVIEW_APPROVED", "1")
    monkeypatch.setattr(prediction_intelligence.permissions, "allows", lambda *_args: True)

    class FakeLimitlessClient:
        def get_orderbook(self, slug: str):
            assert slug == "sample-market"
            return {
                "provider": "limitless",
                "market_slug": slug,
                "captured_at": datetime.now(UTC).isoformat(),
                "source_timestamp": None,
                "source_timestamp_status": "NOT_PROVIDED_BY_ORDERBOOK_ENDPOINT",
                "source_freshness": "UNKNOWN",
                "yes_asks": [{"price": "0.4", "size": "2"}],
                "yes_bids": [{"price": "0.3", "size": "3"}],
                "no_asks": [{"price": "0.7", "size": "3"}],
                "no_bids": [{"price": "0.6", "size": "2"}],
                "raw_response_sha256": "a" * 64,
                "raw_payload": {"asks": [], "bids": []},
                "read_only": True,
                "live_orders_enabled": False,
            }

        def close(self):
            return None

    monkeypatch.setattr(prediction_intelligence, "_limitless_client", FakeLimitlessClient)
    response = client.post("/api/prediction-intelligence/providers/limitless/capture/sample-market")
    assert response.status_code == 200
    payload = response.json()
    assert payload["live_orders_enabled"] is False
    assert "raw_payload" not in payload["snapshot"]

    store = prediction_intelligence.get_prediction_scenario_store()
    snapshots = store.recent_market_snapshots(10)
    assert len(snapshots) == 1
    assert snapshots[0]["raw_response_sha256"] == "a" * 64
    assert snapshots[0]["snapshot_id"]


def test_complete_set_uses_stored_limitless_book_and_ignores_client_book_values(
    client: TestClient,
) -> None:
    store = prediction_intelligence.get_prediction_scenario_store()
    snapshot_id = "12345678-1234-4234-9234-123456789abc"
    store.append_market_snapshot(
        {
            "snapshot_id": snapshot_id,
            "provider": "limitless",
            "market_slug": "immutable-market",
            "captured_at": datetime.now(UTC).isoformat(),
            "source_timestamp": None,
            "source_timestamp_status": "NOT_PROVIDED_BY_ORDERBOOK_ENDPOINT",
            "source_freshness": "UNKNOWN",
            "yes_asks": [{"price": "0.40", "size": "2"}],
            "yes_bids": [{"price": "0.30", "size": "3"}],
            "no_asks": [{"price": "0.70", "size": "3"}],
            "no_bids": [{"price": "0.60", "size": "2"}],
            "raw_response_sha256": "c" * 64,
            "raw_payload": {"book": "retained-locally"},
            "read_only": True,
            "live_orders_enabled": False,
        }
    )

    response = client.post(
        "/api/prediction-intelligence/simulate/complete-set",
        json={
            "market_id": "caller-invented-market",
            "captured_at": datetime.now(UTC).isoformat(),
            "requested_quantity": "1",
            "budget_usd": "2",
            "snapshot_id": snapshot_id,
            "yes_asks": [{"price": "0.10", "size": "100"}],
            "no_asks": [{"price": "0.10", "size": "100"}],
            "yes_fill_ratio": "1",
            "no_fill_ratio": "1",
            "fee_rate_bps": "1",
            "gas_usd": "0",
        },
    )
    assert response.status_code == 200
    scenario = response.json()["scenario"]
    result = scenario["result"]
    assert result["provider"] == "limitless"
    assert result["snapshot_id"] == snapshot_id
    assert result["source_snapshot_sha256"] == "c" * 64
    assert result["market_id"] == "limitless:immutable-market"
    assert result["yes_cost_usd"] == "0.40000000"
    assert result["no_cost_usd"] == "0.70000000"
    assert result["source_timestamp_status"] == "NOT_PROVIDED_BY_ORDERBOOK_ENDPOINT"
    assert result["source_freshness"] == "UNKNOWN"
    assert result["status"] == "UNVERIFIED_COSTS"
    assert result["fee_schedule_verified"] is False
    assert result["gas_estimate_verified"] is False
    assert result["eligible_for_paper_backtest"] is False
    assert scenario["input"]["snapshot_id"] == snapshot_id


def test_complete_set_rejects_unknown_local_limitless_snapshot_id(client: TestClient) -> None:
    response = client.post(
        "/api/prediction-intelligence/simulate/complete-set",
        json={
            "market_id": "unknown",
            "captured_at": datetime.now(UTC).isoformat(),
            "requested_quantity": "1",
            "snapshot_id": "12345678-1234-4234-9234-123456789abd",
            "yes_fill_ratio": "1",
            "no_fill_ratio": "1",
            "fee_rate_bps": "100",
            "gas_usd": "0",
        },
    )
    assert response.status_code == 404


def test_saved_limitless_snapshots_are_read_from_local_store_without_provider_gate(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OWNEX_PREDICTION_LIMITLESS_LEGAL_REVIEW_APPROVED", "0")
    snapshot = {
        "snapshot_id": "22345678-1234-4234-9234-123456789abc",
        "provider": "limitless",
        "market_slug": "saved-market",
        "captured_at": datetime.now(UTC).isoformat(),
        "source_timestamp": None,
        "source_timestamp_status": "NOT_PROVIDED_BY_ORDERBOOK_ENDPOINT",
        "source_freshness": "UNKNOWN",
        "yes_asks": [{"price": "0.4", "size": "2"}],
        "yes_bids": [{"price": "0.3", "size": "3"}],
        "no_asks": [{"price": "0.7", "size": "3"}],
        "no_bids": [{"price": "0.6", "size": "2"}],
        "raw_response_sha256": "b" * 64,
        "raw_payload": {"secretly_large_raw_book": True},
        "read_only": True,
        "live_orders_enabled": False,
    }
    store = prediction_intelligence.get_prediction_scenario_store()
    store.append_market_snapshot(snapshot)

    response = client.get("/api/prediction-intelligence/providers/limitless/snapshots?limit=10")
    assert response.status_code == 200
    payload = response.json()
    assert payload["provider_contacted"] is False
    assert payload["live_orders_enabled"] is False
    assert payload["count"] == 1
    saved = payload["snapshots"][0]
    assert saved["market_slug"] == "saved-market"
    assert saved["source_freshness"] == "UNKNOWN"
    assert saved["raw_response_sha256"] == "b" * 64
    assert "raw_payload" not in saved
