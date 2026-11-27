"""Tests for EconomicEvent store + persistence unification."""

from __future__ import annotations

import json

import pytest

from cores.economy import events as ev


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("OWNEX_DATA_DIR", str(tmp_path))
    ev._events.clear()
    ev._loaded = False
    yield
    ev._events.clear()
    ev._loaded = False


class TestEconomicEvents:
    def test_record_and_read(self):
        e = ev.record_event("PAYMENT_CONFIRMED", "income", "trail_1",
                            payload={"amount": 50.0}, evidence={"hash": "0xabc"})
        assert e.status == "recorded"
        assert e.schema_version == "1.0"
        found = ev.get_events(event_type="PAYMENT_CONFIRMED")
        assert len(found) == 1 and found[0].id == e.id

    def test_persistence_roundtrip(self):
        ev.record_event("CAPITAL_AVAILABLE", "orchestrator", payload={"amount": 100})
        ev._events.clear()
        ev._loaded = False
        found = ev.get_events(event_type="CAPITAL_AVAILABLE")
        assert len(found) == 1
        assert found[0].payload["amount"] == 100

    def test_unregistered_type_flagged(self):
        e = ev.record_event("CUSTOM_ADHOC", "test")
        assert e.status == "unregistered"

    def test_write_failure_rolls_back(self, monkeypatch):
        def boom(*a, **k):
            raise OSError("disk full")
        monkeypatch.setattr(ev.os, "replace", boom)
        with pytest.raises(ev.EventPersistenceError):
            ev.record_event("PAYMENT_CONFIRMED", "income")
        assert ev.get_events() == []

    def test_filters(self):
        ev.record_event("REWARD_DISCOVERED", "income", "r1")
        ev.record_event("REWARD_DISCOVERED", "income", "r2")
        ev.record_event("POSITION_UPDATED", "investment", "r1")
        assert len(ev.get_events(event_type="REWARD_DISCOVERED")) == 2
        assert len(ev.get_events(entity_id="r1")) == 2
        assert len(ev.get_events(source_engine="investment")) == 1

    def test_convenience_wrappers(self):
        ev.emit_payment_confirmed("t1", 25.0, "USD", {"tx": "0x1"})
        ev.emit_capital_available(25.0, "USD", {"src": "orch"})
        types = {e.event_type for e in ev.get_events()}
        assert {"PAYMENT_CONFIRMED", "CAPITAL_AVAILABLE"} <= types


class TestInvestmentPersistence:
    def test_manager_uses_ownex_data_dir(self, tmp_path, monkeypatch):
        monkeypatch.setenv("OWNEX_DATA_DIR", str(tmp_path))
        from core.investment._paths import data_dir
        assert data_dir() == tmp_path / "investment"

    def test_legacy_fallback_without_env(self, monkeypatch):
        monkeypatch.delenv("OWNEX_DATA_DIR", raising=False)
        from core.investment._paths import data_dir
        assert data_dir().name == "investment"
        assert ".orion" in str(data_dir())

    def test_migration_copies_legacy(self, tmp_path, monkeypatch):
        legacy = tmp_path / "legacy_orion"
        (legacy / "investment").mkdir(parents=True)
        (legacy / "investment" / "manager_state.json").write_text(json.dumps({"active_strategies": {"s1": {}}}))
        monkeypatch.setattr("core.investment._paths._legacy_dir", lambda: legacy / "investment")
        monkeypatch.setenv("OWNEX_DATA_DIR", str(tmp_path / "ownex"))
        from core.investment._paths import data_dir
        new = data_dir()
        assert (new / "manager_state.json").exists()
        # Second call must not fail even though legacy still exists.
        assert data_dir() == new
