import logging
from typing import Any

from cores.execution.poc_generator import PoCGenerator
from cores.validation.gate import Verdict
from cores.validation.loop_engine import ValidationLoopEngine

LOG = logging.getLogger("ownex.execution.differential")


class DifferentialEngine:
    def __init__(
        self,
        poc_generator: PoCGenerator | None = None,
        vle: ValidationLoopEngine | None = None,
    ):
        self._poc_generator = poc_generator or PoCGenerator()
        self._vle = vle or ValidationLoopEngine()

    def run(
        self,
        hot_paths: list[dict[str, Any]],
        endpoint_details_map: dict[str, dict[str, Any]],
        endpoint_signals_map: dict[str, dict[str, Any]],
        baseline_token: str | None = None,
        probe_token: str | None = None,
        min_attempts: int = 3,
    ) -> dict[str, Verdict]:
        """Return no verdicts until every scenario carries verified scope."""
        LOG.warning(
            "Differential validation blocked: verified program scope and "
            "evidence provenance are not integrated."
        )
        return {}
