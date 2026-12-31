"""No-network tests for the autonomous local security research runner."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from scripts import security_research_autopilot as autopilot


def _program(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "slug": "sample-protocol",
        "project": "Sample Protocol",
        "isPaused": False,
        "inviteOnly": False,
        "maxBounty": 100000,
        "rewards": [
            {
                "severity": "high",
                "assetType": "smart_contract",
                "minReward": 5000,
                "maxReward": 25000,
                "rewardModel": "range",
            }
        ],
        "assets": [
            {
                "type": "smart_contract",
                "url": "https://github.com/sample-org/sample-contracts",
            }
        ],
    }
    payload.update(overrides)
    return payload


def _slither_result() -> SimpleNamespace:
    return SimpleNamespace(
        evidence={
            "detector": "reentrancy-eth",
            "elements": [
                {
                    "source_mapping": {
                        "filename_relative": "contracts/Vault.sol",
                        "start": 120,
                        "lines": [12, 13, 14],
                    }
                }
            ],
        },
        target="contracts/Vault.sol:Vault.withdraw",
        name="reentrancy-eth: external call before state update",
        result_type="reentrancy",
        severity="high",
        confidence=0.9,
        description="The external call is reached before the withdrawal balance is reduced.",
    )


class TestImmunefiProgramAvailability:
    def test_expired_and_future_programs_are_not_eligible(self) -> None:
        now = datetime(2026, 12, 31, tzinfo=UTC)
        active = _program(
            launchDate=(now - timedelta(days=30)).isoformat(),
            endDate=None,
        )
        expired = _program(
            slug="expired",
            launchDate=(now - timedelta(days=60)).isoformat(),
            endDate=(now - timedelta(seconds=1)).isoformat(),
        )
        future = _program(
            slug="future",
            launchDate=(now + timedelta(days=2)).isoformat(),
            endDate=None,
        )

        eligible = [
            item["slug"]
            for item in (active, expired, future)
            if autopilot._program_is_current(item, now)
        ]

        assert eligible == ["sample-protocol"]

    def test_malformed_program_dates_fail_closed(self) -> None:
        program = _program(launchDate="not-a-date", endDate=None)

        assert autopilot._program_is_current(program) is False


class TestRadarProgramRanking:
    def test_immunefi_information_url_resolves_bounty_slug(self) -> None:
        slug = autopilot._slug_from_url(
            "https://immunefi.com/bug-bounty/fluxfinance/information/"
        )

        assert slug == "fluxfinance"

    def test_radar_score_is_used_before_reward_floor(self) -> None:
        higher_floor = _program(slug="higher-floor", project="Higher floor")
        stronger_radar = _program(slug="stronger-radar", project="Stronger radar")
        radar = {
            "higher-floor": {"score": 0.2},
            "stronger-radar": {"score": 0.9},
        }

        ranked = autopilot.eligible_programs([higher_floor, stronger_radar], radar)

        assert [item["slug"] for item in ranked] == ["stronger-radar", "higher-floor"]


class TestResearchQueueFairness:
    def test_program_queue_rotates_after_last_processed_program(self) -> None:
        programs = [{"slug": "alpha"}, {"slug": "beta"}, {"slug": "gamma"}]

        rotated = autopilot._rotate_programs_after_cursor(programs, "beta")

        assert [item["slug"] for item in rotated] == ["gamma", "alpha", "beta"]

    def test_unknown_cursor_preserves_ranked_program_order(self) -> None:
        programs = [{"slug": "alpha"}, {"slug": "beta"}]

        rotated = autopilot._rotate_programs_after_cursor(programs, "missing")

        assert rotated == programs


class TestExplicitScopeSelection:
    def test_exact_github_repository_asset_is_accepted(self) -> None:
        result = autopilot._github_scope_asset(
            {"type": "smart_contract", "url": "https://github.com/sample-org/sample-contracts"}
        )

        assert result is not None
        assert result["repo_url"] == "https://github.com/sample-org/sample-contracts.git"
        assert result["scope_subpath"] == ""

    def test_tree_url_is_limited_to_declared_subdirectory(self) -> None:
        result = autopilot._github_scope_asset(
            {"type": "smart_contract", "url": "https://github.com/sample-org/sample-contracts/tree/main/contracts/vault"}
        )

        assert result is not None
        assert result["source_ref"] == "main"
        assert result["scope_subpath"] == "contracts/vault"

    def test_repository_tree_url_records_the_exact_branch_without_subpath(self) -> None:
        result = autopilot._github_scope_asset(
            {"type": "smart_contract", "url": "https://github.com/sample-org/sample-contracts/tree/develop"}
        )

        assert result is not None
        assert result["source_ref"] == "develop"
        assert result["scope_subpath"] == ""

    @pytest.mark.parametrize(
        "url",
        [
            "http://github.com/sample-org/sample-contracts",
            "https://github.com.evil.example/sample-org/sample-contracts",
            "https://user:token@github.com/sample-org/sample-contracts",
            "https://github.com:8443/sample-org/sample-contracts",
            "https://github.com/sample-org/sample-contracts/issues/1",
            "https://github.com/sample-org/sample-contracts?tab=readme",
            " https://github.com/sample-org/sample-contracts",
            "https://github.com/sample-org/%2e%2e",
            "https://github.com/sample-org/sample-contracts/tree/feature%2Fbranch/contracts",
        ],
    )
    def test_ambiguous_or_untrusted_github_urls_are_rejected(self, url: str) -> None:
        assert autopilot._github_scope_asset({"type": "smart_contract", "url": url}) is None

    def test_distinct_scoped_refs_are_not_deduplicated(self) -> None:
        program = _program(
            assets=[
                {
                    "type": "smart_contract",
                    "url": "https://github.com/sample-org/sample-contracts/tree/main/contracts",
                },
                {
                    "type": "smart_contract",
                    "url": "https://github.com/sample-org/sample-contracts/tree/develop/contracts",
                },
            ]
        )

        repositories = autopilot.explicit_in_scope_repositories(program)

        assert len(repositories) == 2
        assert {item["source_ref"] for item in repositories} == {"main", "develop"}
        assert {item["scope_subpath"] for item in repositories} == {"contracts"}

    def test_project_github_url_does_not_substitute_for_scope_asset(self) -> None:
        program = _program(
            githubUrl="https://github.com/sample-org/sample-contracts",
            assets=[{"type": "smart_contract", "url": "0x1234"}],
        )

        assert autopilot.explicit_in_scope_repositories(program) == []

    def test_fixed_reward_tiers_use_the_published_fixed_amount(self) -> None:
        program = _program(
            rewards=[
                {
                    "severity": "medium",
                    "assetType": "smart_contract",
                    "fixedReward": 2500,
                    "rewardModel": "fixed",
                    "pocRequired": True,
                }
            ]
        )

        eligible = autopilot.eligible_programs([program])

        assert len(eligible) == 1
        row = eligible[0]["reward_schedule"][0]
        assert row["min_reward_usd"] == 2500
        assert row["max_reward_usd"] == 2500
        assert row["fixed"] is True
        assert row["poc_required"] is True

    def test_job_ids_differ_by_declared_git_ref(self) -> None:
        main_id = autopilot._safe_job_id("sample", "org-repo", "contracts", "main")
        develop_id = autopilot._safe_job_id("sample", "org-repo", "contracts", "develop")

        assert main_id != develop_id

    def test_program_requires_explicit_repository_and_reward_floor(self) -> None:
        without_repo = _program(assets=[{"type": "smart_contract", "url": "0x1234"}])
        without_reward_floor = _program(
            rewards=[{"severity": "high", "minReward": None, "maxReward": 25000}]
        )
        paused = _program(isPaused=True)
        invite_only = _program(inviteOnly=True)

        eligible = autopilot.eligible_programs(
            [without_repo, without_reward_floor, paused, invite_only, _program()]
        )

        assert [item["slug"] for item in eligible] == ["sample-protocol"]
        assert eligible[0]["best_reward_floor_usd"] == 5000


class TestAiTriage:
    def test_model_triage_only_accepts_known_candidate_ids_and_never_confirms(self) -> None:
        output = json.dumps({
            "triage": [
                {
                    "finding_id": "known-id",
                    "assessment": "likely_true",
                    "root_cause": "Unchecked external call before state update.",
                    "local_poc_plan": ["Build a local malicious receiver and assert the balance delta."],
                },
                {
                    "finding_id": "invented-id",
                    "assessment": "likely_true",
                    "root_cause": "Made-up candidate.",
                },
            ]
        })

        parsed = autopilot._parse_ai_triage_output(output, ["known-id"])

        assert parsed["status"] == "completed"
        assert len(parsed["triage"]) == 1
        assert parsed["triage"][0]["finding_id"] == "known-id"
        assert parsed["triage"][0]["verification_status"] == "model_assessment_unverified"
        assert "confirmed" not in parsed["triage"][0]

    def test_invalid_model_output_is_not_promoted(self) -> None:
        parsed = autopilot._parse_ai_triage_output("not json", ["known-id"])

        assert parsed["status"] == "invalid_output"
        assert parsed["triage"] == []

    def test_null_optional_arrays_do_not_crash_parser(self) -> None:
        output = json.dumps({
            "triage": [{
                "finding_id": "known-id",
                "assessment": "needs_context",
                "attacker_preconditions": None,
                "false_positive_checks": None,
                "local_poc_plan": None,
                "required_local_fixtures": None,
                "missing_context": None,
                "known_issue_search_terms": None,
            }]
        })

        parsed = autopilot._parse_ai_triage_output(output, ["known-id"])

        assert parsed["status"] == "completed"
        assert parsed["triage"][0]["local_poc_plan"] == []
        assert parsed["triage"][0]["missing_context"] == []


class TestAiSourceReview:
    def test_source_review_chunks_stay_inside_the_declared_scope(self, tmp_path: Path) -> None:
        repo = tmp_path / "repo"
        scope = repo / "contracts" / "vault"
        scope.mkdir(parents=True)
        in_scope = scope / "Vault.sol"
        in_scope.write_text(
            "contract Vault {\n"
            "    function withdraw(uint256 amount) external {\n"
            "        balances[msg.sender] -= amount;\n"
            "        payable(msg.sender).transfer(amount);\n"
            "    }\n"
            "}\n",
            encoding="utf-8",
        )
        out_of_scope = repo / "Other.sol"
        out_of_scope.write_text("contract Other {}", encoding="utf-8")

        batches, coverage = autopilot._build_source_review_batches(
            repo,
            {"scope_subpath": "contracts/vault"},
            [in_scope, out_of_scope],
        )

        chunks = [chunk for batch in batches for chunk in batch]
        assert len(chunks) == 1
        assert chunks[0]["file"] == "contracts/vault/Vault.sol"
        assert chunks[0]["line_start"] == 1
        assert chunks[0]["line_end"] == 6
        assert "contract Vault" in chunks[0]["file_context"]
        assert "function withdraw" in chunks[0]["file_context"]
        assert coverage["source_files_seen"] == 1
        assert coverage["chunks_selected"] == 1
        assert coverage["files_truncated"] == 0

    def test_anchor_account_validation_code_gets_high_risk_review_priority(
        self,
        tmp_path: Path,
    ) -> None:
        repo = tmp_path / "repo"
        repo.mkdir()
        generic = repo / "Types.rs"
        generic.write_text(
            "pub struct Config {\n"
            "    pub version: u8,\n"
            "}\n",
            encoding="utf-8",
        )
        anchor = repo / "vault.rs"
        anchor.write_text(
            "pub fn withdraw(ctx: Context<Withdraw>, amount: u64) -> Result<()> {\n"
            "    let accounts = ctx.remaining_accounts;\n"
            "    invoke_signed(&instruction, accounts, seeds)?;\n"
            "    Ok(())\n"
            "}\n",
            encoding="utf-8",
        )

        batches, _ = autopilot._build_source_review_batches(
            repo,
            {"scope_subpath": ""},
            [generic, anchor],
        )

        first = batches[0][0]
        assert first["file"] == "vault.rs"
        assert first["risk_score"] >= 3

    def test_source_review_batches_advance_cursor_until_all_chunks_are_covered(
        self,
        tmp_path: Path,
    ) -> None:
        repo = tmp_path / "repo"
        source_root = repo / "contracts"
        source_root.mkdir(parents=True)
        source_files = []
        for index in range(13):
            path = source_root / f"Vault{index:02d}.sol"
            path.write_text(
                "contract Vault {\n"
                "    function withdraw(uint256 amount) external { amount; }\n"
                "}\n",
                encoding="utf-8",
            )
            source_files.append(path)

        first_batches, first_coverage = autopilot._build_source_review_batches(
            repo,
            {"scope_subpath": ""},
            source_files,
        )
        first_ids = {
            chunk["chunk_id"]
            for batch in first_batches
            for chunk in batch
        }
        second_batches, second_coverage = autopilot._build_source_review_batches(
            repo,
            {"scope_subpath": ""},
            source_files,
            start_offset=first_coverage["next_chunk_offset"],
        )
        second_ids = {
            chunk["chunk_id"]
            for batch in second_batches
            for chunk in batch
        }

        assert len(first_ids) == autopilot.MAX_SOURCE_REVIEW_CHUNKS
        assert first_coverage["coverage_complete"] is False
        assert first_coverage["next_chunk_offset"] == autopilot.MAX_SOURCE_REVIEW_CHUNKS
        assert len(second_ids) == 1
        assert second_coverage["coverage_complete"] is True
        assert second_coverage["next_chunk_offset"] == 0
        assert first_ids.isdisjoint(second_ids)
        assert len(first_ids | second_ids) == 13

    def test_source_review_parser_requires_known_chunk_and_valid_line_range(self) -> None:
        chunk = {
            "chunk_id": "known-chunk",
            "file": "contracts/Vault.sol",
            "line_start": 10,
            "line_end": 30,
            "source_sha256": "a" * 64,
        }
        content = json.dumps({
            "findings": [
                {
                    "chunk_id": "known-chunk",
                    "line_start": 14,
                    "line_end": 18,
                    "title": "Withdraw can bypass balance accounting",
                    "vulnerability_type": "accounting",
                    "severity": "high",
                    "confidence": 0.85,
                    "root_cause": "The transfer amount is not bounded by the caller's available balance.",
                    "attacker_preconditions": ["The caller can reach the public withdraw function."],
                    "potential_impact": "Unauthorized asset loss.",
                },
                {
                    "chunk_id": "unknown-chunk",
                    "line_start": 14,
                    "line_end": 18,
                    "title": "Invented location",
                    "root_cause": "This location was not supplied.",
                },
                {
                    "chunk_id": "known-chunk",
                    "line_start": 29,
                    "line_end": 31,
                    "title": "Out-of-range location",
                    "root_cause": "The range exceeds the provided source excerpt.",
                },
            ]
        })

        parsed = autopilot._parse_ai_source_review_output(
            content,
            [chunk],
            "sample-protocol",
            "commit-sha",
        )

        assert parsed["status"] == "completed"
        assert len(parsed["findings"]) == 1
        finding = parsed["findings"][0]
        assert finding["source"] == "ai_source_review"
        assert finding["classification"] == "hypothesis"
        assert finding["validation_status"] == "not_reproduced"
        assert finding["locations"][0]["file"] == "contracts/Vault.sol"
        assert finding["locations"][0]["lines"] == [14, 18]
        assert finding["poc_verified"] is False

    def test_independent_source_review_runs_without_static_candidates(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        repo = tmp_path / "repo"
        repo.mkdir()
        source = repo / "Vault.sol"
        source.write_text(
            "contract Vault {\n"
            "    mapping(address => uint256) public balances;\n"
            "    function withdraw(uint256 amount) external {\n"
            "        balances[msg.sender] -= amount;\n"
            "    }\n"
            "}\n",
            encoding="utf-8",
        )

        async def fake_request(prompt: str) -> dict[str, Any]:
            parsed_prompt = json.loads(prompt)
            assert parsed_prompt["task"].startswith("Perform an independent smart-contract security audit")
            assert parsed_prompt["source_chunks"]
            return {
                "status": "response_received",
                "provider": "opencode",
                "model": "test-model",
                "cost_usd": 0.0,
                "content": json.dumps({"findings": []}),
            }

        monkeypatch.setattr(autopilot, "_request_opencode_triage", fake_request)
        result = autopilot._run_ai_source_review(
            repo,
            {
                "slug": "sample-protocol",
                "title": "Sample Protocol",
                "program_url": "https://immunefi.com/bug-bounty/sample-protocol/information/",
            },
            {
                "repo_url": "https://github.com/sample-org/sample-contracts.git",
                "scope_asset_url": "https://github.com/sample-org/sample-contracts",
                "scope_subpath": "",
            },
            [source],
            "commit-sha",
        )

        assert result["status"] == "completed"
        assert result["chunks_selected"] == 1
        assert result["completed_batches"] == 1
        assert result["findings"] == []


class TestPocDraftPersistence:
    def test_only_bounded_local_foundry_tests_are_saved(self, tmp_path: Path) -> None:
        artifacts = tmp_path / "artifacts"
        artifacts.mkdir()
        findings = [
            {
                "finding_id": "a1b2c3d4e5f6a7b8",
                "assessment": "likely_true",
                "poc_test_draft": (
                    "pragma solidity ^0.8.20; "
                    "contract Vault { uint256 private value = 1; function drain() public { value = 0; } function balance() public view returns (uint256) { return value; } } "
                    "contract VaultPoCTest { function testLocalInvariant() public { Vault vault = new Vault(); vault.drain(); assert(vault.balance() == 0); } }"
                ),
            },
            {
                "finding_id": "b1b2c3d4e5f6a7b8",
                "assessment": "likely_true",
                "poc_test_draft": (
                    "pragma solidity ^0.8.20; "
                    "contract UnsafePoCTest { function testBad() public { vm.createSelectFork(\"https://rpc.invalid\"); } }"
                ),
            },
        ]
        triage = {"triage": findings}

        saved = autopilot._persist_poc_drafts(artifacts, triage, foundry_available=True)

        assert len(saved) == 1
        assert saved[0].is_file()
        assert findings[0]["poc_draft_status"] == "saved_unexecuted"
        assert findings[0]["poc_draft_sha256"]
        assert findings[1]["poc_draft_status"] == "rejected_external_or_unsafe_operation"

    def test_candidates_with_missing_context_do_not_get_exploit_drafts(self, tmp_path: Path) -> None:
        artifacts = tmp_path / "artifacts"
        artifacts.mkdir()
        triage = {
            "triage": [{
                "finding_id": "d1b2c3d4e5f6a7b8",
                "assessment": "likely_true",
                "missing_context": ["The deployed implementation address is not known."],
                "poc_test_draft": (
                    "pragma solidity ^0.8.20; "
                    "contract Vault { function withdraw() public {} } "
                    "contract PoCTest { function testLocal() public { Vault target = new Vault(); target.withdraw(); assert(address(target) != address(0)); } }"
                ),
            }]
        }

        saved = autopilot._persist_poc_drafts(artifacts, triage, foundry_available=True)

        assert saved == []
        assert triage["triage"][0]["poc_draft_status"] == "skipped_requires_missing_context"

    def test_rust_findings_never_receive_foundry_test_drafts(self, tmp_path: Path) -> None:
        artifacts = tmp_path / "artifacts"
        artifacts.mkdir()
        triage = {
            "triage": [{
                "finding_id": "e1b2c3d4e5f6a7b8",
                "assessment": "likely_true",
                "source_language": "rs",
                "poc_test_draft": (
                    "pragma solidity ^0.8.20; "
                    "contract Example { function testLocal() public { assert(address(this) != address(0)); } }"
                ),
            }]
        }

        saved = autopilot._persist_poc_drafts(artifacts, triage, foundry_available=True)

        assert saved == []
        assert triage["triage"][0]["poc_draft_status"] == "skipped_no_compatible_poc_runner"

    def test_trivial_assertions_are_not_saved_as_security_pocs(self, tmp_path: Path) -> None:
        artifacts = tmp_path / "artifacts"
        artifacts.mkdir()
        triage = {
            "triage": [{
                "finding_id": "c1b2c3d4e5f6a7b8",
                "assessment": "likely_true",
                "poc_test_draft": (
                    "pragma solidity ^0.8.20; "
                    "contract EmptyPoCTest { function testNoop() public pure { assert(true); } }"
                ),
            }]
        }

        saved = autopilot._persist_poc_drafts(artifacts, triage, foundry_available=True)

        assert saved == []
        assert triage["triage"][0]["poc_draft_status"] == "rejected_invalid_or_non_demonstrative_test"

    def test_non_foundry_projects_never_get_solidity_test_drafts(self, tmp_path: Path) -> None:
        artifacts = tmp_path / "artifacts"
        artifacts.mkdir()
        triage = {"triage": [{"finding_id": "a1b2c3d4", "assessment": "likely_true", "poc_test_draft": "pragma solidity ^0.8.20;"}]}

        saved = autopilot._persist_poc_drafts(artifacts, triage, foundry_available=False)

        assert saved == []
        assert triage["triage"][0]["poc_draft_status"] == "skipped_non_foundry_project"


class TestSourceBoundary:
    def test_source_discovery_skips_vendor_build_output_and_symlinks(self, tmp_path: Path) -> None:
        (tmp_path / "contracts").mkdir()
        (tmp_path / "vendor").mkdir()
        (tmp_path / "out").mkdir()
        (tmp_path / "contracts" / "Vault.sol").write_text("contract Vault {}", encoding="utf-8")
        (tmp_path / "vendor" / "Dependency.sol").write_text("contract Dependency {}", encoding="utf-8")
        (tmp_path / "out" / "Generated.sol").write_text("contract Generated {}", encoding="utf-8")
        external = tmp_path.parent / "external.sol"
        external.write_text("contract External {}", encoding="utf-8")
        try:
            (tmp_path / "contracts" / "External.sol").symlink_to(external)
        except OSError:
            pytest.skip("Symlinks are unavailable in this test environment")

        paths = autopilot._source_files(tmp_path)

        assert [path.relative_to(tmp_path).as_posix() for path in paths] == ["contracts/Vault.sol"]

    def test_source_discovery_includes_solidity_and_rust_anchor_files(self, tmp_path: Path) -> None:
        (tmp_path / "contracts").mkdir()
        (tmp_path / "programs" / "vault" / "src").mkdir(parents=True)
        (tmp_path / "contracts" / "Vault.sol").write_text(
            "contract Vault {}",
            encoding="utf-8",
        )
        rust_file = tmp_path / "programs" / "vault" / "src" / "lib.rs"
        rust_file.write_text(
            "use anchor_lang::prelude::*;\n"
            "pub fn withdraw(ctx: Context<Withdraw>, amount: u64) -> Result<()> {\n"
            "    Ok(())\n"
            "}\n",
            encoding="utf-8",
        )

        paths = autopilot._source_files(tmp_path)

        assert {path.suffix for path in paths} == {".sol", ".rs"}
        assert rust_file in paths

    def test_slither_is_not_required_for_rust_only_programs(self, tmp_path: Path) -> None:
        rust_file = tmp_path / "lib.rs"
        rust_file.write_text("pub fn process() {}", encoding="utf-8")

        findings, errors = autopilot._run_slither(tmp_path, [rust_file])

        assert findings == []
        assert errors == []

    def test_scope_subdirectory_cannot_escape_cloned_repository(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match="escaped"):
            autopilot._source_files(tmp_path, "../outside")


class TestPocSelfRepair:
    def test_repair_model_response_is_bound_to_the_same_finding(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        finding_id = "a1b2c3d4e5f6a7b8"
        corrected = (
            "pragma solidity ^0.8.20; "
            "contract PoCTest { function testInvariant() public pure { assert(uint256(3) > 2); } }"
        )

        async def fake_request(prompt: str) -> dict[str, Any]:
            assert finding_id in prompt
            return {
                "status": "response_received",
                "provider": "opencode",
                "model": "deepseek-v4-flash-free",
                "cost_usd": 0.0,
                "content": json.dumps({
                    "finding_id": finding_id,
                    "assessment": "likely_true",
                    "explanation": "The assertion now checks the stated invariant.",
                    "poc_test_draft": corrected,
                }),
            }

        monkeypatch.setattr(autopilot, "_request_opencode_triage", fake_request)
        finding = {
            "id": finding_id,
            "title": "Potential invariant violation",
            "description": "A state invariant may be violated.",
            "severity": "high",
            "locations": [],
            "poc_test_draft": "old failing test",
        }
        program = {
            "title": "Sample Protocol",
            "program_url": "https://immunefi.com/bug-bounty/sample-protocol/information/",
        }
        scope = {
            "repo_url": "https://github.com/sample-org/sample-contracts.git",
            "scope_asset_url": "https://github.com/sample-org/sample-contracts",
            "scope_subpath": "",
        }

        result = autopilot._repair_failed_poc(
            tmp_path,
            program,
            scope,
            finding,
            "CompilerError: expected uint256.",
            attempt=1,
        )

        assert result["status"] == "completed"
        assert result["assessment"] == "likely_true"
        assert result["poc_test_draft"] == corrected
        assert result["verification_status"] == "model_repair_unverified"

    def test_repair_can_quarantine_a_false_positive(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        finding_id = "a1b2c3d4e5f6a7b8"

        async def fake_request(_prompt: str) -> dict[str, Any]:
            return {
                "status": "response_received",
                "content": json.dumps({
                    "finding_id": finding_id,
                    "assessment": "likely_false",
                    "explanation": "The state update is protected by an earlier guard.",
                    "poc_test_draft": "",
                }),
            }

        monkeypatch.setattr(autopilot, "_request_opencode_triage", fake_request)
        result = autopilot._repair_failed_poc(
            tmp_path,
            {"program_url": "https://immunefi.com/bug-bounty/sample-protocol/information/"},
            {
                "scope_asset_url": "https://github.com/sample-org/sample-contracts",
                "repo_url": "https://github.com/sample-org/sample-contracts.git",
                "scope_subpath": "",
            },
            {
                "id": finding_id,
                "title": "Static candidate",
                "description": "Potential issue",
                "severity": "medium",
                "locations": [],
            },
            "Foundry failed: assertion did not match.",
            attempt=1,
        )

        assert result["status"] == "completed"
        assert result["assessment"] == "likely_false"
        assert result["poc_test_draft"] == ""


class TestFoundryDockerInvocation:
    def test_foundry_command_uses_shell_entrypoint_without_interpolation(self) -> None:
        from scripts.security_research_autopilot import _foundry_test_command

        relative_path = "tests/ownex_generated/test ; $(touch /tmp/pwned).t.sol"
        command = _foundry_test_command(relative_path)

        assert command[0] == 'exec "$@"'
        assert command[1] == "ownex-poc"
        assert command[2] == "env"
        assert command[5] == "forge"
        assert command[6] == "test"
        assert command[-2] == relative_path
        assert "--offline" in command
        assert command[-1] == "-vvv"


class TestFoundryPocExecution:
    def test_foundry_runner_records_pass_only_from_isolated_executor(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        repo = tmp_path / "repository"
        repo.mkdir()
        (repo / "foundry.toml").write_text('[profile.default]\ntest = "tests"\n', encoding="utf-8")
        artifacts = tmp_path / "artifacts"
        draft_dir = artifacts / "poc_drafts"
        draft_dir.mkdir(parents=True)
        draft = (
            "pragma solidity ^0.8.20; "
            "contract Vault { uint256 private value = 1; function drain() public { value = 0; } function balance() public view returns (uint256) { return value; } } "
            "contract PoCTest { function testLocalInvariant() public { Vault vault = new Vault(); vault.drain(); assert(vault.balance() == 0); } }"
        )
        draft_path = draft_dir / "a1b2c3d4e5f6a7b8.t.sol"
        draft_path.write_text(draft, encoding="utf-8")
        finding = {
            "finding_id": "a1b2c3d4e5f6a7b8",
            "poc_draft_path": "poc_drafts/a1b2c3d4e5f6a7b8.t.sol",
            "poc_draft_sha256": hashlib.sha256(draft_path.read_bytes()).hexdigest(),
        }

        async def fake_execute(_project: Path, _test_path: str, timeout: int = 240) -> dict[str, Any]:
            return {
                "success": True,
                "exit_code": 0,
                "output": "[PASS] testLocalInvariant()\nSuite result: ok. 1 passed; 0 failed",
                "sandbox": {"network": "none", "host_fallback": False},
            }

        monkeypatch.setattr(autopilot, "_execute_foundry_test", fake_execute)
        result = autopilot._run_foundry_poc_tests(
            repo,
            {"scope_subpath": ""},
            artifacts,
            {"triage": [finding]},
        )

        assert result["status"] == "poc_tests_passed_unverified"
        assert finding["poc_execution_status"] == "passed_unverified"
        generated = repo / "tests" / "ownex_generated" / "OwnexCandidate_a1b2c3d4e5f6a7b8.t.sol"
        assert generated.read_text(encoding="utf-8") == "// OWNEX_GENERATED_TEST - isolated local PoC draft\n" + draft + "\n"

    def test_generated_test_directory_symlink_cannot_escape_repository(
        self,
        tmp_path: Path,
    ) -> None:
        repo = tmp_path / "repository"
        test_dir = repo / "tests"
        test_dir.mkdir(parents=True)
        (repo / "foundry.toml").write_text('[profile.default]\ntest = "tests"\n', encoding="utf-8")
        outside = tmp_path / "outside"
        outside.mkdir()
        (test_dir / "ownex_generated").symlink_to(outside, target_is_directory=True)

        artifacts = tmp_path / "artifacts"
        draft_dir = artifacts / "poc_drafts"
        draft_dir.mkdir(parents=True)
        draft = (
            "pragma solidity ^0.8.20; "
            "contract Target { function update(uint256 value) public {} } "
            "contract PoCTest { function testLocal() public { Target target = new Target(); target.update(1); assert(address(target) != address(0)); } }"
        )
        draft_path = draft_dir / "a1b2c3d4e5f6a7b8.t.sol"
        draft_path.write_text(draft, encoding="utf-8")
        finding = {
            "finding_id": "a1b2c3d4e5f6a7b8",
            "poc_draft_path": "poc_drafts/a1b2c3d4e5f6a7b8.t.sol",
            "poc_draft_sha256": hashlib.sha256(draft_path.read_bytes()).hexdigest(),
        }

        result = autopilot._run_foundry_poc_tests(
            repo,
            {"scope_subpath": ""},
            artifacts,
            {"triage": [finding]},
        )

        assert result["status"] == "no_test_executed"
        assert finding["poc_execution_status"] == "blocked_generated_directory_symlink"
        assert list(outside.iterdir()) == []

    def test_foundry_ffi_configuration_is_blocked(self, tmp_path: Path) -> None:
        (tmp_path / "foundry.toml").write_text('[profile.default]\nffi = true\n', encoding="utf-8")

        test_dir, error = autopilot._foundry_test_directory(tmp_path)

        assert test_dir is None
        assert "FFI" in (error or "")


class TestManualReportDraft:
    def test_report_contains_reproducible_evidence_and_keeps_deployment_claim_unverified(
        self,
        tmp_path: Path,
    ) -> None:
        repo = tmp_path / "repository"
        test_file = repo / "test" / "ownex_generated" / "OwnexCandidate_a1b2c3d4e5f6a7b8.t.sol"
        test_file.parent.mkdir(parents=True)
        test_file.write_text(
            "// OWNEX_GENERATED_TEST\npragma solidity ^0.8.20; "
            "contract PoCTest { function testExploit() public { assert(uint256(2) > 1); } }",
            encoding="utf-8",
        )
        report = autopilot._render_report_draft(
            {
                "title": "Sample Protocol",
                "program_url": "https://immunefi.com/bug-bounty/sample-protocol/information/",
                "reward_schedule": [{"severity": "high", "min_reward_usd": 5000, "max_reward_usd": 25000}],
            },
            {
                "scope_asset_url": "https://github.com/sample-org/sample-contracts",
                "repo_url": "https://github.com/sample-org/sample-contracts.git",
                "scope_subpath": "",
            },
            "a" * 40,
            {
                "id": "a1b2c3d4e5f6a7b8",
                "title": "Potential unauthorized withdrawal",
                "source": "slither",
                "detector": "reentrancy-eth",
                "vulnerability_type": "reentrancy",
                "severity": "high",
                "confidence": 0.9,
                "locations": [{"file": "src/Vault.sol", "lines": [20, 21]}],
            },
            {
                "assessment": "likely_true",
                "root_cause": "External interaction precedes state update.",
                "attacker_preconditions": ["Attacker can call withdraw."],
                "potential_impact": "Potential repeated withdrawal.",
                "false_positive_checks": ["Check reentrancy guards."],
                "known_issue_search_terms": ["reentrancy"],
            },
            {
                "success": True,
                "test_path": "test/ownex_generated/OwnexCandidate_a1b2c3d4e5f6a7b8.t.sol",
                "test_sha256": "b" * 64,
                "output": "[PASS] testExploit()\nSuite result: ok. 1 passed; 0 failed",
            },
            repo,
        )

        assert "LOCAL_POC_PASSED_UNVERIFIED" in report
        assert "Explicit in-scope asset:" in report
        assert "Analyzed commit:" in report
        assert "forge test --offline --match-path" in report
        assert "LOCAL POC" in report or "local test" in report.lower()
        assert "does not prove that the same behavior exists in deployed program state" in report
        assert "[PASS] testExploit()" in report
        assert "pragma solidity" in report
        assert "OWNEX did not submit this report." in report

    def test_report_without_passing_poc_is_not_submission_ready(self, tmp_path: Path) -> None:
        repo = tmp_path / "repository"
        repo.mkdir()
        report = autopilot._render_report_draft(
            {"title": "Sample", "program_url": "https://example.invalid", "reward_schedule": []},
            {"scope_asset_url": "scope", "repo_url": "repo", "scope_subpath": ""},
            "c" * 40,
            {"id": "x", "title": "Candidate", "locations": []},
            None,
            {"success": False, "output": "Assertion failed"},
            repo,
        )

        assert "NOT_READY_FOR_SUBMISSION" in report
        assert "This report is not ready for submission." in report


class TestFindingEvidenceAndReadiness:
    def test_static_analyzer_result_is_only_a_hypothesis(self, tmp_path: Path) -> None:
        finding = autopilot._result_to_finding(
            _slither_result(),
            tmp_path,
            "sample-protocol",
            "a" * 40,
        )

        assert finding["classification"] == "hypothesis"
        assert finding["validation_status"] == "not_reproduced"
        assert finding["submission_status"] == "not_ready"
        assert finding["poc_verified"] is False
        assert finding["locations"][0]["file"] == "contracts/Vault.sol"

    def test_submission_readiness_requires_verified_local_poc_scope_and_impact(self, tmp_path: Path) -> None:
        evidence_dir = tmp_path / "evidence"
        evidence_dir.mkdir()
        (evidence_dir / "reproduction.txt").write_text("local PoC passed", encoding="utf-8")
        valid = {
            "classification": "confirmed",
            "validation_status": "reproduced_locally",
            "poc_verified": True,
            "poc_artifact": "reproduction.txt",
            "impact_demonstrated": True,
            "scope_verified": True,
        }

        assert autopilot.finding_ready_for_manual_submission(valid, evidence_dir) is True
        assert autopilot.finding_ready_for_manual_submission(
            {**valid, "poc_artifact": "../outside.txt"}, evidence_dir
        ) is False
        assert autopilot.finding_ready_for_manual_submission(
            {**valid, "impact_demonstrated": False}, evidence_dir
        ) is False
        assert autopilot.finding_ready_for_manual_submission(
            {**valid, "validation_status": "not_reproduced"}, evidence_dir
        ) is False

    def test_malformed_persisted_jobs_are_ignored(self, tmp_path: Path) -> None:
        state_path = tmp_path / "STATE.json"
        state_path.write_text(
            json.dumps({
                "jobs": {
                    "valid": {"id": "valid", "status": "queued"},
                    "invalid_null": None,
                    "invalid_string": "not a job object",
                }
            }),
            encoding="utf-8",
        )

        state = autopilot._load_state(state_path)

        assert list(state["jobs"]) == ["valid"]
        assert state["jobs"]["valid"]["status"] == "queued"


    def test_legacy_detached_agent_jobs_are_quarantined(self, tmp_path: Path) -> None:
        state_path = tmp_path / "STATE.json"
        state_path.write_text(
            json.dumps({"jobs": [{"id": "old-job", "status": "building", "pid": 12345}]}),
            encoding="utf-8",
        )

        state = autopilot._load_state(state_path)

        assert state["jobs"]["old-job"]["status"] == "legacy_agent_job_quarantined"
        assert "not resumed" in state["jobs"]["old-job"]["note"]


def test_slither_analysis_uses_the_scoped_repository_as_compiler_context(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from cores.tools.slither import SlitherTool

    source = tmp_path / "contracts" / "Vault.sol"
    source.parent.mkdir(parents=True)
    source.write_text("contract Vault {}", encoding="utf-8")
    calls: list[dict[str, Any]] = []

    tool = SlitherTool()
    monkeypatch.setattr(tool, "is_available", lambda: True)

    def fake_run(args: list[str], timeout: int = 120, input_data: str | None = None, cwd: str | None = None):
        calls.append({"args": args, "timeout": timeout, "cwd": cwd})
        return SimpleNamespace(success=True, stdout='{"success":true,"results":{"detectors":[]}}')

    monkeypatch.setattr(tool, "run", fake_run)
    result = tool.scan_source(source, cwd=tmp_path)

    assert result == []
    assert tool.last_error is None
    assert calls[0]["cwd"] == str(tmp_path)
    assert str(source) in calls[0]["args"]


def test_slither_compiler_failure_is_not_reported_as_a_clean_scan(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from cores.tools.slither import SlitherTool

    source = tmp_path / "Broken.sol"
    source.write_text("contract Broken {}", encoding="utf-8")
    tool = SlitherTool()
    monkeypatch.setattr(tool, "is_available", lambda: True)
    monkeypatch.setattr(
        tool,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(
            success=False,
            stdout="",
            error="solc compiler exited with code 1",
        ),
    )

    assert tool.scan_source(source) == []
    assert tool.last_error == "solc compiler exited with code 1"


def test_research_job_persists_snapshot_analysis_and_handoff_without_promoting_hypotheses(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_clone(_url: str, destination: Path, _source_ref: str = "") -> str:
        contracts = destination / "contracts"
        contracts.mkdir(parents=True)
        (contracts / "Vault.sol").write_text("contract Vault {}", encoding="utf-8")
        return "b" * 40

    monkeypatch.setattr(autopilot, "_clone_scoped_repository", fake_clone)
    monkeypatch.setattr(autopilot, "_run_slither", lambda _root, _files: ([_slither_result()], []))
    # Keep this persistence/handoff test fully offline. Provider availability and
    # source-review retries have dedicated tests; this test verifies artifact flow.
    monkeypatch.setattr(
        autopilot,
        "_run_ai_source_review",
        lambda *_args, **_kwargs: {
            "status": "completed",
            "provider": "opencode",
            "model": "oc/nemotron-3.5-lightning-free",
            "candidate_chunks": 1,
            "chunks_selected": 1,
            "chunks_omitted": 0,
            "chunks_remaining": 0,
            "start_offset": 0,
            "next_chunk_offset": 0,
            "coverage_complete": True,
            "selected_chunk_ids": ["offline-test-chunk"],
            "files_truncated": 0,
            "source_files_seen": 1,
            "findings": [],
            "calls": [{"status": "mocked_offline"}],
            "completed_at": "2026-12-31T00:00:00+00:00",
        },
    )
    monkeypatch.setattr(
        autopilot,
        "_run_ai_triage",
        lambda _root, _program, _asset, findings: {
            "status": "completed",
            "provider": "opencode",
            "model": "deepseek-v4-flash-free",
            "cost_usd": 0.0,
            "triage": [
                {
                    "finding_id": findings[0]["id"],
                    "assessment": "likely_true",
                    "root_cause": "Potential external call before state update.",
                    "attacker_preconditions": ["Attacker can invoke withdraw."],
                    "false_positive_checks": ["Check all reentrancy guards."],
                    "potential_impact": "Potential unauthorized repeated withdrawal.",
                    "local_poc_plan": ["Use a local malicious receiver contract."],
                    "required_local_fixtures": ["Vault", "MaliciousReceiver"],
                    "missing_context": [],
                    "known_issue_search_terms": ["reentrancy"],
                    "verification_status": "model_assessment_unverified",
                }
            ],
        },
    )

    program = {
        "slug": "sample-protocol",
        "title": "Sample Protocol",
        "program_url": "https://immunefi.com/bug-bounty/sample-protocol/information/",
        "program_snapshot": {"slug": "sample-protocol", "project": "Sample Protocol"},
        "reward_schedule": [{"severity": "high", "min_reward_usd": 5000}],
    }
    repo_asset = {
        "repo_url": "https://github.com/sample-org/sample-contracts.git",
        "repo_name": "sample-org-sample-contracts",
        "scope_subpath": "",
        "scope_asset_url": "https://github.com/sample-org/sample-contracts",
        "scope_asset_type": "smart_contract",
    }

    job = autopilot._save_job(tmp_path, "sample-job", program, repo_asset)

    job_dir = tmp_path / "jobs" / "sample-job"
    findings = json.loads((job_dir / "artifacts" / "findings.json").read_text(encoding="utf-8"))
    persisted_state = json.loads((job_dir / "artifacts" / "job.json").read_text(encoding="utf-8"))

    assert job["status"] == "needs_local_poc"
    assert job["finding_count"] == 1
    assert persisted_state["commit"] == "b" * 40
    assert findings[0]["classification"] == "hypothesis"
    assert findings[0]["poc_verified"] is False
    source_review = json.loads((job_dir / "artifacts" / "source_review.json").read_text(encoding="utf-8"))
    assert source_review["calls"][0]["status"] == "mocked_offline"
    assert source_review["coverage_complete"] is True
    ai_triage = json.loads((job_dir / "artifacts" / "ai_triage.json").read_text(encoding="utf-8"))
    assert ai_triage["status"] == "completed"
    assert ai_triage["triage"][0]["verification_status"] == "model_assessment_unverified"
    assert ai_triage["triage"][0]["poc_draft_status"] == "skipped_non_foundry_project"
    assert (job_dir / "FINDINGS.md").is_file()
    assert (job_dir / "SUBMISSION_NOTES.md").is_file()
    source_manifest = json.loads((job_dir / "artifacts" / "source_manifest.json").read_text(encoding="utf-8"))
    source_file = job_dir / "repository" / "contracts" / "Vault.sol"
    assert source_manifest["files"][0]["sha256"] == hashlib.sha256(source_file.read_bytes()).hexdigest()
    checksums = (job_dir / "artifacts" / "SHA256SUMS").read_text(encoding="utf-8")
    assert "FINDINGS.md" in checksums
    assert "source_manifest.json" in checksums
    assert "ai_triage.json" in checksums
    report = (job_dir / "FINDINGS.md").read_text(encoding="utf-8")
    assert "NOT_READY_FOR_MANUAL_SUBMISSION" in report
    assert "AI source triage (unverified)" in report
    assert "hypotheses, not confirmed vulnerabilities" in report
