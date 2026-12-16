from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from apps.atlas.connectors.freqtrade import connector as connector_module


class FakeResponse:
    def __init__(self, status_code: int, payload: dict[str, Any]) -> None:
        self.status_code = status_code
        self._payload = payload

    def json(self) -> dict[str, Any]:
        return self._payload


class FakeFreqtradeClient:
    def __init__(self) -> None:
        self.headers: dict[str, str] = {}
        self.login_calls: list[tuple[str, tuple[str, str] | None]] = []
        self.get_calls: list[tuple[str, dict[str, Any]]] = []

    async def post(
        self,
        path: str,
        *,
        auth: tuple[str, str] | None = None,
        headers: dict[str, str] | None = None,
    ) -> FakeResponse:
        self.login_calls.append((path, auth))
        if path == "/token/login":
            return FakeResponse(200, {"access_token": "access-test", "refresh_token": "refresh-test"})
        if path == "/token/refresh":
            assert headers == {"Authorization": "Bearer refresh-test"}
            return FakeResponse(200, {"access_token": "access-refreshed"})
        if path == "/stopbuy":
            return FakeResponse(200, {"status": "stopping trader"})
        return FakeResponse(404, {})

    async def get(self, path: str, **kwargs: Any) -> FakeResponse:
        self.get_calls.append((path, kwargs))
        if path == "/ping":
            return FakeResponse(200, {"status": "pong"})
        if path == "/status":
            assert self.headers.get("Authorization") == "Bearer access-test"
            return FakeResponse(200, [{
                "profit_abs": -0.05,
                "profit_ratio": -0.001,
                "pair": "BTC/USDT",
                "amount": 0.001,
                "open_rate": 50000.0,
                "current_rate": 49950.0,
            }])
        if path == "/trades":
            assert self.headers.get("Authorization") == "Bearer access-test"
            return FakeResponse(200, {"trades": []})
        if path == "/daily":
            return FakeResponse(200, {
                "data": [{"abs_profit": -0.2, "starting_balance": 25.0, "rel_profit": -0.008}]
            })
        if path == "/weekly":
            return FakeResponse(200, {
                "data": [{"abs_profit": -0.3, "starting_balance": 25.0, "rel_profit": -0.012}]
            })
        return FakeResponse(404, {})

    async def aclose(self) -> None:
        return None


def test_connector_reads_generated_credentials_from_private_freqtrade_config(
    tmp_path: Path, monkeypatch: Any
) -> None:
    config_path = tmp_path / "config.json"
    config_path.write_text(
        json.dumps({"api_server": {"username": "ownex-user", "password": "generated-secret"}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(connector_module, "adapter_dir", lambda _name: tmp_path)
    monkeypatch.delenv("FREQTRADE_API_USERNAME", raising=False)
    monkeypatch.delenv("FREQTRADE_API_PASSWORD", raising=False)

    assert connector_module.FreqtradeConnector()._read_api_credentials() == (
        "ownex-user",
        "generated-secret",
    )


def test_connector_environment_credentials_override_private_config(
    tmp_path: Path, monkeypatch: Any
) -> None:
    (tmp_path / "config.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(connector_module, "adapter_dir", lambda _name: tmp_path)
    monkeypatch.setenv("FREQTRADE_API_USERNAME", "env-user")
    monkeypatch.setenv("FREQTRADE_API_PASSWORD", "env-secret")

    assert connector_module.FreqtradeConnector()._read_api_credentials() == (
        "env-user",
        "env-secret",
    )


def test_connector_authenticates_before_accessing_protected_trades(monkeypatch: Any) -> None:
    connector = connector_module.FreqtradeConnector()
    fake_client = FakeFreqtradeClient()
    connector._client = fake_client  # type: ignore[assignment]
    monkeypatch.setattr(connector, "_read_api_credentials", lambda: ("ownex-user", "secret"))

    async def scenario() -> None:
        response = await connector._authenticated_get("/trades", params={"limit": 100})
        assert response is not None
        assert response.status_code == 200
        assert fake_client.login_calls == [("/token/login", ("ownex-user", "secret"))]
        assert fake_client.get_calls == [("/trades", {"params": {"limit": 100}})]
        assert fake_client.headers["Authorization"] == "Bearer access-test"

    asyncio.run(scenario())


def test_connector_fails_closed_when_api_credentials_are_missing(monkeypatch: Any) -> None:
    connector = connector_module.FreqtradeConnector()
    connector._client = FakeFreqtradeClient()  # type: ignore[assignment]
    monkeypatch.setattr(connector, "_read_api_credentials", lambda: None)

    assert asyncio.run(connector._ensure_authenticated()) is False



def test_connector_reads_daily_weekly_realized_pnl_and_can_stop_trader(monkeypatch: Any) -> None:
    connector = connector_module.FreqtradeConnector()
    fake_client = FakeFreqtradeClient()
    connector._client = fake_client  # type: ignore[assignment]
    monkeypatch.setattr(connector, "_read_api_credentials", lambda: ("ownex-user", "secret"))

    async def scenario() -> None:
        windows = await connector.get_profit_windows()
        assert windows is not None
        assert windows["daily"]["rel_profit"] == -0.01
        assert windows["weekly"]["rel_profit"] == pytest.approx(-0.014)
        assert windows["daily"]["open_unrealized_abs_profit"] == -0.05
        stopped = await connector.stop_new_entries()
        assert stopped is True
        assert any(path == "/status" for path, _ in fake_client.get_calls)
        assert any(path == "/daily" for path, _ in fake_client.get_calls)
        assert any(path == "/weekly" for path, _ in fake_client.get_calls)
        assert any(path == "/stopbuy" for path, _ in fake_client.login_calls)

    asyncio.run(scenario())



def test_connector_refuses_plain_http_to_non_loopback_host(monkeypatch: Any) -> None:
    connector = connector_module.FreqtradeConnector()
    monkeypatch.setattr(connector_module, "FREQTRADE_URL", "http://remote.example:8091/api/v1")

    assert asyncio.run(connector.connect()) is False
    assert connector._client is None


def test_connector_allows_loopback_http_and_remote_https() -> None:
    safe = connector_module.FreqtradeConnector()
    assert safe._api_url_has_safe_transport("http://127.0.0.1:8091/api/v1")
    assert safe._api_url_has_safe_transport("http://[::1]:8091/api/v1")
    assert safe._api_url_has_safe_transport("https://freqtrade.example.com/api/v1")
    assert not safe._api_url_has_safe_transport("http://freqtrade.example.com/api/v1")
    assert not safe._api_url_has_safe_transport("ftp://127.0.0.1/api/v1")
    assert not safe._api_url_has_safe_transport("http://user:pass@localhost:8091/api/v1")



def test_connector_portfolio_uses_open_position_value_and_profit_fields(monkeypatch: Any) -> None:
    connector = connector_module.FreqtradeConnector()
    fake_client = FakeFreqtradeClient()
    connector._client = fake_client  # type: ignore[assignment]
    monkeypatch.setattr(connector, "_read_api_credentials", lambda: ("ownex-user", "secret"))

    async def scenario() -> None:
        portfolio = await connector.get_portfolio()
        assert portfolio is not None
        assert portfolio.provider == "freqtrade"
        assert portfolio.total_value == 49.95
        assert len(portfolio.positions) == 1
        assert portfolio.positions[0].symbol == "BTC/USDT"
        assert portfolio.positions[0].pnl_percent == -0.1

    asyncio.run(scenario())
