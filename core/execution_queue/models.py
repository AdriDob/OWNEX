"""Execution Queue v1 — state machine única para ejecuciones OWNEX.

Unifica executors existentes (browser/coder/assisted) bajo un ciclo:
DISCOVERED→QUALIFIED→READY→QUEUED→EXECUTING→WAITING_HUMAN→SUBMITTED→VERIFICATION→PAID
con rechazos (REJECTED/BLOCKED/FAILED) y dead-letter. Sin I/O: lógica pura,
test-first; la persistencia y los adapters llegan en el siguiente corte.
"""

from __future__ import annotations

import json
import os
from enum import StrEnum
from pathlib import Path
from typing import Any


class ExecState(StrEnum):
    DISCOVERED = "discovered"
    QUALIFIED = "qualified"
    READY = "ready"
    QUEUED = "queued"
    EXECUTING = "executing"
    WAITING_HUMAN = "waiting_human"
    SUBMITTED = "submitted"
    VERIFICATION = "verification"
    PAID = "paid"
    REJECTED = "rejected"
    BLOCKED = "blocked"
    FAILED = "failed"
    DEAD_LETTER = "dead_letter"


_TERMINAL = {ExecState.PAID, ExecState.REJECTED, ExecState.BLOCKED}
TRANSITIONS: dict[ExecState, set[ExecState]] = {
    ExecState.DISCOVERED: {ExecState.QUALIFIED, ExecState.REJECTED},
    ExecState.QUALIFIED: {ExecState.READY, ExecState.REJECTED},
    ExecState.READY: {ExecState.QUEUED},
    ExecState.QUEUED: {ExecState.EXECUTING},
    ExecState.EXECUTING: {ExecState.WAITING_HUMAN, ExecState.SUBMITTED, ExecState.FAILED},
    ExecState.WAITING_HUMAN: {ExecState.EXECUTING, ExecState.SUBMITTED, ExecState.REJECTED, ExecState.BLOCKED, ExecState.FAILED},
    ExecState.SUBMITTED: {ExecState.VERIFICATION, ExecState.REJECTED},
    ExecState.VERIFICATION: {ExecState.PAID, ExecState.FAILED},
    ExecState.FAILED: {ExecState.QUEUED, ExecState.DEAD_LETTER},  # retry con límite externo
}


def can_transition(current: ExecState | str, target: ExecState | str) -> bool:
    c, t = ExecState(current), ExecState(target)
    return t in TRANSITIONS.get(c, set())


def assert_transition(current: ExecState | str, target: ExecState | str) -> None:
    if not can_transition(current, target):
        raise ValueError(f"transición inválida: {current} → {target}")


def is_terminal(state: ExecState | str) -> bool:
    return ExecState(state) in _TERMINAL


def find_path(current: ExecState | str, target: ExecState | str) -> list[ExecState] | None:
    """BFS shortest legal transition path current → target (excluding current).

    Returns None when no legal path exists. Pure logic, no I/O.
    """
    c, t = ExecState(current), ExecState(target)
    if c == t:
        return []
    # state -> predecessor, seeded with c
    prev: dict[ExecState, ExecState | None] = {c: None}
    queue = [c]
    while queue:
        node = queue.pop(0)
        for nxt in TRANSITIONS.get(node, set()):
            if nxt in prev:
                continue
            prev[nxt] = node
            if nxt == t:
                path = [nxt]
                while path[-1] != c:
                    path.append(prev[path[-1]])  # type: ignore[arg-type]
                path.reverse()
                return path[1:]  # exclude the starting state
            queue.append(nxt)
    return None


# ── Persistencia mínima (JSON atómico, patrón WorkBank) ──


def _default_store_path() -> Path:
    """Data-dir aware default (patrón workbank.py): frozen bundles resuelven
    OWNEX_DATA_DIR desde start_backend.py (%LOCALAPPDATA%/OWNEX); dev mantiene
    ./data en la RAÍZ del repo. Fix 2026-08-25: al migrar el módulo plano a
    paquete (core/execution_queue/models.py), parents[1] pasó a resolver a
    core/ y escribía dentro del árbol de código; parents[2] = raíz."""
    base = os.environ.get("OWNEX_DATA_DIR")
    root = Path(base) if base else Path(__file__).resolve().parents[2] / "data"
    return root / "execution_queue.json"


class ExecutionQueueStore:
    """Cola persistente por item_id con transiciones validadas."""

    def __init__(self, store_path: str | Path | None = None) -> None:
        # ``_path`` is a property: stores constructed without an explicit path
        # re-resolve OWNEX_DATA_DIR on every access, so singletons created
        # before the env var was finalized (test fixtures, late config) can
        # never write to a stale/real location.
        self._explicit_path = Path(store_path) if store_path else None
        self._items: dict[str, dict] = {}
        self._load()

    @property
    def _path(self) -> Path:
        return self._explicit_path or _default_store_path()

    def _load(self) -> None:
        try:
            if self._path.exists():
                self._items = json.loads(self._path.read_text())
        except Exception:
            self._items = {}

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(json.dumps(self._items, indent=2))

    def add(self, item_id: str, payload: dict | None = None) -> dict:
        self._items[item_id] = {
            "state": ExecState.DISCOVERED.value,
            "payload": payload or {},
            "history": [ExecState.DISCOVERED.value],
        }
        self._save()
        return self._items[item_id]

    def get(self, item_id: str) -> dict | None:
        return self._items.get(item_id)

    def update_payload(self, item_id: str, **fields: Any) -> dict:
        """Merge fields into the item's payload and persist."""
        item = self._items[item_id]
        item["payload"].update(fields)
        self._save()
        return item

    def transition(self, item_id: str, target: ExecState | str) -> dict:
        item = self._items[item_id]
        cur = ExecState(item["state"])
        tgt = ExecState(target)
        assert_transition(cur, tgt)
        item["state"] = tgt.value
        item["history"].append(tgt.value)
        self._save()
        return item

    def pending_by_state(self, *states: str) -> list[str]:
        return [k for k, v in self._items.items() if v["state"] in states]
