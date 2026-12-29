"""Provider capability policy for OWNEX Prediction Intelligence.

Market visibility and order execution are separate capabilities. No provider
in this release may place orders or move funds.
"""

from __future__ import annotations

from typing import Any

PROVIDER_POLICIES: tuple[dict[str, Any], ...] = (
    {
        "id": "polymarket",
        "mode": "ARCHIVE_ONLY",
        "public_data_read": False,
        "adapter_implemented": False,
        "live_orders_enabled": False,
        "legal_review_required": True,
        "reason": "Solo investigación histórica; ejecución deshabilitada para Argentina.",
    },
    {
        "id": "kalshi",
        "mode": "BLOCKED_PENDING_REVIEW",
        "public_data_read": False,
        "adapter_implemented": False,
        "live_orders_enabled": False,
        "legal_review_required": True,
        "reason": "Sin conexión activa ni ejecución; requiere revisión legal y de elegibilidad.",
    },
    {
        "id": "limitless",
        "mode": "READ_ONLY_PENDING_REVIEW",
        "public_data_read": False,
        "adapter_implemented": True,
        "live_orders_enabled": False,
        "legal_review_required": True,
        "reason": "Adapter CLOB público implementado, pero bloqueado hasta revisión legal argentina y permiso READ_ONLY explícito.",
    },
    {
        "id": "predict_fun",
        "mode": "READ_ONLY_PENDING_REVIEW",
        "public_data_read": False,
        "adapter_implemented": False,
        "live_orders_enabled": False,
        "legal_review_required": True,
        "reason": "Sin adapter activo; requiere revisión legal y de elegibilidad argentina.",
    },
    {
        "id": "opinion",
        "mode": "READ_ONLY_PENDING_REVIEW",
        "public_data_read": False,
        "adapter_implemented": False,
        "live_orders_enabled": False,
        "legal_review_required": True,
        "reason": "Sin adapter activo; requiere revisión legal y de elegibilidad argentina.",
    },
    {
        "id": "manifold",
        "mode": "PLAY_MONEY_RESEARCH_ONLY",
        "public_data_read": False,
        "adapter_implemented": False,
        "live_orders_enabled": False,
        "legal_review_required": False,
        "reason": "Solo investigación con moneda de juego sin valor de retiro.",
    },
    {
        "id": "metaculus",
        "mode": "FORECASTING_ONLY",
        "public_data_read": False,
        "adapter_implemented": False,
        "live_orders_enabled": False,
        "legal_review_required": False,
        "reason": "Forecasting y calibración; sin operaciones de mercado habilitadas.",
    },
)

LIVE_ORDER_ENABLED = False
FUNDS_TRANSFER_ENABLED = False
WITHDRAW_ENABLED = False


def list_provider_policies() -> list[dict[str, Any]]:
    """Return defensive copies for API and UI consumers."""
    return [dict(item) for item in PROVIDER_POLICIES]
