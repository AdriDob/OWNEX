"""Capital policy contract for the OWNEX Income Lab (spec section 18).

The authorized budget is always declared by the user. There is no implicit
25 USD limit and no connected balance becomes authorized budget by default.
Money fields are exact ``Decimal`` values: binary floats are rejected.

This module is a pure data contract: no I/O, no network, no order execution.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Any


class CapitalScope(StrEnum):
    """Allowed capital scopes. LIVE execution is never a lab scope."""

    PAPER = "PAPER"
    LIVE_REVIEW = "LIVE_REVIEW"


_AMOUNT_FIELDS = (
    "budget_amount",
    "reserved_amount",
    "max_per_strategy",
    "max_open_exposure",
    "daily_loss_limit",
    "weekly_loss_limit",
    "max_drawdown_fraction",
)

_TEXT_FIELDS = (
    "policy_id",
    "version",
    "source_type",
    "limits_version",
    "created_by",
    "approved_at",
)


def _is_exact_amount(value: Any) -> bool:
    return isinstance(value, Decimal) and value.is_finite()


def _parse_decimal(value: Any) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if isinstance(value, str):
        return Decimal(value)
    raise TypeError(f"expected a decimal string, got {type(value).__name__}")


@dataclass(frozen=True)
class CapitalPolicy:
    """Versioned, user-approved capital authorization for one lab session.

    ``allocations`` maps ``strategy_id`` to its sub-budget. Changing capital
    publishes a new policy version; it never rewrites earlier experiments.
    """

    policy_id: str
    version: str
    budget_amount: Decimal
    budget_currency: str
    scope: str
    source_type: str
    limits_version: str
    max_per_strategy: Decimal
    max_open_exposure: Decimal
    daily_loss_limit: Decimal
    weekly_loss_limit: Decimal
    max_drawdown_fraction: Decimal
    venue_constraints_snapshot: Mapping[str, Any]
    created_by: str
    approved_at: str
    source_account_ref: str = ""
    reserved_amount: Decimal = Decimal("0")
    allocations: Mapping[str, Decimal] = field(default_factory=dict)

    @property
    def allocated_amount(self) -> Decimal:
        total = Decimal("0")
        for amount in self.allocations.values():
            if _is_exact_amount(amount):
                total += amount
        return total

    @property
    def available_amount(self) -> Decimal:
        if not _is_exact_amount(self.budget_amount):
            return Decimal("0")
        reserved = self.reserved_amount if _is_exact_amount(self.reserved_amount) else Decimal("0")
        return self.budget_amount - reserved - self.allocated_amount

    def validation_errors(self) -> list[str]:
        errors: list[str] = []
        for name in _TEXT_FIELDS:
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                errors.append(f"CapitalPolicy.{name} is required and must be a non-empty string")

        currency = self.budget_currency
        if not isinstance(currency, str) or not (3 <= len(currency) <= 10 and currency.isalnum() and currency == currency.upper()):
            errors.append("CapitalPolicy.budget_currency must be an uppercase alphanumeric code of 3 to 10 characters")

        valid_scopes = {member.value for member in CapitalScope}
        if self.scope not in valid_scopes:
            errors.append(f"CapitalPolicy.scope must be one of {sorted(valid_scopes)}")

        amounts: dict[str, Decimal] = {}
        for name in _AMOUNT_FIELDS:
            value = getattr(self, name)
            if not _is_exact_amount(value):
                errors.append(f"CapitalPolicy.{name} must be a finite Decimal, not float or string")
            else:
                amounts[name] = value
        if len(amounts) != len(_AMOUNT_FIELDS):
            return errors

        budget = amounts["budget_amount"]
        reserved = amounts["reserved_amount"]
        max_per_strategy = amounts["max_per_strategy"]
        max_open_exposure = amounts["max_open_exposure"]
        daily_limit = amounts["daily_loss_limit"]
        weekly_limit = amounts["weekly_loss_limit"]
        max_drawdown = amounts["max_drawdown_fraction"]

        if budget <= 0:
            errors.append("CapitalPolicy.budget_amount must be greater than zero")
        if reserved < 0:
            errors.append("CapitalPolicy.reserved_amount must not be negative")
        if reserved > budget:
            errors.append("CapitalPolicy.reserved_amount must not exceed budget_amount")
        if max_per_strategy <= 0:
            errors.append("CapitalPolicy.max_per_strategy must be greater than zero")
        if max_per_strategy > budget:
            errors.append("CapitalPolicy.max_per_strategy must not exceed budget_amount")
        if max_open_exposure <= 0:
            errors.append("CapitalPolicy.max_open_exposure must be greater than zero")
        if max_open_exposure > budget:
            errors.append("CapitalPolicy.max_open_exposure must not exceed budget_amount")
        if daily_limit <= 0:
            errors.append("CapitalPolicy.daily_loss_limit must be greater than zero")
        if daily_limit > budget:
            errors.append("CapitalPolicy.daily_loss_limit must not exceed budget_amount")
        if weekly_limit <= 0:
            errors.append("CapitalPolicy.weekly_loss_limit must be greater than zero")
        if weekly_limit > budget:
            errors.append("CapitalPolicy.weekly_loss_limit must not exceed budget_amount")
        if daily_limit > weekly_limit:
            errors.append("CapitalPolicy.daily_loss_limit must not exceed weekly_loss_limit")
        if max_drawdown <= 0 or max_drawdown > 1:
            errors.append("CapitalPolicy.max_drawdown_fraction must be greater than zero and at most one")

        if not isinstance(self.venue_constraints_snapshot, Mapping) or not self.venue_constraints_snapshot:
            errors.append("CapitalPolicy.venue_constraints_snapshot must not be empty")

        if not isinstance(self.allocations, Mapping):
            errors.append("CapitalPolicy.allocations must be a mapping")
            return errors

        allocation_total = Decimal("0")
        for strategy_id, amount in self.allocations.items():
            if not isinstance(strategy_id, str) or not strategy_id.strip():
                errors.append("CapitalPolicy.allocations keys must be non-empty strategy ids")
            if not _is_exact_amount(amount):
                errors.append(f"CapitalPolicy.allocations[{strategy_id!r}] must be a finite Decimal")
                continue
            if amount <= 0:
                errors.append(f"CapitalPolicy.allocations[{strategy_id!r}] must be greater than zero")
            if amount > max_per_strategy:
                errors.append(f"CapitalPolicy.allocations[{strategy_id!r}] exceeds max_per_strategy")
            allocation_total += amount
        if allocation_total + reserved > budget:
            errors.append("CapitalPolicy allocations plus reserved_amount must not exceed budget_amount")

        return errors

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        for name in _AMOUNT_FIELDS:
            data[name] = str(getattr(self, name))
        data["allocations"] = {str(key): str(value) for key, value in self.allocations.items()}
        return data

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> CapitalPolicy:
        if not isinstance(data, Mapping):
            raise TypeError("CapitalPolicy payload must be a mapping")
        try:
            parsed = {name: _parse_decimal(data.get(name)) for name in _AMOUNT_FIELDS}
            raw_allocations = data.get("allocations") or {}
            if not isinstance(raw_allocations, Mapping):
                raise TypeError("allocations must be a mapping")
            allocations = {str(key): _parse_decimal(value) for key, value in raw_allocations.items()}
        except (InvalidOperation, TypeError, ValueError) as exc:
            raise ValueError(f"CapitalPolicy contains invalid decimal values: {exc}") from exc
        return cls(
            policy_id=data.get("policy_id", ""),
            version=data.get("version", ""),
            budget_currency=data.get("budget_currency", ""),
            scope=data.get("scope", ""),
            source_type=data.get("source_type", ""),
            limits_version=data.get("limits_version", ""),
            venue_constraints_snapshot=dict(data.get("venue_constraints_snapshot") or {}),
            created_by=data.get("created_by", ""),
            approved_at=data.get("approved_at", ""),
            source_account_ref=data.get("source_account_ref", ""),
            allocations=allocations,
            **parsed,
        )
