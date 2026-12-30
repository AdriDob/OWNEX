"""Append-only local persistence for prediction paper scenarios and raw market snapshots."""

from __future__ import annotations

import json
import logging
import os
import threading
from collections import deque
from pathlib import Path
from typing import Any

from cores.env.config import get_config

logger = logging.getLogger("ownex.prediction_intelligence.store")


class PredictionScenarioStore:
    """Persist paper scenarios and source snapshots outside Financial Truth."""

    def __init__(self, path: Path | None = None, snapshots_path: Path | None = None) -> None:
        self._explicit_path = Path(path) if path is not None else None
        self._explicit_snapshots_path = Path(snapshots_path) if snapshots_path is not None else None
        self._lock = threading.RLock()

    @property
    def path(self) -> Path:
        if self._explicit_path is not None:
            return self._explicit_path
        return get_config().data_dir / "prediction_intelligence" / "paper_scenarios.jsonl"

    @property
    def snapshots_path(self) -> Path:
        if self._explicit_snapshots_path is not None:
            return self._explicit_snapshots_path
        return get_config().data_dir / "prediction_intelligence" / "market_snapshots.jsonl"

    def _append(self, path: Path, item: dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        encoded = (json.dumps(item, ensure_ascii=False, sort_keys=True, default=str) + "\n").encode("utf-8")
        if len(encoded) > 2_000_000:
            raise ValueError("Prediction record exceeds the 2 MB safety limit")
        with self._lock:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            try:
                view = memoryview(encoded)
                while view:
                    written = os.write(fd, view)
                    if written <= 0:
                        raise OSError("Short write while appending prediction record")
                    view = view[written:]
            finally:
                os.close(fd)
            try:
                os.chmod(path, 0o600)
            except OSError:
                logger.warning("Could not enforce private mode on prediction file: %s", path)

    def _recent(self, path: Path, limit: int) -> list[dict[str, Any]]:
        if limit < 1 or not path.exists():
            return []
        records: deque[dict[str, Any]] = deque(maxlen=min(limit, 200))
        with self._lock:
            try:
                with path.open(encoding="utf-8") as handle:
                    for line in handle:
                        try:
                            record = json.loads(line)
                        except json.JSONDecodeError:
                            logger.warning("Skipping malformed prediction JSONL record")
                            continue
                        if isinstance(record, dict):
                            records.append(record)
            except OSError:
                logger.exception("Could not read prediction JSONL file: %s", path)
                return []
        return list(reversed(records))

    def append(self, item: dict[str, Any]) -> None:
        """Append a paper-calculation scenario."""
        self._append(self.path, item)

    def recent(self, limit: int = 50) -> list[dict[str, Any]]:
        """Read at most 200 newest scenario records."""
        return self._recent(self.path, limit)

    def append_market_snapshot(self, item: dict[str, Any]) -> None:
        """Append a raw provider snapshot, kept separate from scenario history."""
        if item.get("live_orders_enabled") is not False:
            raise ValueError("Only read-only market snapshots may be persisted")
        if not item.get("raw_response_sha256"):
            raise ValueError("Market snapshots require a raw response SHA-256")
        if not item.get("snapshot_id"):
            raise ValueError("Market snapshots require an immutable local snapshot ID")
        self._append(self.snapshots_path, item)

    def recent_market_snapshots(self, limit: int = 50) -> list[dict[str, Any]]:
        """Read at most 200 newest raw market snapshots."""
        return self._recent(self.snapshots_path, limit)

    def find_market_snapshot(self, snapshot_id: str) -> dict[str, Any] | None:
        """Resolve an exact immutable local snapshot ID for paper simulation."""
        if not snapshot_id or len(snapshot_id) > 64:
            return None
        path = self.snapshots_path
        if not path.exists():
            return None
        found: dict[str, Any] | None = None
        with self._lock:
            try:
                with path.open(encoding="utf-8") as handle:
                    for line in handle:
                        try:
                            record = json.loads(line)
                        except json.JSONDecodeError:
                            logger.warning("Skipping malformed prediction snapshot record")
                            continue
                        if (
                            isinstance(record, dict)
                            and record.get("snapshot_id") == snapshot_id
                            and record.get("provider") == "limitless"
                            and record.get("live_orders_enabled") is False
                        ):
                            found = record
            except OSError:
                logger.exception("Could not search local prediction snapshots")
                return None
        return found


_default_store: PredictionScenarioStore | None = None


def get_prediction_scenario_store() -> PredictionScenarioStore:
    global _default_store
    if _default_store is None:
        _default_store = PredictionScenarioStore()
    return _default_store
