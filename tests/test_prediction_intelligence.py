"""Offline tests for the Prediction Intelligence paper-only calculators."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from cores.prediction_intelligence.engine import simulate_complete_set, simulate_market_making
from cores.prediction_intelligence.store import PredictionScenarioStore


def _complete_payload(**overrides):
    payload = {
        "market_id": "manual-test-market",
        "captured_at": datetime.now(UTC),
        "requested_quantity": Decimal("1"),
        "budget_usd": Decimal("2"),
        "yes_asks": [{"price": Decimal("0.45"), "size": Decimal("10")}],
        "no_asks": [{"price": Decimal("0.45"), "size": Decimal("10")}],
        "yes_fill_ratio": Decimal("1"),
        "no_fill_ratio": Decimal("1"),
        "fee_rate_bps": Decimal("100"),
        "gas_usd": Decimal("0.01"),
        "fee_schedule_verified": True,
        "gas_estimate_verified": True,
    }
    payload.update(overrides)
    return payload


def test_complete_set_reports_net_edge_after_costs():
    result = simulate_complete_set(_complete_payload())
    assert result["status"] == "POSITIVE_NET_EDGE_PAPER_ONLY"
    assert Decimal(result["net_if_complete_sets_redeem_usd"]) > 0
    assert result["eligible_for_paper_backtest"] is True
    assert result["live_order_enabled"] is False


def test_complete_set_penalizes_unhedged_leg_instead_of_crediting_it():
    result = simulate_complete_set(_complete_payload(no_fill_ratio=Decimal("0.5")))
    assert result["status"] == "UNHEDGED_LEG_RISK"
    assert Decimal(result["unhedged_quantity"]) > 0
    assert result["unhedged_inventory_credited"] is False
    assert result["eligible_for_paper_backtest"] is False


def test_complete_set_never_qualifies_with_unverified_costs():
    result = simulate_complete_set(_complete_payload(fee_schedule_verified=False))
    assert result["status"] == "UNVERIFIED_COSTS"
    assert result["eligible_for_paper_backtest"] is False


def test_complete_set_preserves_limitless_snapshot_provenance_without_claiming_freshness():
    result = simulate_complete_set(
        _complete_payload(
            source_provider="limitless",
            snapshot_id="snapshot-id-123456789012345678901234567890",
            source_timestamp_status="NOT_PROVIDED_BY_ORDERBOOK_ENDPOINT",
            source_freshness="UNKNOWN",
            fee_schedule_verified=False,
            gas_estimate_verified=False,
        )
    )
    assert result["provider"] == "limitless"
    assert result["snapshot_id"] == "snapshot-id-123456789012345678901234567890"
    assert result["source_timestamp_status"] == "NOT_PROVIDED_BY_ORDERBOOK_ENDPOINT"
    assert result["source_freshness"] == "UNKNOWN"
    assert result["status"] == "UNVERIFIED_COSTS"
    assert result["eligible_for_paper_backtest"] is False


def test_complete_set_rejects_stale_snapshot():
    result = simulate_complete_set(
        _complete_payload(captured_at=datetime.now(UTC) - timedelta(minutes=10))
    )
    assert result["status"] == "STALE_SNAPSHOT"
    assert result["eligible_for_paper_backtest"] is False


def test_complete_set_respects_hard_five_dollar_cap():
    with pytest.raises(ValueError):
        simulate_complete_set(_complete_payload(budget_usd=Decimal("5.01")))


def _maker_payload(**overrides):
    payload = {
        "market_id": "manual-maker-market",
        "captured_at": datetime.now(UTC),
        "filled_notional_usd": Decimal("2"),
        "round_trip_spread_bps": Decimal("30"),
        "total_fee_bps": Decimal("5"),
        "rebate_bps": Decimal("1"),
        "adverse_selection_bps": Decimal("10"),
        "gas_usd": Decimal("0.001"),
        "fee_schedule_verified": True,
        "rebate_schedule_verified": True,
        "gas_estimate_verified": True,
        "evidence_kind": "REPLAY_OBSERVED",
        "evidence_reference": "local-replay-001",
    }
    payload.update(overrides)
    return payload


def test_market_making_models_net_edge_but_does_not_trust_user_supplied_replay_reference():
    result = simulate_market_making(_maker_payload())
    assert result["status"] == "REPLAY_REFERENCE_UNVERIFIED"
    assert Decimal(result["net_paper_pnl_usd"]) > 0
    assert result["eligible_for_paper_backtest"] is False
    assert result["evidence_status"] == "USER_SUPPLIED_REFERENCE_NOT_VERIFIED"
    assert result["live_order_enabled"] is False


def test_market_making_assumptions_are_not_treated_as_observed_profit():
    result = simulate_market_making(_maker_payload(evidence_kind="ASSUMPTION", evidence_reference=""))
    assert result["status"] == "ASSUMPTION_ONLY"
    assert result["eligible_for_paper_backtest"] is False


def test_market_making_rejects_negative_edge_after_adverse_selection():
    result = simulate_market_making(
        _maker_payload(
            round_trip_spread_bps=Decimal("5"),
            total_fee_bps=Decimal("2"),
            rebate_bps=Decimal("0"),
            adverse_selection_bps=Decimal("20"),
        )
    )
    assert result["status"] == "REPLAY_REFERENCE_UNVERIFIED"
    assert Decimal(result["net_paper_pnl_usd"]) < 0
    assert result["evidence_status"] == "USER_SUPPLIED_REFERENCE_NOT_VERIFIED"
    assert result["eligible_for_paper_backtest"] is False


def test_scenario_store_is_append_only_and_private(tmp_path):
    path = tmp_path / "prediction" / "scenarios.jsonl"
    store = PredictionScenarioStore(path)
    store.append({"scenario_id": "one", "mode": "PAPER_ONLY"})
    store.append({"scenario_id": "two", "mode": "PAPER_ONLY"})
    assert [item["scenario_id"] for item in store.recent(2)] == ["two", "one"]
    assert path.exists()
    assert (path.stat().st_mode & 0o777) == 0o600
