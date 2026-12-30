"""Deterministic, paper-only prediction-market strategy calculators.

Inputs are explicit snapshots supplied by a caller. This module does not
connect to venues, create orders, custody funds, or infer missing fee data.
All money and price calculations use Decimal.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

ZERO = Decimal("0")
ONE = Decimal("1")
BPS = Decimal("10000")
MONEY_QUANTUM = Decimal("0.00000001")
MAX_PAPER_CAPITAL_USD = Decimal("5.00")
DEFAULT_PAPER_BUDGET_USD = Decimal("2.00")
MAX_SNAPSHOT_AGE_SECONDS = 300
FUTURE_CLOCK_TOLERANCE_SECONDS = 5


def _decimal(value: Any, field: str) -> Decimal:
    try:
        result = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(f"{field} must be a finite decimal") from exc
    if not result.is_finite():
        raise ValueError(f"{field} must be a finite decimal")
    return result


def _money(value: Decimal) -> str:
    return format(value.quantize(MONEY_QUANTUM, rounding=ROUND_HALF_UP), "f")


def _snapshot_age(captured_at: datetime, now: datetime | None = None) -> tuple[bool, str, float]:
    if not isinstance(captured_at, datetime) or captured_at.tzinfo is None or captured_at.utcoffset() is None:
        return False, "INVALID_TIMESTAMP", 0.0
    current = now or datetime.now(UTC)
    if current.tzinfo is None or current.utcoffset() is None:
        current = current.replace(tzinfo=UTC)
    age = (current - captured_at.astimezone(UTC)).total_seconds()
    if age < -FUTURE_CLOCK_TOLERANCE_SECONDS:
        return False, "FUTURE_SNAPSHOT", age
    if age > MAX_SNAPSHOT_AGE_SECONDS:
        return False, "STALE_SNAPSHOT", age
    return True, "FRESH", age


def _walk_asks(levels: list[dict[str, Any]], desired_quantity: Decimal) -> tuple[Decimal, Decimal]:
    """Consume ask depth, returning filled contracts and quote notional."""
    remaining = max(ZERO, desired_quantity)
    filled = ZERO
    notional = ZERO
    normalized: list[tuple[Decimal, Decimal]] = []
    for index, level in enumerate(levels):
        price = _decimal(level.get("price"), f"asks[{index}].price")
        size = _decimal(level.get("size"), f"asks[{index}].size")
        if price <= ZERO or price >= ONE or size <= ZERO:
            raise ValueError("Book prices must be between 0 and 1 and sizes must be positive")
        normalized.append((price, size))

    for price, available in sorted(normalized, key=lambda item: item[0]):
        if remaining <= ZERO:
            break
        take = min(remaining, available)
        filled += take
        notional += take * price
        remaining -= take
    return filled, notional


def _complete_set_at_quantity(
    quantity: Decimal,
    yes_asks: list[dict[str, Any]],
    no_asks: list[dict[str, Any]],
    yes_fill_ratio: Decimal,
    no_fill_ratio: Decimal,
    fee_rate_bps: Decimal,
    gas_usd: Decimal,
) -> dict[str, Decimal]:
    yes_filled, yes_notional = _walk_asks(yes_asks, quantity * yes_fill_ratio)
    no_filled, no_notional = _walk_asks(no_asks, quantity * no_fill_ratio)
    gross = yes_notional + no_notional
    fees = gross * fee_rate_bps / BPS
    matched = min(yes_filled, no_filled)
    gas = gas_usd if yes_filled > ZERO or no_filled > ZERO else ZERO
    spent = gross + fees + gas
    payout = matched
    return {
        "yes_filled": yes_filled,
        "no_filled": no_filled,
        "yes_notional": yes_notional,
        "no_notional": no_notional,
        "gross": gross,
        "fees": fees,
        "gas": gas,
        "spent": spent,
        "matched": matched,
        "unhedged": abs(yes_filled - no_filled),
        "payout": payout,
        "net": payout - spent,
    }


def simulate_complete_set(payload: dict[str, Any], now: datetime | None = None) -> dict[str, Any]:
    """Model independent YES/NO fills; unmatched inventory receives zero value."""
    captured_at = payload.get("captured_at")
    valid_time, time_status, age = _snapshot_age(captured_at, now)
    if not valid_time:
        return {
            "strategy": "complete_set_arbitrage",
            "status": time_status,
            "eligible_for_paper_backtest": False,
            "live_order_enabled": False,
            "snapshot_age_seconds": round(age, 3),
            "message": "Snapshot inválido o vencido: no se calcula una oportunidad.",
        }

    requested = _decimal(payload.get("requested_quantity"), "requested_quantity")
    budget = _decimal(payload.get("budget_usd", DEFAULT_PAPER_BUDGET_USD), "budget_usd")
    fee_rate = _decimal(payload.get("fee_rate_bps"), "fee_rate_bps")
    gas = _decimal(payload.get("gas_usd"), "gas_usd")
    yes_ratio = _decimal(payload.get("yes_fill_ratio"), "yes_fill_ratio")
    no_ratio = _decimal(payload.get("no_fill_ratio"), "no_fill_ratio")
    if requested <= ZERO or budget <= ZERO or budget > MAX_PAPER_CAPITAL_USD:
        raise ValueError(f"budget_usd must be greater than 0 and no more than {_money(MAX_PAPER_CAPITAL_USD)}")
    if fee_rate < ZERO or fee_rate > Decimal("5000") or gas < ZERO:
        raise ValueError("Fee and gas assumptions must be non-negative and within supported bounds")
    if yes_ratio < ZERO or yes_ratio > ONE or no_ratio < ZERO or no_ratio > ONE:
        raise ValueError("Independent fill ratios must be between 0 and 1")

    yes_asks = payload.get("yes_asks") or []
    no_asks = payload.get("no_asks") or []
    if not yes_asks or not no_asks:
        return {
            "strategy": "complete_set_arbitrage",
            "status": "MISSING_ORDER_BOOK",
            "eligible_for_paper_backtest": False,
            "live_order_enabled": False,
            "message": "Se necesitan asks observados para YES y NO.",
        }

    # Binary search the largest modeled quantity within the virtual budget.
    low, high = ZERO, requested
    best: dict[str, Decimal] | None = None
    for _ in range(64):
        candidate = (low + high) / Decimal("2")
        modeled = _complete_set_at_quantity(candidate, yes_asks, no_asks, yes_ratio, no_ratio, fee_rate, gas)
        if modeled["spent"] <= budget:
            low = candidate
            best = modeled
        else:
            high = candidate
    if best is None:
        best = _complete_set_at_quantity(ZERO, yes_asks, no_asks, yes_ratio, no_ratio, fee_rate, gas)

    fee_verified = bool(payload.get("fee_schedule_verified", False))
    gas_verified = bool(payload.get("gas_estimate_verified", False))
    costs_verified = fee_verified and gas_verified
    has_unhedged = best["unhedged"] > MONEY_QUANTUM
    has_fills = best["yes_filled"] > ZERO or best["no_filled"] > ZERO

    if not has_fills:
        status = "NO_FILL_WITHIN_BUDGET"
    elif has_unhedged:
        status = "UNHEDGED_LEG_RISK"
    elif not costs_verified:
        status = "UNVERIFIED_COSTS"
    elif best["net"] > ZERO:
        status = "POSITIVE_NET_EDGE_PAPER_ONLY"
    else:
        status = "NO_EDGE_AFTER_COSTS"

    return {
        "strategy": "complete_set_arbitrage",
        "status": status,
        "provider": str(payload.get("source_provider", "manual_snapshot")),
        "snapshot_id": str(payload.get("snapshot_id", "")),
        "source_snapshot_sha256": str(payload.get("source_snapshot_sha256", "")),
        "source_timestamp_status": str(payload.get("source_timestamp_status", "USER_SUPPLIED_TIMESTAMP")),
        "source_freshness": str(payload.get("source_freshness", "UNKNOWN")),
        "market_id": str(payload.get("market_id", "")),
        "captured_at": captured_at.isoformat(),
        "snapshot_age_seconds": round(age, 3),
        "requested_quantity": _money(requested),
        "budget_usd": _money(budget),
        "modeled_quantity_within_budget": _money(low),
        "yes_filled_quantity": _money(best["yes_filled"]),
        "no_filled_quantity": _money(best["no_filled"]),
        "matched_complete_sets": _money(best["matched"]),
        "unhedged_quantity": _money(best["unhedged"]),
        "yes_cost_usd": _money(best["yes_notional"]),
        "no_cost_usd": _money(best["no_notional"]),
        "gross_cost_usd": _money(best["gross"]),
        "fees_usd": _money(best["fees"]),
        "gas_usd": _money(best["gas"]),
        "total_cash_outlay_usd": _money(best["spent"]),
        "payout_assumption_usd": _money(best["payout"]),
        "net_if_complete_sets_redeem_usd": _money(best["net"]),
        "fee_schedule_verified": fee_verified,
        "gas_estimate_verified": gas_verified,
        "costs_verified": costs_verified,
        "fill_ratios_are_assumptions": True,
        "unhedged_inventory_credited": False,
        "eligible_for_paper_backtest": (
            status == "POSITIVE_NET_EDGE_PAPER_ONLY"
            and costs_verified
            and best["matched"] > ZERO
            and not has_unhedged
        ),
        "live_order_enabled": False,
        "note": (
            "YES y NO se modelan como piernas independientes; no se presupone atomicidad FOK. "
            "El inventario sin cobertura recibe valor cero en el cálculo conservador. "
            "El pago de 1 USD por conjunto completo es un supuesto del modelo."
        ),
    }


def simulate_market_making(payload: dict[str, Any], now: datetime | None = None) -> dict[str, Any]:
    """Calculate market-maker economics from explicitly supplied fills/replay data."""
    captured_at = payload.get("captured_at")
    valid_time, time_status, age = _snapshot_age(captured_at, now)
    if not valid_time:
        return {
            "strategy": "market_making",
            "status": time_status,
            "eligible_for_paper_backtest": False,
            "live_order_enabled": False,
            "snapshot_age_seconds": round(age, 3),
            "message": "Snapshot inválido o vencido: no se calcula una oportunidad.",
        }

    notional = _decimal(payload.get("filled_notional_usd"), "filled_notional_usd")
    spread = _decimal(payload.get("round_trip_spread_bps"), "round_trip_spread_bps")
    fee = _decimal(payload.get("total_fee_bps"), "total_fee_bps")
    rebate = _decimal(payload.get("rebate_bps"), "rebate_bps")
    adverse = _decimal(payload.get("adverse_selection_bps"), "adverse_selection_bps")
    gas = _decimal(payload.get("gas_usd"), "gas_usd")
    if notional <= ZERO or notional > MAX_PAPER_CAPITAL_USD:
        raise ValueError(f"filled_notional_usd must be greater than 0 and no more than {_money(MAX_PAPER_CAPITAL_USD)}")
    if min(spread, fee, rebate, adverse, gas) < ZERO or max(spread, fee, rebate, adverse) > Decimal("5000"):
        raise ValueError("Spread, fees, rebates, adverse selection and gas must be within supported non-negative bounds")

    gross = notional * spread / BPS
    fees = notional * fee / BPS
    rewards = notional * rebate / BPS
    adverse_cost = notional * adverse / BPS
    net = gross - fees + rewards - adverse_cost - gas

    fee_verified = bool(payload.get("fee_schedule_verified", False))
    rebate_verified = bool(payload.get("rebate_schedule_verified", False))
    gas_verified = bool(payload.get("gas_estimate_verified", False))
    costs_verified = fee_verified and rebate_verified and gas_verified
    evidence_kind = str(payload.get("evidence_kind", "ASSUMPTION")).upper()
    evidence_reference = str(payload.get("evidence_reference", "")).strip()
    replay_reference_supplied = evidence_kind == "REPLAY_OBSERVED" and bool(evidence_reference)

    # A text reference supplied by a caller is not proof that a replay was
    # captured, immutable, complete, or independently verified. This release
    # intentionally cannot qualify maker results as observed performance.
    if not replay_reference_supplied:
        status = "ASSUMPTION_ONLY"
        evidence_status = "ASSUMPTION"
    elif not costs_verified:
        status = "UNVERIFIED_COSTS"
        evidence_status = "USER_SUPPLIED_REFERENCE_NOT_VERIFIED"
    else:
        status = "REPLAY_REFERENCE_UNVERIFIED"
        evidence_status = "USER_SUPPLIED_REFERENCE_NOT_VERIFIED"

    return {
        "strategy": "market_making",
        "status": status,
        "provider": "manual_snapshot",
        "market_id": str(payload.get("market_id", "")),
        "captured_at": captured_at.isoformat(),
        "snapshot_age_seconds": round(age, 3),
        "filled_notional_usd": _money(notional),
        "round_trip_spread_bps": _money(spread),
        "gross_spread_capture_usd": _money(gross),
        "total_fee_bps": _money(fee),
        "fees_usd": _money(fees),
        "rebate_bps": _money(rebate),
        "rebates_usd": _money(rewards),
        "adverse_selection_bps": _money(adverse),
        "adverse_selection_cost_usd": _money(adverse_cost),
        "gas_usd": _money(gas),
        "net_paper_pnl_usd": _money(net),
        "fee_schedule_verified": fee_verified,
        "rebate_schedule_verified": rebate_verified,
        "gas_estimate_verified": gas_verified,
        "costs_verified": costs_verified,
        "evidence_kind": evidence_kind,
        "evidence_reference_present": bool(evidence_reference),
        "evidence_status": evidence_status,
        "eligible_for_paper_backtest": False,
        "live_order_enabled": False,
        "note": "El cálculo usa fills/markout suministrados. Una hipótesis nunca se presenta como resultado observado.",
    }
