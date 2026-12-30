"""Regression tests for the RevenueMultiplier unscoped bounty-scan guard."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from core.revenue_multiplier.bugbounty_hunter import BugBountyHunter as CoreBugBountyHunter
from core.revenue_multiplier.orchestrator import RevenueMultiplierOrchestrator as CoreRevenueMultiplier
from cores.revenue_multiplier.bugbounty_hunter import BugBountyHunter as CoresBugBountyHunter
from cores.revenue_multiplier.orchestrator import RevenueMultiplierOrchestrator as CoresRevenueMultiplier


@pytest.mark.parametrize("orchestrator_cls", [CoreRevenueMultiplier, CoresRevenueMultiplier])
def test_revenue_multiplier_bounty_stage_is_blocked(orchestrator_cls) -> None:
    orchestrator = orchestrator_cls.__new__(orchestrator_cls)

    result = orchestrator._run_bounty_pipeline()

    assert result["scan_blocked"] is True
    assert result["targets"] == []
    assert result["total_findings"] == 0
    assert result["high_value_findings"] == 0
    assert result["reason"] == "verified_program_scope_required_before_active_scanning"


@pytest.mark.parametrize("hunter_cls", [CoreBugBountyHunter, CoresBugBountyHunter])
def test_bug_bounty_hunter_refuses_active_pipeline(hunter_cls) -> None:
    registry = MagicMock()
    hunter = hunter_cls(config=MagicMock(), tool_registry=registry)

    with pytest.raises(RuntimeError, match="verified program scope"):
        hunter.run_full_pipeline("example.invalid")

    assert hunter.findings == []
    assert hunter._pipeline["status"] == "blocked"
    assert hunter._pipeline["reason"] == "verified_program_scope_required_before_active_scanning"
    registry.get.assert_not_called()



@pytest.mark.parametrize("hunter_cls", [CoreBugBountyHunter, CoresBugBountyHunter])
@pytest.mark.parametrize("adapter_name", ["nuclei", "katana", "ffuf", "subfinder", "assetfinder", "gau", "sqlmap", "xsstrike"])
def test_bug_bounty_hunter_withholds_remote_adapters(hunter_cls, adapter_name) -> None:
    hunter = hunter_cls(config=MagicMock(), tool_registry=MagicMock())

    assert hunter._get_adapter(adapter_name) is None


def test_bug_bounty_hunter_keeps_offline_gitleaks_adapter_available() -> None:
    hunter = CoreBugBountyHunter(config=MagicMock(), tool_registry=MagicMock())

    adapter = hunter._get_adapter("gitleaks")

    assert adapter is not None
    assert adapter.name() == "gitleaks"
