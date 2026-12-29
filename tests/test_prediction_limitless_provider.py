"""Offline tests for the gated, read-only Limitless public-data connector."""

from __future__ import annotations

from decimal import Decimal

import httpx
import pytest

from cores.prediction_intelligence.providers.limitless import (
    LimitlessPublicDataClient,
    ProviderDisabledError,
    ProviderResponseError,
)


def _client(handler, *, enabled=True):
    transport = httpx.MockTransport(handler)
    http = httpx.Client(base_url="https://api.limitless.exchange", transport=transport)
    return LimitlessPublicDataClient(enabled=enabled, http_client=http)


def test_connector_is_disabled_by_default():
    client = LimitlessPublicDataClient()
    try:
        with pytest.raises(ProviderDisabledError):
            client.list_active_clob_markets()
        with pytest.raises(ProviderDisabledError):
            client.get_orderbook("valid-market-slug")
    finally:
        client.close()


def test_active_market_discovery_is_clob_only_and_bounded():
    def handler(request):
        assert request.url.path == "/markets/active"
        assert request.url.params["tradeType"] == "clob"
        assert request.url.params["limit"] == "10"
        return httpx.Response(
            200,
            json={
                "totalMarketsCount": 2,
                "data": [
                    {"id": 1, "slug": "valid-clob", "title": "CLOB", "tradeType": "clob", "status": "FUNDED"},
                    {"id": 2, "slug": "amm-market", "title": "AMM", "tradeType": "amm", "status": "FUNDED"},
                ],
            },
        )

    client = _client(handler)
    try:
        result = client.list_active_clob_markets(limit=10)
        assert len(result["markets"]) == 1
        assert result["markets"][0]["slug"] == "valid-clob"
        assert result["source_timestamp"] is None
    finally:
        client.close()


def test_orderbook_normalizes_units_and_derives_complementary_no_book():
    def handler(request):
        assert request.url.path == "/markets/sample-market/orderbook"
        return httpx.Response(
            200,
            json={
                "asks": [{"price": 0.40, "size": 2_000_000, "side": "SELL"}],
                "bids": [{"price": 0.30, "size": 3_000_000, "side": "BUY"}],
                "midpoint": 0.35,
                "adjustedMidpoint": 0.35,
                "lastTradePrice": 0.34,
                "minSize": "1000000",
                "tokenId": "yes-token",
            },
        )

    client = _client(handler)
    try:
        result = client.get_orderbook("sample-market")
        assert result["yes_asks"] == [{"price": "0.4", "size": "2"}]
        assert result["yes_bids"] == [{"price": "0.3", "size": "3"}]
        assert result["no_asks"] == [{"price": "0.7", "size": "3"}]
        assert result["no_bids"] == [{"price": "0.6", "size": "2"}]
        assert result["min_size_shares"] == "1"
        assert result["source_timestamp"] is None
        assert result["source_freshness"] == "UNKNOWN"
        assert result["live_orders_enabled"] is False
        assert len(result["raw_response_sha256"]) == 64
    finally:
        client.close()


@pytest.mark.parametrize("slug", ["../other", "https://evil.example", "", "A-Uppercase"])
def test_orderbook_rejects_invalid_slug_before_request(slug):
    client = LimitlessPublicDataClient(enabled=True)
    try:
        with pytest.raises(ValueError):
            client.get_orderbook(slug)
    finally:
        client.close()


def test_orderbook_rejects_bad_units_or_wrong_book_side():
    def handler(request):
        return httpx.Response(
            200,
            json={
                "asks": [{"price": 0.40, "size": 2_000_000, "side": "BUY"}],
                "bids": [],
            },
        )

    client = _client(handler)
    try:
        with pytest.raises(ProviderResponseError):
            client.get_orderbook("sample-market")
    finally:
        client.close()


def test_complete_set_orderbook_size_is_in_shares_not_raw_token_units():
    def handler(request):
        return httpx.Response(
            200,
            json={
                "asks": [{"price": Decimal("0.41"), "size": "5000000", "side": "SELL"}],
                "bids": [{"price": Decimal("0.58"), "size": "6000000", "side": "BUY"}],
            },
        )

    client = _client(handler)
    try:
        book = client.get_orderbook("sample-market")
        assert Decimal(book["yes_asks"][0]["size"]) == Decimal("5")
        assert Decimal(book["no_asks"][0]["size"]) == Decimal("6")
        assert Decimal(book["no_asks"][0]["price"]) == Decimal("0.42")
    finally:
        client.close()
