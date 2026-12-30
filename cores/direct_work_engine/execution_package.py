"""Execution Package — paquete de ejecución persistido por WorkBank item (V6.1).

Convierte un ``WorkItem`` ``ready_to_deliver`` en un paquete de ejecución
revisable y honesto:

- **Validación de la oportunidad**: URL fuente, scope, reward+moneda,
  elegibilidad, compatibilidad Argentina, credenciales/cuenta necesarias,
  dificultad, herramientas, dependencias, evidencia requerida, criterios de
  éxito, riesgos, método de envío y estado de pago. Todo campo no verificable
  queda explícitamente ``"UNKNOWN"`` — nunca se inventa.
- **Plan de ejecución**: reutiliza ``execution_planner.plan_execution``
  (roadmap Prepare→Execute→QC→Deliver, EV, horas humanas).
- **Checklist de evidencia**: cada ítem arranca ``pending``; nada se marca
  cumplido sin evidencia registrada.

Máquina de estados honesta (nada avanza solo):

    execution_prepared → human_approved → submitted → awarded → paid_verified
                        ↘ rejected / blocked (desde estados no terminales)

``ready_to_deliver`` (WorkBank) NO es ``execution_prepared``: construir el
paquete es el primer paso, y las puertas ``human_approved``/``submitted``
exigen ``actor="human"``. ``paid_verified`` exige evidencia explícita.

Persistencia: ``OWNEX_DATA_DIR/execution_packages.json`` (o ``./data`` en dev).
Idempotente y restart-safe: reconstruir el mismo item produce el mismo
``content_hash`` y conserva estado/historial; si el contenido cambia
materialmente, el estado vuelve a ``execution_prepared`` (las aprobaciones
previas ya no aplican al contenido nuevo).
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # pragma: no cover
    from cores.direct_work_engine.workbank import WorkBank

logger = logging.getLogger("ownex.direct_work_engine.execution_package")

UNKNOWN = "UNKNOWN"

# Estados del paquete de ejecución — honestidad de pipeline:
# ready_to_deliver ≠ execution_prepared ≠ human_approved ≠ submitted ≠ awarded ≠ paid_verified.
PACKAGE_STATES = (
    "execution_prepared",
    "human_approved",
    "submitted",
    "awarded",
    "paid_verified",
    "rejected",
    "blocked",
)

# Transiciones permitidas. Las puertas humanas se validan aparte por actor.
_PACKAGE_TRANSITIONS: dict[str, set[str]] = {
    "execution_prepared": {"human_approved", "rejected", "blocked"},
    "human_approved": {"submitted", "rejected", "blocked"},
    "submitted": {"awarded", "rejected"},
    "awarded": {"paid_verified", "rejected"},
    "paid_verified": set(),
    "rejected": set(),
    "blocked": set(),
}

# Targets que SOLO un humano puede registrar (nunca auto-avance).
_HUMAN_GATED_TARGETS = {"human_approved", "submitted"}

# Targets que exigen evidencia explícita para no confundir anuncio con pago.
_EVIDENCE_REQUIRED_TARGETS = {"paid_verified"}

# Derivación honesta del método de envío a partir de PLATFORM_ACCESS.
_SUBMISSION_METHOD_BY_ACCESS = {
    "public": "platform UI/API pública (acceso autónomo posible)",
    "needs_api_key": "platform API — requiere credencial configurada por el usuario",
    "needs_manual_setup": "manual vía UI de la plataforma (cuenta/perfil del usuario)",
}


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _get(item: Any, key: str, default: Any = None) -> Any:
    if isinstance(item, dict):
        return item.get(key, default)
    return getattr(item, key, default)


def _default_store_path() -> Path:
    """Mismo criterio que WorkBank: OWNEX_DATA_DIR o ./data del repo."""
    base = os.environ.get("OWNEX_DATA_DIR")
    root = Path(base) if base else Path(__file__).resolve().parents[3] / "data"
    return root / "execution_packages.json"


@dataclass(slots=True)
class ExecutionPackageRecord:
    """Paquete persistido: contenido + estado + historial."""

    item_id: str
    state: str
    package: dict[str, Any]
    content_hash: str
    history: list[dict[str, Any]] = field(default_factory=list)
    created_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)

    def to_dict(self) -> dict[str, Any]:
        return {
            "item_id": self.item_id,
            "state": self.state,
            "package": self.package,
            "content_hash": self.content_hash,
            "history": self.history,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


def _validation(item: Any) -> dict[str, Any]:
    """Validación de la oportunidad — UNKNOWN explícito, nunca inventado."""
    platform = str(_get(item, "platform", "") or UNKNOWN)
    access_status = str(_get(item, "access_status", "") or UNKNOWN)
    access_requirement = str(_get(item, "access_requirement", "") or "")

    # Elegibilidad: el WorkItem preserva eligibility_status (UNKNOWN por defecto).
    eligibility = str(_get(item, "eligibility_status", UNKNOWN) or UNKNOWN)

    # Argentina compat: prioridad al flag reportado por la fuente
    # (live_opportunities.raw.eligibility.argentina_compatible); si no existe,
    # solo se afirma lo que country/remote reportan.
    reported_geo = str(_get(item, "argentina_compat_reported", "") or "").lower()
    country = _get(item, "country", None)
    remote = _get(item, "remote", None)
    if reported_geo in {"yes", "si", "true"}:
        argentina_compat = "reported_compatible"
    elif reported_geo in {"no", "false"}:
        argentina_compat = "reported_incompatible"
    elif country:
        argentina_compat = "reported_compatible" if str(country).lower() in {"argentina", "ar"} else "reported_other_country"
    elif remote is True:
        argentina_compat = "remote_reported"
    else:
        argentina_compat = UNKNOWN

    # Reward: reportado por la fuente; no verificado salvo evidencia externa.
    reward_amount = _get(item, "reward", 0.0) or 0.0
    currency = str(_get(item, "currency", "USD") or "USD")
    reward = {
        "amount": float(reward_amount),
        "currency": currency,
        "status": "reported" if float(reward_amount) > 0 else UNKNOWN,
    }

    description = str(_get(item, "description", "") or "")
    url = str(_get(item, "url", "") or "")

    # Riesgos derivados solo de señales presentes en el item — nada especulado.
    risks: list[str] = []
    if access_status in {"needs_api_key", "needs_manual_setup"}:
        risks.append("access_not_configured")
    elif access_status == UNKNOWN:
        risks.append("access_unverified")
    if not url:
        risks.append("missing_source_url")
    if float(reward_amount) <= 0:
        risks.append("reward_unverified")
    if eligibility == UNKNOWN:
        risks.append("eligibility_unverified")
    if argentina_compat == UNKNOWN:
        risks.append("geo_unverified")
    # Blockers reportados por la fuente (p.ej. eligibility.blockers) — verbatim.
    for blocker in _get(item, "reported_blockers", None) or []:
        risks.append(f"reported_blocker:{blocker}")

    return {
        "source_url": url or UNKNOWN,
        "platform": platform,
        "scope": description or UNKNOWN,
        "reward": reward,
        "eligibility": eligibility,
        "argentina_compat": argentina_compat,
        "account_credentials": {
            "access_status": access_status,
            "requirement": access_requirement or UNKNOWN,
        },
        "difficulty": UNKNOWN,  # el barrier_score mide acceso, no dificultad
        "barrier_score": _get(item, "barrier_score", None),
        "tools": ["submission via platform UI"] if platform != UNKNOWN else [],
        "dependencies": [],
        "evidence_required": _evidence_required(item),
        "success_criteria": [
            "entregable completo según requisitos de la fuente",
            "envío confirmado por el usuario en la plataforma",
            "pago verificado con evidencia externa (nunca por anuncio)",
        ],
        "risks": risks,
        "submission_method": _SUBMISSION_METHOD_BY_ACCESS.get(access_status, UNKNOWN),
        "payout_status": UNKNOWN,
        "payout_method_reported": str(_get(item, "payout_method", "") or "") or UNKNOWN,
        # Tags reportados por la fuente (live_opportunities) — verbatim, [] si no hay.
        "reported_tags": [str(t) for t in (_get(item, "tags", None) or [])],
    }


def _evidence_required(item: Any) -> list[str]:
    """Evidencia mínima derivada de los deliverables ya preparados."""
    deliverables = _get(item, "deliverables", None) or []
    required = [str(d) for d in deliverables]
    required.append("submission_confirmation: evidencia del envío realizado por el usuario")
    required.append("payout_evidence: comprobante verificable del pago (hash/monto/método)")
    return required


def _evidence_checklist(item: Any) -> list[dict[str, Any]]:
    """Checklist que arranca todo pending — nada se auto-marca cumplido."""
    checks = [str(d) for d in (_get(item, "deliverables", None) or [])]
    checks.append("submission_confirmation")
    checks.append("payout_evidence")
    return [{"check": c, "status": "pending", "evidence": None} for c in checks]


def _execution_plan(item: Any) -> dict[str, Any]:
    """Plan de ejecución reutilizando el planner canónico (execution_planner)."""
    try:
        from cores.direct_work_engine.execution_planner import plan_execution

        return plan_execution(item).to_dict()
    except Exception as exc:  # pragma: no cover — defensivo
        logger.warning("plan_execution falló para %s: %s", _get(item, "id", "?"), exc)
        return {"error": str(exc)}


def build_package(item: Any) -> dict[str, Any]:
    """Construye el contenido del paquete para un WorkItem (o dict equivalente)."""
    item_id = str(_get(item, "id", "") or "")
    validation = _validation(item)
    plan = _execution_plan(item)
    checklist = _evidence_checklist(item)

    content = {
        "item_id": item_id,
        "source": str(_get(item, "source", "workbank") or "workbank"),
        "workbank_status": str(_get(item, "status", UNKNOWN) or UNKNOWN),
        "workbank_ready_to_deliver": bool(_get(item, "ready_to_deliver", False)),
        "opportunity_validation": validation,
        "execution_plan": plan,
        "evidence_checklist": checklist,
        "human_gates": ["human_approved", "submitted"],
        "generated_at": _now(),
    }
    # Hash sobre el contenido estable (sin timestamps) → idempotencia real.
    stable = {k: v for k, v in content.items() if k != "generated_at"}
    content["content_hash"] = hashlib.sha256(json.dumps(stable, sort_keys=True, default=str).encode()).hexdigest()
    return content


class ExecutionPackageStore:
    """Store persistente e idempotente de paquetes de ejecución."""

    def __init__(self, store_path: str | Path | None = None) -> None:
        self._path = Path(store_path) if store_path else _default_store_path()
        self._records: dict[str, ExecutionPackageRecord] = {}
        self._load()

    # ── Persistencia ──
    def _load(self) -> None:
        try:
            if self._path.exists():
                raw = json.loads(self._path.read_text())
                items = raw.get("packages", raw) if isinstance(raw, dict) else raw
                for entry in items.values() if isinstance(items, dict) else items:
                    rec = ExecutionPackageRecord(**entry)
                    self._records[rec.item_id] = rec
        except Exception as exc:
            logger.warning("Could not load execution packages: %s", exc)

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"packages": {k: v.to_dict() for k, v in self._records.items()}}
        self._path.write_text(json.dumps(payload, indent=2, default=str))

    # ── API ──
    def upsert(self, package: dict[str, Any]) -> ExecutionPackageRecord:
        """Crea o refresca el paquete. Idempotente por content_hash.

        - Mismo hash → no-op de estado/historial (solo updated_at).
        - Hash distinto → contenido nuevo: si el estado no es terminal, vuelve
          a ``execution_prepared`` porque las aprobaciones previas aplicaban al
          contenido anterior.
        """
        item_id = package["item_id"]
        new_hash = package["content_hash"]
        existing = self._records.get(item_id)

        if existing is None:
            record = ExecutionPackageRecord(
                item_id=item_id,
                state="execution_prepared",
                package=package,
                content_hash=new_hash,
                history=[{"at": _now(), "event": "execution_prepared", "actor": "system"}],
            )
            self._records[item_id] = record
            self._save()
            return record

        if existing.content_hash == new_hash:
            existing.package = package
            existing.updated_at = _now()
            self._save()
            return existing

        # Contenido cambió materialmente → las aprobaciones viejas no aplican.
        old_state = existing.state
        existing.package = package
        existing.content_hash = new_hash
        existing.updated_at = _now()
        if old_state not in {"paid_verified", "rejected", "blocked"}:
            existing.state = "execution_prepared"
            existing.history.append(
                {
                    "at": _now(),
                    "event": "content_changed_reset",
                    "actor": "system",
                    "from": old_state,
                }
            )
        self._save()
        return existing

    def get(self, item_id: str) -> ExecutionPackageRecord | None:
        return self._records.get(item_id)

    def list_all(self) -> list[ExecutionPackageRecord]:
        return list(self._records.values())

    def transition(
        self,
        item_id: str,
        target: str,
        *,
        actor: str = "system",
        evidence: str | None = None,
    ) -> ExecutionPackageRecord:
        """Transición validada. Human gates y evidencia son obligatorios."""
        record = self._records.get(item_id)
        if record is None:
            raise KeyError(f"execution package no encontrado: {item_id}")
        current = record.state
        if target not in _PACKAGE_TRANSITIONS.get(current, set()):
            raise ValueError(f"transición inválida: {current} → {target}")
        if target in _HUMAN_GATED_TARGETS and actor != "human":
            raise PermissionError(f"{target} requiere actor='human' (actor={actor})")
        if target in _EVIDENCE_REQUIRED_TARGETS and not evidence:
            raise ValueError(f"{target} requiere evidencia explícita")

        record.state = target
        record.updated_at = _now()
        record.history.append(
            {
                "at": _now(),
                "event": target,
                "actor": actor,
                "evidence": evidence,
            }
        )
        self._save()
        return record


_store: ExecutionPackageStore | None = None


def get_package_store(store_path: str | Path | None = None) -> ExecutionPackageStore:
    """Singleton del store (tests pasan store_path explícito)."""
    global _store
    if store_path is not None:
        return ExecutionPackageStore(store_path)
    if _store is None:
        _store = ExecutionPackageStore()
    return _store


def build_execution_package(
    item: Any,
    store: ExecutionPackageStore | None = None,
) -> dict[str, Any]:
    """Genera (o refresca) un paquete, aplicando el gate si es WorkBank item."""
    # LiveOpportunity research packages may intentionally carry UNKNOWN data.
    # Canonical WorkBank items, however, must pass the same delivery gate as the
    # API and selector before a persisted execution package can be created.
    if all(hasattr(item, name) for name in ("eligibility_status", "ready_to_deliver", "status", "kind")):
        from cores.direct_work_engine.workbank import (
            _is_personal_assistance_item,
            _work_item_reward_basis,
        )

        if _is_personal_assistance_item(item):
            raise ValueError(
                "Personal AI-evaluation tasks belong to the personal assistance lane, not OWNEX revenue packaging"
            )
        basis = _work_item_reward_basis(item)
        eligibility = str(getattr(item.eligibility_status, "value", item.eligibility_status) or "UNKNOWN")
        if (
            basis != "task_amount"
            or eligibility != "FULLY_ELIGIBLE"
            or item.status != "ready_to_deliver"
            or not item.ready_to_deliver
        ):
            raise ValueError(
                "WorkBank item is not eligible for execution packaging: "
                f"reward_basis={basis}, eligibility={eligibility}, status={item.status}"
            )
    package = build_package(item)
    (store or get_package_store()).upsert(package)
    return package


def build_package_for_item_id(
    item_id: str,
    *,
    bank: WorkBank | None = None,
    store: ExecutionPackageStore | None = None,
) -> dict[str, Any] | None:
    """Build por id resolviendo el item desde el WorkBank."""
    if bank is None:
        from cores.direct_work_engine.workbank import get_workbank

        bank = get_workbank()
    item = bank.get_item(item_id)
    if item is None:
        return None
    return build_execution_package(item, store=store)


def build_all_ready(
    *,
    bank: WorkBank | None = None,
    store: ExecutionPackageStore | None = None,
) -> dict[str, Any]:
    """Construye paquetes para todos los items ``ready_to_deliver``.

    Idempotente: items ya empaquetados con el mismo contenido no cambian de
    estado ni duplican historial.
    """
    if bank is None:
        from cores.direct_work_engine.workbank import get_workbank

        bank = get_workbank()
    pkg_store = store or get_package_store()
    built: list[str] = []
    refreshed: list[str] = []
    errors: list[str] = []
    # Use the canonical WorkBank gate: task-level reward + ready status +
    # source-verified Argentina/payout eligibility. Legacy ready flags alone
    # must not create execution packages.
    for item in bank.best_ready(limit=len(bank._items)):
        try:
            package = build_package(item)
            before = pkg_store.get(item.id)
            pkg_store.upsert(package)
            (refreshed if before else built).append(item.id)
        except Exception as exc:
            logger.warning("build_all_ready: falló %s: %s", item.id, exc)
            errors.append(f"{item.id}: {exc}")
    return {
        "built": len(built),
        "refreshed": len(refreshed),
        "errors": errors,
        "item_ids": built + refreshed,
    }


# ─────────────────────────────────────────────────────────────
# Live opportunities adapter (V6.1 Phase-2 follow-up)
#
# data/live_opportunities.json items are flat dicts, NOT WorkItems.
# This adapter maps ONLY fields the record actually reports; everything
# else stays absent so the validator emits UNKNOWN — nothing invented.
# ─────────────────────────────────────────────────────────────

# Live statuses that mean "candidate actionable for execution packaging".
_LIVE_ACTIONABLE_STATUSES = {"ready", "eligibility_checked", "in_progress"}

# requires_account → access_status (honest: account/registration needed).
_ACCESS_BY_REQUIRES_ACCOUNT = {
    "yes": "needs_manual_setup",
    "no": "public",
}


def _extract_spec_deliverables(description: str) -> list[str]:
    """Extrae la sección 'Deliverables' del spec si existe (verbatim, cap 8).

    Determinista y honesto: copia bullets de la fuente; si no hay sección,
    devuelve checklist genérico que remite a la URL fuente.
    """
    lines = description.splitlines()
    in_section = False
    out: list[str] = []
    for line in lines:
        stripped = line.strip()
        if stripped.lower().startswith("## deliverables") or stripped.lower() == "deliverables":
            in_section = True
            continue
        if in_section:
            if stripped.startswith("## "):
                break
            if stripped.startswith(("- ", "* ")):
                out.append(f"spec:{stripped[2:].strip()[:160]}")
                if len(out) >= 8:
                    break
    if out:
        return out
    return ["spec_review: confirmar requisitos completos en la URL fuente"]


def adapt_live_opportunity(item: dict[str, Any]) -> dict[str, Any]:
    """Adapta un item de ``data/live_opportunities.json`` a shape WorkItem.

    Solo propaga campos reportados por el record (incluye
    ``raw.eligibility`` cuando existe). Todo lo no reportado queda ausente
    → el paquete resultante lo marca UNKNOWN.
    """
    raw = item.get("raw") or {}
    eligibility = raw.get("eligibility") or {}

    requires_account = str(eligibility.get("requires_account", "") or "")
    access_status = _ACCESS_BY_REQUIRES_ACCOUNT.get(requires_account.lower(), UNKNOWN)

    flags = {
        k: eligibility.get(k)
        for k in (
            "requires_account",
            "requires_interview",
            "requires_experience",
            "requires_portfolio",
            "requires_assessment",
        )
        if eligibility.get(k) not in (None, "")
    }
    blockers = [str(b) for b in (eligibility.get("blockers") or [])]
    access_requirement = "; ".join(f"{k}={v}" for k, v in flags.items())
    if blockers:
        access_requirement = (access_requirement + "; " if access_requirement else "") + "blockers=" + ",".join(blockers)

    geo = str(eligibility.get("argentina_compatible", "") or "").lower()
    eligibility_status = ("argentina_compatible" if geo == "yes" else "argentina_incompatible") if geo in {"yes", "no"} else UNKNOWN

    status = str(item.get("status", "") or "")
    description = str(item.get("description", "") or "")

    return {
        "id": str(item.get("id", "") or ""),
        "title": str(item.get("title", "") or ""),
        "platform": str(item.get("platform", "") or ""),
        "category": str(item.get("category", "") or ""),
        "reward": float(item.get("reward") or 0.0),
        "currency": str(item.get("currency", "USD") or "USD"),
        "url": str(item.get("url", "") or ""),
        "description": description,
        "source": "live_opportunities",
        "status": status or UNKNOWN,
        "ready_to_deliver": status in _LIVE_ACTIONABLE_STATUSES,
        "access_status": access_status,
        "access_requirement": access_requirement,
        "eligibility_status": eligibility_status,
        "argentina_compat_reported": geo if geo in {"yes", "no"} else "",
        "reported_blockers": blockers,
        "payout_method": str(eligibility.get("payment_method", "") or ""),
        "deliverables": _extract_spec_deliverables(description),
        "tags": [str(t) for t in (item.get("tags") or [])],
        "barrier_score": None,
        "country": None,
        "remote": None,
        "employment_type": str(item.get("employment_type", "") or ""),
    }


def build_live_package(
    item: dict[str, Any],
    store: ExecutionPackageStore | None = None,
) -> dict[str, Any]:
    """Construye/actualiza el paquete de ejecución para un live opportunity."""
    return build_execution_package(adapt_live_opportunity(item), store=store)


def build_live_packages(
    items: list[dict[str, Any]],
    store: ExecutionPackageStore | None = None,
) -> dict[str, Any]:
    """Batch: paquete por cada live item elegible (reward>0, actionable)."""
    pkg_store = store or get_package_store()
    built: list[str] = []
    skipped: list[str] = []
    errors: list[str] = []
    for item in items:
        try:
            if float(item.get("reward") or 0.0) <= 0:
                skipped.append(str(item.get("id", "?")))
                continue
            adapted = adapt_live_opportunity(item)
            if not adapted["ready_to_deliver"]:
                skipped.append(str(item.get("id", "?")))
                continue
            pkg_store.upsert(build_package(adapted))
            built.append(adapted["id"])
        except Exception as exc:
            logger.warning("build_live_packages: falló %s: %s", item.get("id", "?"), exc)
            errors.append(f"{item.get('id', '?')}: {exc}")
    return {"built": len(built), "skipped": len(skipped), "errors": errors, "item_ids": built}
