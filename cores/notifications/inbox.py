"""Persistent in-app notification inbox — Notification Engine v1.

Bridges the EventBus into the ``notifications`` table so the Workspace UI
(and later OWNEX Remote Android / Wear OS) can read a durable inbox even
when no browser is open. In-app only: no email/Telegram/Discord/FCM/push.

Event types are mapped to inbox categories by prefix. Only "key" events
reach the inbox: types matching the category map, or any event classified
``critical``/``high`` priority (captured under ``sistema``). Everything
else is ignored to keep the inbox signal-high.

Dedupe: identical events (same category + type + title + body) within
``DEDUPE_WINDOW`` are collapsed into the existing entry.
"""

from __future__ import annotations

import hashlib
import logging
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from cores.events.event_bus import EventBus

logger = logging.getLogger("ownex.notifications.inbox")

DEDUPE_WINDOW = timedelta(minutes=5)
_INBOX_PRIORITY = {"critical", "high"}


class InboxCategory(StrEnum):
    EARN = "earn"
    PAGOS = "pagos"
    INVEST = "invest"
    WALLETS = "wallets"
    RIESGO = "riesgo"
    CONECTORES = "conectores"
    SISTEMA = "sistema"
    DEVIN = "devin"
    SEGURIDAD = "seguridad"
    HUMAN_GATE = "human_gate"


# Ordered: first prefix match wins. Checked against event_type.lower().
_EVENT_CATEGORY_PREFIXES: tuple[tuple[str, InboxCategory], ...] = (
    ("human_gate", InboxCategory.HUMAN_GATE),
    ("approval", InboxCategory.HUMAN_GATE),
    ("security", InboxCategory.SEGURIDAD),
    ("credential", InboxCategory.SEGURIDAD),
    ("payout", InboxCategory.PAGOS),
    ("payment", InboxCategory.PAGOS),
    ("revenue", InboxCategory.PAGOS),
    ("withdraw", InboxCategory.PAGOS),
    ("income", InboxCategory.PAGOS),
    ("report", InboxCategory.PAGOS),
    ("invest", InboxCategory.INVEST),
    ("crypto", InboxCategory.INVEST),
    ("defi", InboxCategory.INVEST),
    ("portfolio", InboxCategory.INVEST),
    ("trading", InboxCategory.INVEST),
    ("atlas", InboxCategory.INVEST),
    ("odyssey", InboxCategory.INVEST),
    ("wallet", InboxCategory.WALLETS),
    ("devin", InboxCategory.DEVIN),
    ("agent", InboxCategory.DEVIN),
    ("opportunity", InboxCategory.EARN),
    ("workbank", InboxCategory.EARN),
    ("bounty", InboxCategory.EARN),
    ("earn", InboxCategory.EARN),
    ("job", InboxCategory.EARN),
    ("connection", InboxCategory.CONECTORES),
    ("connector", InboxCategory.CONECTORES),
    ("sync", InboxCategory.CONECTORES),
    ("risk", InboxCategory.RIESGO),
    ("vuln", InboxCategory.RIESGO),
    ("finding", InboxCategory.RIESGO),
    ("exploit", InboxCategory.RIESGO),
    ("system", InboxCategory.SISTEMA),
    ("scheduler", InboxCategory.SISTEMA),
    ("health", InboxCategory.SISTEMA),
    ("scan", InboxCategory.SISTEMA),
)

_SEVERITY_BY_PRIORITY = {
    "critical": "critical",
    "high": "warning",
    "medium": "info",
    "low": "info",
}


def classify_event(event_type: str, priority: str = "medium") -> InboxCategory | None:
    """Map an EventBus event type to an inbox category.

    Returns ``None`` for unmapped low/medium events (noise filter). Unmapped
    critical/high events fall back to ``sistema`` so nothing important is lost.
    """
    et = event_type.lower()
    for prefix, category in _EVENT_CATEGORY_PREFIXES:
        if et.startswith(prefix):
            return category
    if priority in _INBOX_PRIORITY:
        return InboxCategory.SISTEMA
    return None


def _dedup_key(category: str, event_type: str, title: str, body: str) -> str:
    raw = f"{category}:{event_type}:{title}:{body}"
    return hashlib.sha1(raw.encode()).hexdigest()[:24]


def _extract_text(payload: dict[str, Any], event_type: str) -> tuple[str, str, str | None]:
    title = str(payload.get("title") or payload.get("name") or event_type)
    body = str(payload.get("message") or payload.get("body") or payload.get("description") or payload.get("detail") or "")
    if not body:
        # Compact fallback: show the most informative scalar fields.
        parts = [f"{k}={v}" for k, v in payload.items() if k not in ("_priority", "priority") and isinstance(v, (str, int, float, bool))]
        body = "; ".join(parts[:6])
    link = payload.get("link") or payload.get("ui_path") or payload.get("url")
    return title[:200], body[:2000], str(link) if link else None


def create_inbox_entry(
    *,
    category: str,
    severity: str = "info",
    title: str,
    body: str = "",
    link: str | None = None,
    notification_type: str = "eventbus",
    priority: str = "medium",
    dedup_key: str | None = None,
) -> int | None:
    """Persist one inbox entry. Returns the row id, or None when deduplicated."""
    from database.db import SessionLocal
    from database.models import Notification

    session = SessionLocal()
    try:
        if dedup_key:
            # Compare in Python: created_at is stored naive-UTC on SQLite and
            # tz-aware elsewhere, so a SQL cutoff comparison is not portable.
            cutoff = datetime.now(UTC)
            for row in session.query(Notification).filter(Notification.dedup_key == dedup_key).all():
                ts = row.created_at
                if ts is None:
                    continue
                if ts.tzinfo is None:
                    ts = ts.replace(tzinfo=UTC)
                if ts >= cutoff - DEDUPE_WINDOW:
                    return None

        row = Notification(
            notification_type=notification_type,
            title=title,
            message=body,
            severity=severity,
            priority=priority,
            dedup_key=dedup_key,
            is_read="false",
            delivered_via="inbox",
            category=category,
            archived="false",
            pinned="false",
            link=link,
        )
        session.add(row)
        session.commit()
        return row.id
    except Exception as exc:
        session.rollback()
        logger.warning("Inbox entry failed (%s): %s", category, exc)
        return None
    finally:
        session.close()


def record_event(event_type: str, **payload: Any) -> int | None:
    """EventBus handler: classify, dedupe and persist an inbox entry."""
    priority = str(payload.pop("priority", "medium"))
    category = classify_event(event_type, priority)
    if category is None:
        return None
    title, body, link = _extract_text(payload, event_type)
    key = _dedup_key(category.value, event_type, title, body)
    return create_inbox_entry(
        category=category.value,
        severity=_SEVERITY_BY_PRIORITY.get(priority, "info"),
        title=title,
        body=body,
        link=link,
        notification_type=event_type,
        priority=priority,
        dedup_key=key,
    )


def subscribe_inbox(bus: EventBus) -> Any:
    """Subscribe the inbox to every EventBus event (wildcard)."""

    def _handler(event_type: str, **payload: Any) -> None:
        try:
            record_event(event_type, **payload)
        except Exception as exc:
            logger.debug("Inbox handler error on %s: %s", event_type, exc)

    return bus.subscribe("*", _handler)
