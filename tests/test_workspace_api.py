"""Tests for the /api/workspace facade router.

Bare-app mount with require_session overridden — same pattern as
test_workbank.py. All endpoints are read-only except notification actions,
which run against the isolated test DB.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.middleware.session_auth import require_session
from api.routers.workspace import AgentChatAttachment, _build_chat_user_message, router
from database.db import SessionLocal, init_db
from database.models import Notification

app = FastAPI()
app.include_router(router)
app.dependency_overrides[require_session] = lambda: {"device_id": "test", "user_id": None, "data": {}}
client = TestClient(app)


@pytest.fixture(scope="module", autouse=True)
def _ensure_tables() -> None:
    init_db()


class TestWorkspaceHealth:
    def test_health_shape(self) -> None:
        r = client.get("/api/workspace/health")
        assert r.status_code == 200
        data = r.json()
        assert data["api"] == "ok"
        assert "eventbus" in data
        assert "scheduler" in data
        assert "workbank_count" in data


class TestEarnFacade:
    def test_sources_shape(self) -> None:
        r = client.get("/api/workspace/earn/sources")
        assert r.status_code == 200
        data = r.json()
        assert "sources" in data and "total" in data
        for s in data["sources"]:
            assert {"name", "category", "status", "origin", "url"} <= set(s)
        catalog = [s for s in data["sources"] if s["origin"] == "catalog"]
        for s in catalog:
            assert {"description", "apply_method", "quality_score", "tags"} <= set(s)

    def test_workbank_shape(self) -> None:
        r = client.get("/api/workspace/earn/workbank")
        assert r.status_code == 200
        data = r.json()
        assert "counts_by_status" in data
        assert "items" in data
        assert "total" in data
        assert "quarantined" in data
        # quarantined items must not appear as actionable items
        qids = {q["id"] for q in data["quarantined"]["items"]}
        assert not any(i.get("id") in qids for i in data["items"])
        # include_quarantined returns full records
        r2 = client.get("/api/workspace/earn/workbank", params={"include_quarantined": "true"})
        assert r2.status_code == 200
        full = r2.json()["quarantined"]["items"]
        if full:
            assert all("quarantine" in i and "reason" in i["quarantine"] for i in full)

    def test_opportunities_shape(self) -> None:
        r = client.get("/api/workspace/earn/opportunities", params={"limit": 10})
        assert r.status_code == 200
        data = r.json()
        assert "opportunities" in data and "per_source" in data
        for opp in data["opportunities"]:
            assert "source" in opp

    def test_income_shape(self) -> None:
        r = client.get("/api/workspace/earn/income")
        assert r.status_code == 200
        data = r.json()
        assert "generated_at" in data
        if "workbank" in data:
            assert "by_status" in data["workbank"]
            assert "reward_by_currency" in data["workbank"]

    def test_next_action_shape(self) -> None:
        r = client.get("/api/workspace/earn/next-action")
        assert r.status_code == 200
        data = r.json()
        assert "generated_at" in data
        assert "action" in data or "reason" in data

    def test_workbank_guide_404(self) -> None:
        r = client.get("/api/workspace/earn/workbank/nonexistent-item/guide")
        assert r.status_code == 404

    def test_workbank_guide_shape(self) -> None:
        wb = client.get("/api/workspace/earn/workbank").json()
        items = [i for i in wb.get("items", []) if i.get("id")]
        if not items:
            pytest.skip("workbank empty")
        r = client.get(f"/api/workspace/earn/workbank/{items[0]['id']}/guide")
        assert r.status_code == 200
        data = r.json()
        assert {"steps", "progress", "where_to_go"} <= set(data)
        for s in data["steps"]:
            assert {"id", "status"} <= set(s)


class TestInvestFacade:
    def test_summary_shape(self) -> None:
        r = client.get("/api/workspace/invest/summary")
        assert r.status_code == 200
        data = r.json()
        assert "accounts" in data and "errors" in data
        for card in data["accounts"]:
            assert "name" in card and "provenance" in card

    def test_trades_shape(self) -> None:
        r = client.get("/api/workspace/invest/trades")
        assert r.status_code == 200
        data = r.json()
        assert "status" in data and "metrics" in data and "errors" in data
        assert "events" in data and "provenance" in data

    def test_risk_shape(self) -> None:
        r = client.get("/api/workspace/invest/risk")
        assert r.status_code == 200
        data = r.json()
        assert "exposure" in data and "config" in data and "errors" in data

    def test_lab_shape(self) -> None:
        r = client.get("/api/workspace/invest/lab")
        assert r.status_code == 200
        data = r.json()
        assert data["loop_implemented"] is False
        assert "capabilities" in data and "strategies" in data
        assert "adapters_registered" in data["capabilities"]


class TestAgentsViewsFacade:
    def test_sessions_shape(self) -> None:
        r = client.get("/api/workspace/agents/sessions")
        assert r.status_code == 200
        data = r.json()
        assert "sessions" in data and "errors" in data
        for s in data["sessions"]:
            assert "kind" in s and "name" in s and "status" in s

    def test_queue_shape(self) -> None:
        r = client.get("/api/workspace/agents/queue")
        assert r.status_code == 200
        data = r.json()
        assert "counts" in data and "items" in data and "total" in data

    def test_activity_shape(self) -> None:
        r = client.get("/api/workspace/agents/activity", params={"lines": 5})
        assert r.status_code == 200
        data = r.json()
        assert "feeds" in data
        for f in data["feeds"]:
            assert "source" in f and "entries" in f


class TestAgentsFacade:
    def test_overview_shape(self) -> None:
        r = client.get("/api/workspace/agents/overview")
        assert r.status_code == 200
        data = r.json()
        assert "devin" in data
        assert "errors" in data

    def test_devin_tasks_shape(self) -> None:
        r = client.get("/api/workspace/agents/devin/tasks", params={"limit": 5})
        assert r.status_code == 200
        data = r.json()
        assert "tasks" in data and "total" in data

    def test_devin_models_shape(self) -> None:
        r = client.get("/api/workspace/agents/devin/models")
        assert r.status_code == 200
        data = r.json()
        assert "models" in data and "command_types" in data
        assert len(data["models"]) > 0

    def test_chat_rejects_empty(self) -> None:
        r = client.post("/api/workspace/agents/chat", json={"message": "   "})
        assert r.status_code == 400

    def test_chat_stream_rejects_empty(self) -> None:
        r = client.post("/api/workspace/agents/chat/stream", json={"message": ""})
        assert r.status_code == 400

    def test_chat_manifest_includes_code_document_and_log(self) -> None:
        manifest = _build_chat_user_message(
            "Revisá esto",
            [
                AgentChatAttachment(name="app.py", mime_type="text/x-python", content="print('hola')"),
                AgentChatAttachment(name="informe.md", mime_type="text/markdown", content="# Informe"),
                AgentChatAttachment(name="server.log", mime_type="text/plain", content="ERROR 500"),
            ],
        )
        assert "Adjuntos del usuario (3)" in manifest
        assert "código: app.py" in manifest
        assert "documento: informe.md" in manifest
        assert "log: server.log" in manifest
        assert "print('hola')" in manifest

    def test_chat_manifest_image_travels_as_base64_metadata(self) -> None:
        manifest = _build_chat_user_message(
            "Mirá la captura",
            [AgentChatAttachment(name="captura.png", mime_type="image/png", content="iVBORw0KGgo=", encoding="base64")],
        )
        assert "imagen: captura.png" in manifest
        assert "Contenido base64 adjunto" in manifest

    def test_chat_endpoint_serializes_attachments_for_provider(self, monkeypatch: pytest.MonkeyPatch) -> None:
        captured: dict[str, object] = {}

        class FakeRouter:
            async def route(self, *, task_type: str, messages: list[dict[str, str]]) -> SimpleNamespace:
                captured["messages"] = messages
                return SimpleNamespace(content="ok", provider="fake", model="m", duration_ms=1, error=None)

        import core.copilot.providers.router as provider_router

        monkeypatch.setattr(provider_router, "get_provider_router", lambda: FakeRouter())
        r = client.post(
            "/api/workspace/agents/chat",
            json={
                "message": "Analizá el log",
                "attachments": [{"name": "app.log", "mime_type": "text/plain", "content": "TRACE ok"}],
            },
        )
        assert r.status_code == 200
        assert r.json()["response"] == "ok"
        messages = captured["messages"]
        assert isinstance(messages, list)
        assert "TRACE ok" in messages[-1]["content"]
        assert messages[-1]["content"].startswith("Analizá el log")


class TestRemoteFacade:
    def test_overview_shape(self) -> None:
        r = client.get("/api/workspace/remote/overview")
        assert r.status_code == 200
        data = r.json()
        assert {"sessions", "session_count", "commands", "pending_commands", "errors"} <= set(data)
        for s in data["sessions"]:
            assert {"id", "device_id", "last_activity"} <= set(s)
        for c in data["commands"]:
            assert {"id", "status", "risk_level"} <= set(c)

    def test_overview_limit(self) -> None:
        r = client.get("/api/workspace/remote/overview", params={"limit": 5})
        assert r.status_code == 200
        assert len(r.json()["commands"]) <= 5


class TestManageFacade:
    def test_summary_shape(self) -> None:
        r = client.get("/api/workspace/manage/summary")
        assert r.status_code == 200
        data = r.json()
        assert "generated_at" in data and "errors" in data

    def test_transactions_shape(self) -> None:
        r = client.get("/api/workspace/manage/transactions", params={"limit": 5})
        assert r.status_code == 200
        data = r.json()
        assert "transactions" in data and "total" in data

    def test_budgets_shape(self) -> None:
        r = client.get("/api/workspace/manage/budgets")
        assert r.status_code == 200
        assert "budgets" in r.json()

    def test_ledger_shape(self) -> None:
        r = client.get("/api/workspace/manage/ledger", params={"limit": 5})
        assert r.status_code == 200
        data = r.json()
        assert "entries" in data and "total" in data
        assert len(data["entries"]) <= 5
        for entry in data["entries"]:
            assert {"id", "event", "amount", "currency", "timestamp"} <= set(entry)

    def test_capital_shape(self) -> None:
        r = client.get("/api/workspace/manage/capital")
        assert r.status_code == 200
        data = r.json()
        assert {"generated_at", "snapshot", "errors"} <= set(data)
        for key in ("runway", "risk", "allocation", "forecast", "diversification"):
            assert key in data
        # inf/nan must never leak into the JSON payload
        assert "Infinity" not in r.text and "NaN" not in r.text

    def test_financial_hub_shape(self) -> None:
        r = client.get("/api/workspace/manage/financial-hub")
        assert r.status_code == 200
        data = r.json()
        assert {"generated_at", "errors", "kyc", "documents", "tax", "verification"} <= set(data)

    def test_financial_hub_document_404(self) -> None:
        r = client.post("/api/workspace/manage/financial-hub/documents/99999999/complete")
        assert r.status_code == 404

    def test_budget_rejects_unknown_category(self) -> None:
        r = client.post("/api/workspace/manage/budgets", json={"category": "bogus", "allocated": "10"})
        assert r.status_code == 422

    def test_budget_rejects_invalid_amount(self) -> None:
        r = client.post("/api/workspace/manage/budgets", json={"category": "food", "allocated": "abc"})
        assert r.status_code == 422
        r = client.post("/api/workspace/manage/budgets", json={"category": "food", "allocated": "-1"})
        assert r.status_code == 422

    def test_budget_rejects_invalid_period(self) -> None:
        r = client.post(
            "/api/workspace/manage/budgets",
            json={"category": "food", "allocated": "10", "period": "daily"},
        )
        assert r.status_code == 422

    def test_budget_create_and_list(self, tmp_path, monkeypatch) -> None:
        from cores.finance import store as finance_store

        monkeypatch.setattr(finance_store, "_store", finance_store.FinanceStore(tmp_path / "finance"))

        r = client.post(
            "/api/workspace/manage/budgets",
            json={"category": "food", "allocated": "250.50", "period": "monthly"},
        )
        assert r.status_code == 200
        budget = r.json()["budget"]
        assert budget["category"] == "food"
        assert float(budget["allocated"]) == 250.50

        listing = client.get("/api/workspace/manage/budgets").json()["budgets"]
        assert any(b["category"] == "food" for b in listing)


class TestNotificationsFacade:
    @pytest.fixture()
    def notification_id(self) -> int:
        session = SessionLocal()
        try:
            n = Notification(
                notification_type="test",
                title="test notif",
                message="workspace test",
                category="sistema",
                is_read="false",
                archived="false",
                pinned="false",
            )
            session.add(n)
            session.commit()
            return n.id
        finally:
            session.close()

    def test_list_shape(self) -> None:
        r = client.get("/api/workspace/notifications")
        assert r.status_code == 200
        data = r.json()
        assert "notifications" in data and "total" in data
        for n in data["notifications"]:
            assert {"id", "category", "read", "archived", "pinned"} <= set(n)

    def test_invalid_category_422(self) -> None:
        r = client.get("/api/workspace/notifications", params={"category": "bogus"})
        assert r.status_code == 422

    def test_read_archive_pin_actions(self, notification_id: int) -> None:
        r = client.post(f"/api/workspace/notifications/{notification_id}/read")
        assert r.status_code == 200
        assert r.json()["read"] is True

        r = client.post(f"/api/workspace/notifications/{notification_id}/pin")
        assert r.status_code == 200
        assert r.json()["pinned"] is True

        r = client.post(f"/api/workspace/notifications/{notification_id}/archive")
        assert r.status_code == 200
        assert r.json()["archived"] is True

    def test_unknown_action_404(self, notification_id: int) -> None:
        r = client.post(f"/api/workspace/notifications/{notification_id}/bogus")
        assert r.status_code == 404

    def test_missing_notification_404(self) -> None:
        r = client.post("/api/workspace/notifications/99999999/read")
        assert r.status_code == 404

    def test_read_all(self) -> None:
        r = client.post("/api/workspace/notifications/read-all")
        assert r.status_code == 200
        assert "updated" in r.json()


class TestWorkspaceEvents:
    def test_events_endpoint_streams_live_events(self) -> None:
        """The /events route returns a StreamingResponse (text/event-stream)
        that replays EventBus history then streams live published events."""
        import anyio
        from starlette.requests import Request

        from api.routers.workspace import workspace_events
        from cores.events.event_bus import get_event_bus

        scope = {
            "type": "http",
            "method": "GET",
            "path": "/api/workspace/events",
            "headers": [],
            "query_string": b"",
            "server": ("testserver", 80),
            "scheme": "http",
            "client": ("testclient", 50000),
        }

        async def empty_receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        request = Request(scope, receive=empty_receive)

        async def probe() -> list[str]:
            # Calling the endpoint subscribes to the bus; publishing after
            # that lands in the live queue (history replay drains first).
            resp = await workspace_events(request)
            assert resp.media_type == "text/event-stream"
            get_event_bus().publish("test:sse_probe", marker="sse-probe-live")
            frames: list[str] = []
            async for chunk in resp.body_iterator:
                frames.append(chunk)
                if "sse-probe-live" in chunk or len(frames) >= 40:
                    break
            await resp.body_iterator.aclose()
            return frames

        frames = anyio.run(probe)
        assert any("sse-probe-live" in f for f in frames), "live event missing from SSE stream"
        assert all(f.startswith("data: ") or f.startswith(": ") for f in frames)


class TestEarnConnections:
    def test_connections_shape(self) -> None:
        r = client.get("/api/workspace/earn/connections")
        assert r.status_code == 200
        data = r.json()
        assert "platforms" in data and "connected" in data and "total" in data
        assert data["total"] == len(data["platforms"])
        for p in data["platforms"]:
            assert {"platform", "label", "category", "status", "required_fields", "missing_fields"} <= set(p)
            assert p["status"] in {"connected", "partial", "missing"}
            # secret values must never appear — only field names/status
            assert "value" not in p and "credentials" not in p and "secret" not in p

    def test_connection_set_rejects_unknown_platform(self) -> None:
        r = client.post(
            "/api/workspace/earn/connections/notaplatform",
            json={"credentials": {"api_key": "x"}},
        )
        assert r.status_code == 404
