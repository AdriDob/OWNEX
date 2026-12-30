"""Tests for the ContradictionTestRunner (SELF-5).

Coverage:
  - strategy mapping + execution per test_type (anonymous, cache_buster,
    nonexistent_id, invalid_url, header_override, pagination_depth,
    baseline_confirmation)
  - interpretation: status-code expectations, change-based expectations,
    inconclusive when neither expectation matches
  - alt-auth tests (cross_user, lower_role) skip when no alternate auth
  - unknown test_type skips; runner never raises on replayer errors
  - loop engine integration: refutation downgrades confirmed -> inconclusive
  - learning record persists contradiction outcomes (separate JSONL)
"""

from __future__ import annotations

from cores.validation.challenger import ContradictionTest, EnrichedVerdictData, HypothesisChallenger
from cores.validation.contradiction_runner import ContradictionResult, ContradictionTestRunner
from cores.validation.replayer import AuthContext, ComparisonResult, RequestSpec, ResponseRecord


class FakeReplayer:
    """Deterministic replayer: canned baseline/probe responses."""

    def __init__(self, baseline_status=200, probe_status=200, probe_body="ok", baseline_body="ok"):
        self._baseline_status = baseline_status
        self._probe_status = probe_status
        self._baseline_body = baseline_body
        self._probe_body = probe_body
        self.calls: list[tuple[RequestSpec, AuthContext]] = []

    def execute(self, request_spec, auth):
        self.calls.append((request_spec, auth))
        if len(self.calls) == 1:
            return ResponseRecord(
                status_code=self._baseline_status,
                headers={},
                body=self._baseline_body,
                body_hash=f"h{self._baseline_body}",
                elapsed_ms=1,
            )
        return ResponseRecord(
            status_code=self._probe_status,
            headers={},
            body=self._probe_body,
            body_hash=f"h{self._probe_body}",
            elapsed_ms=1,
        )


def _spec(url="https://api.example.com/users/1", method="GET", params=None, headers=None) -> RequestSpec:
    return RequestSpec(url=url, method=method, params=params or {}, headers=headers or {})


def _auth(label="probe") -> AuthContext:
    return AuthContext(token="tok", label=label)


def _test(test_type, info_gain="muy alta", if_vuln="401/403", if_not="200") -> ContradictionTest:
    return ContradictionTest(
        test_type=test_type,
        description="d",
        expected_if_vulnerable=if_vuln,
        expected_if_not=if_not,
        info_gain=info_gain,
    )


class TestStrategyMapping:
    def test_anonymous_access_uses_anonymous_auth(self) -> None:
        replayer = FakeReplayer()
        runner = ContradictionTestRunner(replayer=replayer)  # type: ignore[arg-type]
        runner.run(_test("anonymous_access"), _spec(), _auth())
        assert replayer.calls[0][1].label == "probe"
        assert replayer.calls[1][1].label == "anonymous"

    def test_cache_buster_adds_header_and_param(self) -> None:
        replayer = FakeReplayer()
        runner = ContradictionTestRunner(replayer=replayer)  # type: ignore[arg-type]
        runner.run(_test("cache_buster", if_vuln="respuesta diferente", if_not="misma"), _spec(), _auth())
        probe_spec = replayer.calls[1][0]
        assert probe_spec.headers.get("Cache-Control") == "no-cache"
        assert any(k.startswith("_cb") for k in probe_spec.params)

    def test_nonexistent_resource_replaces_path_id(self) -> None:
        replayer = FakeReplayer()
        runner = ContradictionTestRunner(replayer=replayer)  # type: ignore[arg-type]
        runner.run(_test("nonexistent_resource", if_vuln="404", if_not="200"), _spec(), _auth())
        assert replayer.calls[1][0].url == "https://api.example.com/users/00000000-0000-0000-0000-000000000000"

    def test_invalid_url_mutates_url_param(self) -> None:
        replayer = FakeReplayer()
        runner = ContradictionTestRunner(replayer=replayer)  # type: ignore[arg-type]
        runner.run(
            _test("invalid_url", if_vuln="400", if_not="200"),
            _spec(params={"callback": "https://x.example"}),
            _auth(),
        )
        assert replayer.calls[1][0].params["callback"] == "http://nonexistent.invalid"

    def test_header_override_adds_privilege_headers(self) -> None:
        replayer = FakeReplayer()
        runner = ContradictionTestRunner(replayer=replayer)  # type: ignore[arg-type]
        runner.run(_test("header_override", if_vuln="sin efecto", if_not="200"), _spec(), _auth())
        probe_headers = replayer.calls[1][0].headers
        assert probe_headers.get("X-Forwarded-Role") == "admin"
        assert probe_headers.get("X-Admin") == "true"

    def test_pagination_depth_sets_page_param(self) -> None:
        replayer = FakeReplayer()
        runner = ContradictionTestRunner(replayer=replayer)  # type: ignore[arg-type]
        runner.run(_test("pagination_depth", if_vuln="error", if_not="200"), _spec(), _auth())
        assert replayer.calls[1][0].params.get("page") == "100"

    def test_baseline_confirmation_repeats_same_request(self) -> None:
        replayer = FakeReplayer()
        runner = ContradictionTestRunner(replayer=replayer)  # type: ignore[arg-type]
        runner.run(_test("baseline_confirmation", if_vuln="misma respuesta", if_not="diferente"), _spec(), _auth())
        assert replayer.calls[0][0] == replayer.calls[1][0]


class TestInterpretation:
    def test_status_matches_vulnerable_expectation_supports(self) -> None:
        replayer = FakeReplayer(probe_status=401)
        runner = ContradictionTestRunner(replayer=replayer)  # type: ignore[arg-type]
        result = runner.run(_test("anonymous_access"), _spec(), _auth())
        assert result.executed is True
        assert result.supports_vulnerability is True
        assert result.observed_status == 401
        assert result.baseline_status == 200

    def test_status_matches_not_vulnerable_expectation_contradicts(self) -> None:
        replayer = FakeReplayer(probe_status=200)
        runner = ContradictionTestRunner(replayer=replayer)  # type: ignore[arg-type]
        result = runner.run(_test("anonymous_access"), _spec(), _auth())
        assert result.supports_vulnerability is False

    def test_status_matches_neither_is_inconclusive(self) -> None:
        replayer = FakeReplayer(probe_status=500)
        runner = ContradictionTestRunner(replayer=replayer)  # type: ignore[arg-type]
        result = runner.run(_test("anonymous_access"), _spec(), _auth())
        assert result.supports_vulnerability is None

    def test_change_based_expectation_cache_buster_same_response_refutes(self) -> None:
        replayer = FakeReplayer(probe_status=200, probe_body="ok", baseline_body="ok")
        runner = ContradictionTestRunner(replayer=replayer)  # type: ignore[arg-type]
        result = runner.run(_test("cache_buster", if_vuln="respuesta diferente", if_not="misma"), _spec(), _auth())
        assert result.supports_vulnerability is False

    def test_change_based_expectation_cache_buster_differs_supports(self) -> None:
        replayer = FakeReplayer(probe_status=200, probe_body="different", baseline_body="ok")
        runner = ContradictionTestRunner(replayer=replayer)  # type: ignore[arg-type]
        result = runner.run(_test("cache_buster", if_vuln="respuesta diferente", if_not="misma"), _spec(), _auth())
        assert result.supports_vulnerability is True

    def test_change_based_expectation_baseline_confirmation_same_supports(self) -> None:
        replayer = FakeReplayer(probe_status=200, probe_body="ok", baseline_body="ok")
        runner = ContradictionTestRunner(replayer=replayer)  # type: ignore[arg-type]
        result = runner.run(_test("baseline_confirmation", if_vuln="misma respuesta", if_not="diferente"), _spec(), _auth())
        assert result.supports_vulnerability is True

    def test_to_dict_shape(self) -> None:
        result = ContradictionResult(
            test_type="anonymous_access",
            info_gain="muy alta",
            executed=True,
            supports_vulnerability=True,
            observed_status=401,
            baseline_status=200,
            reasoning="observed 401 matches expected_if_vulnerable",
        )
        d = result.to_dict()
        assert d["test_type"] == "anonymous_access"
        assert d["supports_vulnerability"] is True
        assert d["executed"] is True


class TestSkipAndSafety:
    def test_cross_user_skips_without_alt_auth(self) -> None:
        runner = ContradictionTestRunner(replayer=FakeReplayer())  # type: ignore[arg-type]
        result = runner.run(_test("cross_user"), _spec(), _auth())
        assert result.executed is False
        assert result.skip_reason == "requires_alternate_auth"

    def test_lower_role_skips_without_alt_auth(self) -> None:
        runner = ContradictionTestRunner(replayer=FakeReplayer())  # type: ignore[arg-type]
        result = runner.run(_test("lower_role"), _spec(), _auth())
        assert result.executed is False
        assert result.skip_reason == "requires_alternate_auth"

    def test_unknown_test_type_skips(self) -> None:
        runner = ContradictionTestRunner(replayer=FakeReplayer())  # type: ignore[arg-type]
        result = runner.run(_test("mystery"), _spec(), _auth())
        assert result.executed is False
        assert result.skip_reason == "no_strategy"

    def test_runner_never_raises_on_replayer_error(self) -> None:
        class ExplodingReplayer:
            def execute(self, request_spec, auth):  # noqa: ARG002
                raise RuntimeError("boom")

        runner = ContradictionTestRunner(replayer=ExplodingReplayer())  # type: ignore[arg-type]
        result = runner.run(_test("anonymous_access"), _spec(), _auth())
        assert result.executed is False
        assert result.skip_reason == "execution_error"


class TestLoopEngineIntegration:
    """LoopEngine must refuse arbitrary URLs before any replay or reasoning."""

    def test_evaluate_returns_inconclusive_without_replaying(self) -> None:
        from unittest.mock import MagicMock

        from cores.validation.loop_engine import ValidationLoopEngine

        replayer = MagicMock()
        challenger = MagicMock()
        llm = MagicMock()
        contradiction = MagicMock()
        engine = ValidationLoopEngine(
            replayer=replayer,
            challenger=challenger,
            llm_analyzer=llm,
            contradiction_runner=contradiction,
        )

        verdict = engine.evaluate(
            hot_path_id="hp:unscoped",
            endpoint_details={"url": "https://example.invalid/admin", "method": "GET"},
            endpoint_signals={"risk_score": 99},
            auth_baseline=AuthContext(token="baseline"),
            auth_probe=AuthContext(token="probe"),
            vulnerability_type="idor",
        )

        assert verdict.status == "inconclusive"
        assert verdict.confidence == 0.0
        assert verdict.retry_count == 0
        assert verdict.evidence_links == []
        assert "verified program scope" in verdict.reason.lower()
        replayer.revalidate.assert_not_called()
        challenger.challenge.assert_not_called()
        llm.semantic_compare.assert_not_called()
        contradiction.run.assert_not_called()

    def test_evaluate_never_promotes_high_risk_url_without_attestation(self) -> None:
        from unittest.mock import MagicMock

        from cores.validation.loop_engine import ValidationLoopEngine

        replayer = MagicMock()
        engine = ValidationLoopEngine(replayer=replayer)

        verdict = engine.evaluate(
            hot_path_id="hp:high-risk",
            endpoint_details={"url": "https://example.invalid/account/123", "method": "GET"},
            endpoint_signals={"risk_score": 100, "sensitive": True},
            auth_baseline=AuthContext(token="user-a"),
            auth_probe=AuthContext(token="user-b"),
            vulnerability_type="idor",
        )

        assert verdict.status == "inconclusive"
        assert verdict.missing_verifications == [
            "verified_program_scope",
            "experimental_evidence_provenance",
        ]
        replayer.revalidate.assert_not_called()
