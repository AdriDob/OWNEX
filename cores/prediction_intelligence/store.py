"""Append-only local persistence for prediction paper scenarios."""

from __future__ import annotations

import json
import logging
import os
import threading
from pathlib import Path
from typing import Any

from cores.env.config import get_config

logger = logging.getLogger("ownex.prediction_intelligence.store")


class PredictionScenarioStore:
    """Persist paper scenarios outside the repository and Financial Truth ledger."""

    def __init__(self, path: Path | None = None) -> None:
        self._explicit_path = Path(path) if path is not None else None
        self._lock = threading.RLock()

    @property
    def path(self) -> Path:
        if self._explicit_path is not None:
            return self._explicit_path
        return get_config().data_dir / "prediction_intelligence" / "paper_scenarios.jsonl"

    def append(self, item: dict[str, Any]) -> None:
        path = self.path
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        line = json.dumps(item, ensure_ascii=False, sort_keys=True, default=str) + "\n"
        with self._lock:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as handle:
                handle.write(line)
                handle.flush()
                os.fsync(handle.fileno())
            try:
                os.chmod(path, 0o600)
            except OSError:
                logger.warning("Could not enforce private mode on prediction scenario file: %s", path)

    def recent(self, limit: int = 50) -> list[dict[str, Any]]:
        if limit < 1:
            return []
        path = self.path
        if not path.exists():
            return []
        records: list[dict[str, Any]] = []
        with self._lock:
            try:
                with path.open(encoding="utf-8") as handle:
                    for line in handle:
                        try:
                            record = json.loads(line)
                        except json.JSONDecodeError:
                            logger.warning("Skipping malformed prediction paper scenario line")
                            continue
                        if isinstance(record, dict):
                            records.append(record)
            except OSError:
                logger.exception("Could not read prediction paper scenarios")
                return []
        return list(reversed(records[-min(limit, 200):]))


_default_store: PredictionScenarioStore | None = None


def get_prediction_scenario_store() -> PredictionScenarioStore:
    global _default_store
    if _default_store is None:
        _default_store = PredictionScenarioStore()
    return _default_store
