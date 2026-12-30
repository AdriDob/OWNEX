"""Versioned StrategySpec draft catalog for the OWNEX Income Lab.

Reads declarative JSON drafts under ``config/income_lab_strategies/`` and
builds :class:`StrategySpec` instances. A draft is research input only: it
never proves evidence, never approves a strategy for paper and never enables
order execution.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any

from core.quant.contracts import StrategySpec

_ARTIFACT_TYPE = "ownex_income_lab_strategy_spec_draft"
_READY_STATUS = "READY"
_SPEC_FIELDS = tuple(item.name for item in fields(StrategySpec))


class StrategyCatalogError(ValueError):
    """A strategy draft file is malformed or violates the StrategySpec contract."""


@dataclass(frozen=True)
class StrategySpecDraft:
    """One loaded draft: the contract plus the honest readiness state."""

    spec: StrategySpec
    status: str
    source_file: str
    blockers: tuple[str, ...]
    pending_human_decisions: tuple[str, ...]

    def ready_for_experiment(self) -> bool:
        return self.status == _READY_STATUS and not self.blockers


def default_catalog_dir() -> Path:
    return Path(__file__).resolve().parents[2] / "config" / "income_lab_strategies"


def _text_tuple(raw: Any, name: str) -> tuple[str, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list) or not all(isinstance(item, str) and item.strip() for item in raw):
        raise StrategyCatalogError(f"{name} must be a list of non-empty strings")
    return tuple(raw)


def load_strategy_spec_draft(path: str | Path) -> StrategySpecDraft:
    source = Path(path)
    try:
        data = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise StrategyCatalogError(f"cannot read strategy draft {source}: {exc}") from exc
    if not isinstance(data, dict):
        raise StrategyCatalogError(f"{source.name}: top-level JSON value must be an object")
    if data.get("artifact_type") != _ARTIFACT_TYPE:
        raise StrategyCatalogError(f"{source.name}: artifact_type must be {_ARTIFACT_TYPE!r}")
    status = data.get("status")
    if not isinstance(status, str) or not status.strip():
        raise StrategyCatalogError(f"{source.name}: status is required")

    raw_spec = data.get("strategy")
    if not isinstance(raw_spec, dict):
        raise StrategyCatalogError(f"{source.name}: strategy must be an object")
    missing = [name for name in _SPEC_FIELDS if name not in raw_spec]
    unknown = sorted(set(raw_spec) - set(_SPEC_FIELDS))
    if missing or unknown:
        raise StrategyCatalogError(f"{source.name}: StrategySpec keys mismatch (missing={missing}, unknown={unknown})")

    try:
        spec = StrategySpec(**{name: raw_spec[name] for name in _SPEC_FIELDS})
    except TypeError as exc:
        raise StrategyCatalogError(f"{source.name}: invalid StrategySpec payload: {exc}") from exc
    errors = spec.validation_errors()
    if errors:
        raise StrategyCatalogError(f"{source.name}: {'; '.join(errors)}")

    return StrategySpecDraft(
        spec=spec,
        status=status.strip(),
        source_file=source.name,
        blockers=_text_tuple(data.get("blockers"), "blockers"),
        pending_human_decisions=_text_tuple(data.get("pending_human_decisions"), "pending_human_decisions"),
    )


def list_strategy_spec_drafts(catalog_dir: str | Path | None = None) -> list[StrategySpecDraft]:
    directory = Path(catalog_dir) if catalog_dir is not None else default_catalog_dir()
    if not directory.is_dir():
        return []
    return [load_strategy_spec_draft(path) for path in sorted(directory.glob("*.json"))]


def strategy_spec_hash(spec: StrategySpec) -> str:
    canonical = json.dumps(spec.to_dict(), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()
