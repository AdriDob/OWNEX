"""V6.1 Phase-2 — Execution Package tests (Lane A: EXECUTION ENGINE).

Cubre: generación del paquete, honestidad UNKNOWN, idempotencia,
persistencia tras restart, enforcement de transiciones con puertas humanas
y evidencia obligatoria para paid_verified.
"""

from __future__ import annotations

import pytest

from cores.direct_work_engine.execution_package import (
    UNKNOWN,
    ExecutionPackageStore,
    adapt_live_opportunity,
    build_all_ready,
    build_execution_package,
    build_live_package,
    build_live_packages,
    build_package,
)
from cores.direct_work_engine.workbank import WorkBank, WorkItem


def _item(**over) -> WorkItem:
    base = dict(
        id="wb-test-1",
        title="Test bounty",
        platform="opire",
        category="dev_bounty",
        reward=100.0,
        barrier_score=80.0,
        employment_type="bounty",
        eligibility_status="FULLY_ELIGIBLE",
        kind="bounty",
        compensation_type="BOUNTY_REWARD",
        status="ready_to_deliver",
        access_status="public",
        access_requirement="",
        deliverables=["submission_draft: x", "reward_verified: USD 100.00"],
        url="https://example.com/bounty/1",
        ready_to_deliver=True,
    )
    base.update(over)
    return WorkItem(**base)


# ── Generación y honestidad UNKNOWN ─────────────────────────────


def test_execution_package_refuses_unverified_workbank_item(tmp_path) -> None:
    store = ExecutionPackageStore(tmp_path / "pkg.json")

    with pytest.raises(ValueError, match="not eligible for execution packaging"):
        build_execution_package(_item(eligibility_status="UNKNOWN"), store=store)

    assert store.get("wb-test-1") is None


def test_execution_package_refuses_personal_ai_assistance_item(tmp_path) -> None:
    store = ExecutionPackageStore(tmp_path / "pkg.json")

    with pytest.raises(ValueError, match="personal assistance lane"):
        build_execution_package(_item(platform="outlier", category="ai_evaluation"), store=store)

    assert store.get("wb-test-1") is None


def test_package_contains_validation_plan_and_checklist() -> None:
    pkg = build_package(_item())
    val = pkg["opportunity_validation"]
    assert val["source_url"] == "https://example.com/bounty/1"
    assert val["reward"]["amount"] == 100.0
    assert val["reward"]["currency"] == "USD"
    assert val["reward"]["status"] == "reported"
    assert val["submission_method"]
    assert "human_approved" in pkg["human_gates"]
    assert "submitted" in pkg["human_gates"]
    assert pkg["execution_plan"]["opportunity_id"] == "wb-test-1"
    checks = pkg["evidence_checklist"]
    assert all(c["status"] == "pending" for c in checks)
    assert any("payout_evidence" in c["check"] for c in checks)


def test_unknown_fields_are_explicit_never_invented() -> None:
    pkg = build_package(
        _item(
            url="",
            reward=0.0,
            eligibility_status="UNKNOWN",
            country=None,
            remote=None,
            description="",
        )
    )
    val = pkg["opportunity_validation"]
    assert val["source_url"] == UNKNOWN
    assert val["scope"] == UNKNOWN
    assert val["reward"]["status"] == UNKNOWN
    assert val["eligibility"] == UNKNOWN
    assert val["argentina_compat"] == UNKNOWN
    assert val["difficulty"] == UNKNOWN
    assert val["payout_status"] == UNKNOWN
    # Riesgos derivados solo de señales presentes
    assert "missing_source_url" in val["risks"]
    assert "reward_unverified" in val["risks"]
    assert "eligibility_unverified" in val["risks"]
    assert "geo_unverified" in val["risks"]


def test_argentina_compat_and_access_derivation() -> None:
    pkg = build_package(_item(country="Argentina", remote=True))
    val = pkg["opportunity_validation"]
    assert val["argentina_compat"] == "reported_compatible"

    pkg2 = build_package(_item(access_status="needs_api_key", access_requirement="Configurar KEY"))
    assert pkg2["opportunity_validation"]["submission_method"].startswith("platform API")
    assert "access_not_configured" in pkg2["opportunity_validation"]["risks"]


# ── Store: idempotencia y persistencia ──────────────────────────


def test_upsert_idempotent_same_content(tmp_path) -> None:
    store = ExecutionPackageStore(tmp_path / "pkg.json")
    item = _item()
    p1 = build_execution_package(item, store=store)
    p2 = build_execution_package(item, store=store)
    assert p1["content_hash"] == p2["content_hash"]
    rec = store.get("wb-test-1")
    assert rec is not None
    # Un solo evento de creación en el historial
    events = [h["event"] for h in rec.history]
    assert events == ["execution_prepared"]


def test_restart_persistence(tmp_path) -> None:
    path = tmp_path / "pkg.json"
    store1 = ExecutionPackageStore(path)
    build_execution_package(_item(), store=store1)
    store1.transition("wb-test-1", "human_approved", actor="human")

    # "Restart": nueva instancia sobre el mismo archivo
    store2 = ExecutionPackageStore(path)
    rec = store2.get("wb-test-1")
    assert rec is not None
    assert rec.state == "human_approved"
    assert rec.package["opportunity_validation"]["platform"] == "opire"
    assert len(rec.history) == 2


def test_content_change_resets_nonterminal_state(tmp_path) -> None:
    store = ExecutionPackageStore(tmp_path / "pkg.json")
    item = _item()
    build_execution_package(item, store=store)
    store.transition("wb-test-1", "human_approved", actor="human")

    changed = _item(title="Test bounty v2", reward=250.0)
    build_execution_package(changed, store=store)
    rec = store.get("wb-test-1")
    assert rec.state == "execution_prepared"
    assert rec.history[-1]["event"] == "content_changed_reset"
    assert rec.history[-1]["from"] == "human_approved"


# ── State machine: puertas humanas y evidencia ──────────────────


def test_full_honest_chain(tmp_path) -> None:
    store = ExecutionPackageStore(tmp_path / "pkg.json")
    build_execution_package(_item(), store=store)

    # Cadena válida completa
    store.transition("wb-test-1", "human_approved", actor="human")
    store.transition("wb-test-1", "submitted", actor="human")
    store.transition("wb-test-1", "awarded", actor="system")
    store.transition("wb-test-1", "paid_verified", actor="system", evidence="tx_hash_abc amount=100 USD")
    assert store.get("wb-test-1").state == "paid_verified"

    # Terminal: nada sale de paid_verified
    with pytest.raises(ValueError):
        store.transition("wb-test-1", "submitted", actor="human")


def test_human_gates_reject_system_actor(tmp_path) -> None:
    store = ExecutionPackageStore(tmp_path / "pkg.json")
    build_execution_package(_item(), store=store)
    with pytest.raises(PermissionError):
        store.transition("wb-test-1", "human_approved", actor="system")
    store.transition("wb-test-1", "human_approved", actor="human")
    with pytest.raises(PermissionError):
        store.transition("wb-test-1", "submitted", actor="autonomous")
    # El estado no avanzó por actores no-humanos
    assert store.get("wb-test-1").state == "human_approved"


def test_invalid_transitions_rejected(tmp_path) -> None:
    store = ExecutionPackageStore(tmp_path / "pkg.json")
    build_execution_package(_item(), store=store)
    # No se puede saltar puertas humanas
    with pytest.raises(ValueError):
        store.transition("wb-test-1", "submitted", actor="human")
    with pytest.raises(ValueError):
        store.transition("wb-test-1", "paid_verified", actor="human", evidence="x")
    with pytest.raises(KeyError):
        store.transition("no-existe", "submitted", actor="human")


def test_paid_verified_requires_evidence(tmp_path) -> None:
    store = ExecutionPackageStore(tmp_path / "pkg.json")
    build_execution_package(_item(), store=store)
    store.transition("wb-test-1", "human_approved", actor="human")
    store.transition("wb-test-1", "submitted", actor="human")
    store.transition("wb-test-1", "awarded", actor="system")
    with pytest.raises(ValueError):
        store.transition("wb-test-1", "paid_verified", actor="system")
    assert store.get("wb-test-1").state == "awarded"


# ── Integración con WorkBank ────────────────────────────────────


def test_build_all_ready_only_ready_items(tmp_path) -> None:
    bank_path = tmp_path / "workbank.json"
    bank = WorkBank(bank_path)
    bank._items["ready-1"] = _item(id="ready-1", ready_to_deliver=True)
    bank._items["blocked-1"] = _item(id="blocked-1", ready_to_deliver=False, status="needs_access")
    bank._save()

    store = ExecutionPackageStore(tmp_path / "pkg.json")
    result = build_all_ready(bank=bank, store=store)
    assert result["built"] == 1
    assert store.get("ready-1") is not None
    assert store.get("blocked-1") is None

    # Segunda corrida: idempotente, nada nuevo
    result2 = build_all_ready(bank=bank, store=store)
    assert result2["built"] == 0
    assert result2["refreshed"] == 1


def test_daily_cycle_summary_includes_packages(tmp_path) -> None:
    """daily_cycle expone execution_packages en el summary (hook real)."""
    from cores.direct_work_engine.models import Opportunity

    bank = WorkBank(tmp_path / "wb.json")
    # Monkeypatch del store de paquetes para no tocar el default
    import cores.direct_work_engine.execution_package as ep

    pkg_store = ExecutionPackageStore(tmp_path / "pkg.json")
    ep._store = pkg_store

    opp = Opportunity(
        id="opp-1",
        title="Bounty de prueba",
        platform="opire",
        category="dev_bounty",
        payment=50.0,
        url="https://example.com/x",
        description="desc",
    )
    # Forzar status ready_to_deliver vía access público ya cubierto por opire
    summary = bank.daily_cycle([opp], target=1, profile=None)
    assert "execution_packages" in summary
    # El item pudo quedar needs_access u otro estado; el hook no debe romper
    assert summary["execution_packages"] is not None


# ── Live opportunities adapter (data/live_opportunities.json) ──


def _live_item(**over) -> dict:
    base = {
        "id": "makefun_test-01",
        "platform": "makefun",
        "title": "Test live bounty",
        "url": "https://make.fun/bounty/test-01",
        "description": "Spec completo.\n\n## Deliverables\n- board.json con 100 filas\n- dashboard estático\n\n## Requirements\n- Node 22",
        "reward": 500.0,
        "currency": "USD",
        "category": "dev_bounty",
        "employment_type": "bounty",
        "status": "eligibility_checked",
        "tags": ["usdc", "Node.js"],
        "raw": {
            "eligibility": {
                "argentina_compatible": "yes",
                "payment_method": "platform_supported",
                "requires_account": "yes",
                "requires_interview": "no",
                "requires_experience": "unknown",
                "requires_portfolio": "unknown",
                "requires_assessment": "unknown",
                "blockers": [],
                "evidence": "catalog:make.fun",
            }
        },
    }
    base.update(over)
    return base


def test_adapt_live_opportunity_maps_reported_fields() -> None:
    adapted = adapt_live_opportunity(_live_item())
    assert adapted["source"] == "live_opportunities"
    assert adapted["ready_to_deliver"] is True
    assert adapted["access_status"] == "needs_manual_setup"
    assert "requires_account=yes" in adapted["access_requirement"]
    assert adapted["eligibility_status"] == "argentina_compatible"
    assert adapted["argentina_compat_reported"] == "yes"
    assert adapted["payout_method"] == "platform_supported"
    assert adapted["deliverables"][0].startswith("spec:board.json")


def test_build_live_package_fills_eligibility_and_keeps_unknowns(tmp_path) -> None:
    store = ExecutionPackageStore(tmp_path / "pkg.json")
    pkg = build_live_package(_live_item(), store=store)
    val = pkg["opportunity_validation"]
    assert pkg["source"] == "live_opportunities"
    assert val["argentina_compat"] == "reported_compatible"
    assert val["eligibility"] == "argentina_compatible"
    assert val["account_credentials"]["access_status"] == "needs_manual_setup"
    assert val["payout_method_reported"] == "platform_supported"
    assert val["reported_tags"] == ["usdc", "Node.js"]
    # No reportado por la fuente → UNKNOWN
    assert val["difficulty"] == UNKNOWN
    assert val["payout_status"] == UNKNOWN
    assert val["dependencies"] == []


def test_adapt_live_opportunity_without_eligibility_stays_unknown() -> None:
    item = _live_item(raw={})
    adapted = adapt_live_opportunity(item)
    assert adapted["access_status"] == UNKNOWN
    assert adapted["eligibility_status"] == UNKNOWN
    assert adapted["argentina_compat_reported"] == ""
    assert adapted["ready_to_deliver"] is True  # status actionable

    pkg = build_package(adapted)
    val = pkg["opportunity_validation"]
    assert val["argentina_compat"] == UNKNOWN
    assert val["eligibility"] == UNKNOWN
    assert "access_unverified" in val["risks"]
    assert "geo_unverified" in val["risks"]


def test_adapt_live_opportunity_argentina_incompatible() -> None:
    item = _live_item()
    item["raw"]["eligibility"]["argentina_compatible"] = "no"
    item["raw"]["eligibility"]["blockers"] = ["no_argentina_path"]
    adapted = adapt_live_opportunity(item)
    pkg = build_package(adapted)
    val = pkg["opportunity_validation"]
    assert val["argentina_compat"] == "reported_incompatible"
    assert "reported_blocker:no_argentina_path" in val["risks"]


def test_build_live_packages_filters_reward_and_status(tmp_path) -> None:
    store = ExecutionPackageStore(tmp_path / "pkg.json")
    items = [
        _live_item(id="ok-1"),
        _live_item(id="zero-reward", reward=0.0),
        _live_item(id="dead", status="expired"),
    ]
    result = build_live_packages(items, store=store)
    assert result["built"] == 1
    assert result["skipped"] == 2
    assert store.get("ok-1") is not None
    assert store.get("zero-reward") is None
    assert store.get("dead") is None
