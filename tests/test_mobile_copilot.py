"""Tests for Mobile COPILOT endpoints."""

import pytest
from fastapi.testclient import TestClient

from api.main import app


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def auth_headers():
    from cores.auth.auth import create_session_token

    # /mobile/* is root-mounted → requires a session token (V6.1 P2 security fix).
    return {"Authorization": f"Bearer {create_session_token('test-mobile')}"}


def test_mobile_copilot_chat(client, auth_headers):
    """Test mobile COPILOT chat endpoint."""
    response = client.post(
        "/mobile/copilot/chat",
        json={"messages": [{"role": "user", "content": "hola"}]},
        headers=auth_headers,
    )
    # Should return 200 even if providers fail (fallback to rule-based)
    assert response.status_code == 200
    data = response.json()
    assert "content" in data
    assert "provider" in data
    assert "duration_ms" in data


def test_mobile_copilot_decision(client, auth_headers):
    """Test mobile COPILOT decision endpoint."""
    response = client.post(
        "/mobile/copilot/decision",
        json={"messages": [{"role": "user", "content": "qué hacer ahora?"}]},
        headers=auth_headers,
    )
    # Should return 200 even if providers fail (fallback to rule-based)
    assert response.status_code == 200
    data = response.json()
    assert "content" in data
    assert "provider" in data


def test_mobile_copilot_approve(client, auth_headers):
    """Test mobile COPILOT approve endpoint."""
    response = client.post(
        "/mobile/copilot/approve",
        json={"decision_id": "test-123", "approved": True, "reason": "looks good"},
        headers=auth_headers,
    )
    assert response.status_code == 200
    data = response.json()
    assert data["decision_id"] == "test-123"
    assert data["approved"] is True
    assert data["status"] == "approved"


def test_mobile_providers_status(client, auth_headers):
    """Test mobile providers health check endpoint."""
    response = client.get("/mobile/providers/status", headers=auth_headers)
    assert response.status_code == 200
    data = response.json()
    assert "providers" in data
    assert "total" in data
    assert "available" in data
    # Should have at least the COPILOT providers
    assert len(data["providers"]) >= 6  # devin, freebuff, opencode, fcc, nvidia, ollama
