"""Freqtrade Connector — authenticated REST client for the local Freqtrade API."""

from __future__ import annotations

import ipaddress
import json
import logging
import math
import os
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx

from apps.atlas.connectors.base import AtlasConnector
from core.investment._paths import adapter_dir
from core.interfaces.connector import ConnectorHealth
from core.normalizer.base import NormalizedPortfolio, NormalizedPosition, NormalizedPrice, NormalizedTransaction

logger = logging.getLogger("orion.atlas.connectors.freqtrade")

FREQTRADE_URL = os.environ.get("FREQTRADE_API_URL", "http://127.0.0.1:8091/api/v1")
_ACCESS_TOKEN_TTL_SECONDS = 14 * 60


class FreqtradeConnector(AtlasConnector):
    connector_id = "freqtrade"
    display_name = "Freqtrade"

    @staticmethod
    def _api_url_has_safe_transport(url: str) -> bool:
        """Allow plain HTTP only for loopback; require HTTPS for remote hosts."""
        try:
            parsed = urlsplit(url)
            if parsed.username or parsed.password or not parsed.hostname:
                return False
            if parsed.scheme == "https":
                return True
            if parsed.scheme != "http":
                return False
            host = parsed.hostname.lower()
            if host == "localhost":
                return True
            return ipaddress.ip_address(host).is_loopback
        except ValueError:
            return False

    def __init__(self) -> None:
        self._client: httpx.AsyncClient | None = None
        self._access_token: str | None = None
        self._refresh_token: str | None = None
        self._access_token_expires_at = 0.0

    def _read_api_credentials(self) -> tuple[str, str] | None:
        """Read the internal Freqtrade API credentials without exposing them.

        Explicit environment values take precedence. Otherwise, read the
        credentials from the private Freqtrade config written by the OWNEX
        adapter (the config file is chmod 0600 on POSIX).
        """
        username = os.environ.get("FREQTRADE_API_USERNAME", "").strip()
        password = os.environ.get("FREQTRADE_API_PASSWORD", "")
        if username and password:
            return username, password

        config_path: Path = adapter_dir("freqtrade_user") / "config.json"
        try:
            config = json.loads(config_path.read_text(encoding="utf-8"))
            api_config = config.get("api_server", {})
            username = str(api_config.get("username", "")).strip()
            password = str(api_config.get("password", ""))
        except (OSError, json.JSONDecodeError, AttributeError, TypeError):
            return None
        if not username or not password:
            return None
        return username, password

    def _set_access_token(self, token: str) -> None:
        self._access_token = token
        self._access_token_expires_at = time.monotonic() + _ACCESS_TOKEN_TTL_SECONDS
        if self._client is not None:
            self._client.headers["Authorization"] = f"Bearer {token}"

    async def _login(self) -> bool:
        if self._client is None:
            return False
        credentials = self._read_api_credentials()
        if credentials is None:
            logger.warning("Freqtrade API credentials are unavailable; initialize the OWNEX paper adapter first")
            return False
        try:
            response = await self._client.post("/token/login", auth=credentials)
            if response.status_code != 200:
                logger.warning("Freqtrade API login failed with HTTP %s", response.status_code)
                return False
            payload = response.json()
            access_token = payload.get("access_token")
            refresh_token = payload.get("refresh_token")
            if not isinstance(access_token, str) or not access_token:
                logger.warning("Freqtrade API login returned no access token")
                return False
            self._refresh_token = refresh_token if isinstance(refresh_token, str) and refresh_token else None
            self._set_access_token(access_token)
            return True
        except (httpx.HTTPError, ValueError, TypeError) as exc:
            logger.warning("Freqtrade API login failed: %s", type(exc).__name__)
            return False

    async def _refresh_access_token(self) -> bool:
        if self._client is None or not self._refresh_token:
            return False
        try:
            response = await self._client.post(
                "/token/refresh",
                headers={"Authorization": f"Bearer {self._refresh_token}"},
            )
            if response.status_code != 200:
                return False
            payload = response.json()
            access_token = payload.get("access_token")
            if not isinstance(access_token, str) or not access_token:
                return False
            self._set_access_token(access_token)
            return True
        except (httpx.HTTPError, ValueError, TypeError):
            return False

    async def _ensure_authenticated(self) -> bool:
        if self._client is None:
            return False
        if self._access_token and time.monotonic() < self._access_token_expires_at - 30:
            return True
        if await self._refresh_access_token():
            return True
        self._access_token = None
        self._refresh_token = None
        self._access_token_expires_at = 0.0
        return await self._login()

    async def _authenticated_get(self, path: str, **kwargs: Any) -> httpx.Response | None:
        if self._client is None or not await self._ensure_authenticated():
            return None
        response = await self._client.get(path, **kwargs)
        if response.status_code == 401:
            self._access_token = None
            self._access_token_expires_at = 0.0
            if not await self._login():
                return response
            response = await self._client.get(path, **kwargs)
        return response

    async def connect(self) -> bool:
        if not self._api_url_has_safe_transport(FREQTRADE_URL):
            logger.error("Refusing insecure non-loopback Freqtrade API URL")
            return False
        self._client = httpx.AsyncClient(base_url=FREQTRADE_URL, timeout=10)
        try:
            resp = await self._client.get("/ping")
            if resp.status_code != 200:
                await self.disconnect()
                return False
            if not await self._ensure_authenticated():
                await self.disconnect()
                return False
            logger.info("Authenticated Freqtrade connection established at %s", FREQTRADE_URL)
            return True
        except Exception as exc:
            logger.warning("Freqtrade connect failed: %s", type(exc).__name__)
            await self.disconnect()
            return False

    async def disconnect(self) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None
        self._access_token = None
        self._refresh_token = None
        self._access_token_expires_at = 0.0

    async def health(self) -> ConnectorHealth:
        try:
            start = time.time()
            if self._client is None:
                return ConnectorHealth(connected=False, error="Not connected")
            resp = await self._client.get("/ping")
            if resp.status_code != 200:
                return ConnectorHealth(connected=False, error=f"Freqtrade ping returned HTTP {resp.status_code}")
            authenticated = await self._ensure_authenticated()
            latency = (time.time() - start) * 1000
            return ConnectorHealth(
                connected=authenticated,
                latency_ms=round(latency, 1),
                error=None if authenticated else "Freqtrade API authentication failed",
            )
        except Exception as exc:
            return ConnectorHealth(connected=False, error=type(exc).__name__)

    async def get_portfolio(self) -> NormalizedPortfolio | None:
        if self._client is None:
            return None
        try:
            # /status returns open trades only; /trades also contains closed history.
            response = await self._authenticated_get("/status")
            if response is None or response.status_code != 200:
                return None
            data = response.json()
            if not isinstance(data, list):
                return None
            positions: list[NormalizedPosition] = []
            total_value = 0.0
            for trade in data:
                if not isinstance(trade, dict):
                    return None
                quantity = float(trade["amount"])
                average_price = float(trade["open_rate"])
                current_price = float(trade["current_rate"])
                profit_abs = float(trade["profit_abs"])
                profit_ratio = float(trade["profit_ratio"])
                if not all(
                    math.isfinite(value)
                    for value in (quantity, average_price, current_price, profit_abs, profit_ratio)
                ):
                    return None
                if quantity <= 0 or current_price <= 0:
                    return None
                value = quantity * current_price
                total_value += value
                positions.append(
                    NormalizedPosition(
                        symbol=str(trade.get("pair", "")),
                        asset_type="crypto",
                        quantity=quantity,
                        avg_price=average_price,
                        current_price=current_price,
                        value=value,
                        pnl_percent=profit_ratio * 100,
                    )
                )
            return NormalizedPortfolio(total_value=total_value, positions=positions, provider="freqtrade")
        except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError) as exc:
            logger.warning("Freqtrade portfolio failed: %s", type(exc).__name__)
            return None

    async def _authenticated_post(self, path: str, **kwargs: Any) -> httpx.Response | None:
        if self._client is None or not await self._ensure_authenticated():
            return None
        response = await self._client.post(path, **kwargs)
        if response.status_code == 401:
            self._access_token = None
            self._access_token_expires_at = 0.0
            if not await self._login():
                return response
            response = await self._client.post(path, **kwargs)
        return response

    async def get_profit_windows(self) -> dict[str, dict[str, float]] | None:
        """Return realized daily/weekly PnL plus the current open-trade PnL."""
        if self._client is None:
            return None
        try:
            open_response = await self._authenticated_get("/status")
            if open_response is None or open_response.status_code != 200:
                return None
            open_trades = open_response.json()
            if not isinstance(open_trades, list):
                return None
            unrealized_profit = 0.0
            for trade in open_trades:
                if not isinstance(trade, dict):
                    return None
                profit_abs = float(trade["profit_abs"])
                if not math.isfinite(profit_abs):
                    return None
                unrealized_profit += profit_abs

            output: dict[str, dict[str, float]] = {}
            for period, endpoint in (("daily", "/daily"), ("weekly", "/weekly")):
                response = await self._authenticated_get(endpoint, params={"timescale": 1})
                if response is None or response.status_code != 200:
                    return None
                records = response.json().get("data", [])
                if not isinstance(records, list) or not records or not isinstance(records[0], dict):
                    return None
                record = records[0]
                realized_profit = float(record["abs_profit"])
                starting_balance = float(record["starting_balance"])
                if starting_balance <= 0:
                    return None
                period_profit = realized_profit + unrealized_profit
                relative_profit = period_profit / starting_balance
                if not all(
                    math.isfinite(value)
                    for value in (realized_profit, unrealized_profit, starting_balance, relative_profit)
                ):
                    return None
                output[period] = {
                    "realized_abs_profit": realized_profit,
                    "open_unrealized_abs_profit": unrealized_profit,
                    "abs_profit": period_profit,
                    "starting_balance": starting_balance,
                    "rel_profit": relative_profit,
                }
            return output
        except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError, ZeroDivisionError):
            return None

    async def stop_new_entries(self) -> bool:
        """Block new entries while Freqtrade manages existing trades to their exits."""
        try:
            response = await self._authenticated_post("/stopbuy")
            return response is not None and response.status_code == 200
        except httpx.HTTPError as exc:
            logger.warning("Freqtrade stop request failed: %s", type(exc).__name__)
            return False

    async def get_transactions(self, since_days: int = 30) -> list[NormalizedTransaction]:
        return []

    async def get_quote(self, symbol: str) -> NormalizedPrice | None:
        return None

    async def search_symbols(self, query: str) -> list[dict]:
        return []

    async def get_config_fields(self) -> list[dict]:
        return [
            {"key": "FREQTRADE_API_URL", "label": "API URL", "type": "text", "default": "http://127.0.0.1:8091/api/v1"},
        ]
