"""StrategySpec draft tests: TSMOM Binance Spot long/flat (declarative artifact only)."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from core.quant.contracts import StrategyFamily, StrategySpec
from core.quant.strategy_catalog import (
    StrategyCatalogError,
    StrategySpecDraft,
    list_strategy_spec_drafts,
    load_strategy_spec_draft,
    strategy_spec_hash,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
DRAFT_PATH = REPO_ROOT / "config" / "income_lab_strategies" / "tsmom-binance-spot-long-flat.v0.1.0.json"
GATE_CONFIG_PATH = REPO_ROOT / "config" / "income_lab_gates.json"
EXTERNAL_COMMIT = "0338f66b88e6244a773ae98d2e17332cb0e8c92e"


def _draft() -> StrategySpecDraft:
    return load_strategy_spec_draft(DRAFT_PATH)


def _raw_draft() -> dict[str, Any]:
    return json.loads(DRAFT_PATH.read_text(encoding="utf-8"))


def test_tsmom_draft_satisfies_strategy_spec_contract() -> None:
    draft = _draft()
    spec = draft.spec
    assert isinstance(spec, StrategySpec)
    assert spec.validation_errors() == []
    assert spec.strategy_id == "tsmom-binance-spot-long-flat"
    assert spec.version == "0.1.0"
    assert spec.family == StrategyFamily.TREND.value
    assert spec.created_by.strip()


def test_tsmom_is_spot_long_flat_without_short_leverage_or_margin() -> None:
    scope = _draft().spec.market_scope
    assert scope["venue"] == "binance_spot"
    assert scope["instrument_type"] == "spot"
    assert scope["side"] == "long_flat"
    assert scope["timeframe"] == "1d"
    assert scope["leverage"] == "none"
    assert scope["shorting"] == "not_allowed"

    rules = _draft().spec.entry_exit_rules
    assert rules["max_gross_exposure"] == 1.0
    assert rules["leverage"] == "none"
    assert rules["shorting"] == "not_allowed"
    assert rules["flat_exit"] == "trailing_return_365d <= 0"
    assert "NOT adopted" in rules["sizing_note"]


def test_tsmom_provenance_pins_source_and_declares_itself_a_variant() -> None:
    provenance = _draft().spec.source_provenance
    assert provenance["external_repo"] == "https://github.com/Carm1ne6/quant-strategies"
    assert provenance["external_commit"] == EXTERNAL_COMMIT
    assert provenance["external_path"] == "strategies/aqr-tsmom/SKILL.md"
    assert provenance["variant"] == "binance_spot_long_flat"
    assert provenance["variant_is_not_original"] is True
    deviations = " ".join(provenance["deviations_from_source"])
    assert "short leg removed" in deviations
    assert "Crypto spot USDT pairs" in deviations
    assert "Vol-target sizing is not adopted" in deviations


def test_tsmom_draft_is_not_ready_for_experiment() -> None:
    draft = _draft()
    assert draft.status == "PROPOSED_NOT_READY_FOR_EXPERIMENT"
    assert draft.ready_for_experiment() is False
    blockers = " ".join(draft.blockers)
    assert "dataset" in blockers
    assert "cost model" in blockers
    assert "fill model" in blockers
    assert draft.pending_human_decisions


def test_risk_profile_matches_gate_config_for_trend() -> None:
    spec = _draft().spec
    gate_config = json.loads(GATE_CONFIG_PATH.read_text(encoding="utf-8"))
    assert spec.risk_profile_id == "directional_liquid"
    assert spec.risk_profile_id in gate_config["profiles"]
    assert gate_config["families"][spec.family] == spec.risk_profile_id
    assert spec.cost_model_id == "pending:binance-spot-cost-model-v0"
    assert gate_config["profiles"][spec.risk_profile_id]["periods_per_year"] == 365


def test_execution_adapter_is_backtest_only_and_never_live() -> None:
    adapter = _draft().spec.execution_adapter
    assert adapter["adapter"] == "quant_research_adapter"
    assert adapter["requested_mode"] == "backtest"
    assert adapter["paper_trading"] is False
    assert adapter["live_order"] is False
    assert adapter["status"] == "PENDING_F3_ADAPTER_INTEGRATION"


def test_spec_hash_is_deterministic_and_version_sensitive() -> None:
    spec = _draft().spec
    first = strategy_spec_hash(spec)
    assert first.startswith("sha256:")
    assert first == strategy_spec_hash(_draft().spec)

    bumped = replace(spec, version="0.1.1")
    assert strategy_spec_hash(bumped) != first

    changed_rules = replace(spec, entry_exit_rules={**spec.entry_exit_rules, "rebalance_frequency": "daily"})
    assert strategy_spec_hash(changed_rules) != first


def test_catalog_lists_the_tsmom_draft() -> None:
    drafts = list_strategy_spec_drafts()
    assert [draft.spec.strategy_id for draft in drafts] == ["tsmom-binance-spot-long-flat"]
    assert drafts[0].source_file == DRAFT_PATH.name
    assert list_strategy_spec_drafts(REPO_ROOT / "config" / "does-not-exist") == []


@pytest.mark.parametrize(
    ("mutate", "match"),
    [
        (lambda data: data.update(artifact_type="other"), "artifact_type"),
        (lambda data: data.pop("status"), "status"),
        (lambda data: data["strategy"].pop("hypothesis"), "keys mismatch"),
        (lambda data: data["strategy"].update(extra="x"), "keys mismatch"),
        (lambda data: data["strategy"].update(family="UNKNOWN"), "family"),
        (lambda data: data["strategy"].update(strategy_id=""), "strategy_id"),
        (lambda data: data.update(blockers="not-a-list"), "blockers"),
    ],
)
def test_invalid_drafts_are_rejected(tmp_path: Path, mutate: Any, match: str) -> None:
    data = _raw_draft()
    mutate(data)
    bad_path = tmp_path / "draft.json"
    bad_path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(StrategyCatalogError, match=match):
        load_strategy_spec_draft(bad_path)


def test_missing_or_corrupt_file_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(StrategyCatalogError):
        load_strategy_spec_draft(tmp_path / "absent.json")
    broken = tmp_path / "broken.json"
    broken.write_text("{not json", encoding="utf-8")
    with pytest.raises(StrategyCatalogError):
        load_strategy_spec_draft(broken)
