"""F2.1 Data Lab tests: offline fixtures only (no network, no Binance credentials)."""

from __future__ import annotations

import json
import os
import time
from dataclasses import replace
from decimal import Decimal
from email.message import Message
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError

import pytest

from core.quant.data_lab import (
    BINANCE_SPOT_KLINES_URL,
    Candle,
    DataLabError,
    DataQualityError,
    candles_to_jsonl,
    content_hash,
    dataset_path,
    fetch_binance_spot_klines,
    ingest_binance_spot_klines,
    interval_ms,
    load_dataset,
    normalize_klines,
    normalize_symbol,
    request_json,
    validate_candles,
    write_dataset,
    write_raw_pages,
)

STEP = interval_ms("1d")
START = (1_700_000_000_000 // STEP) * STEP
NOW = START + 30 * STEP
FETCHED_AT = "2026-12-16T12:00:00+00:00"


def _row(
    open_ms: int,
    *,
    open_: str = "100.50",
    high: str = "101.00",
    low: str = "99.90",
    close: str = "100.80",
    volume: str = "10.5",
    quote_volume: str = "1050.5",
    close_time_ms: int | None = None,
    step: int = STEP,
) -> list[Any]:
    return [
        open_ms,
        open_,
        high,
        low,
        close,
        volume,
        open_ms + step - 1 if close_time_ms is None else close_time_ms,
        quote_volume,
        123,
        "5.0",
        "520.0",
        "0",
    ]


def _rows(count: int, start_ms: int = START) -> list[list[Any]]:
    return [
        _row(
            start_ms + index * STEP,
            open_=f"{100 + index}.50",
            high=f"{101 + index}.00",
            low=f"{99 + index}.00",
            close=f"{100 + index}.00",
        )
        for index in range(count)
    ]


class FakeFetcher:
    def __init__(self, pages: list[Any]) -> None:
        self.pages = pages
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def __call__(self, url: str, params: dict[str, Any]) -> Any:
        self.calls.append((url, dict(params)))
        index = len(self.calls) - 1
        return self.pages[index] if index < len(self.pages) else []


def _candles(rows: list[list[Any]]) -> tuple[Candle, ...]:
    return normalize_klines(rows, "1d")


def _data_dir(tmp_path: Path) -> Path:
    return tmp_path / "income_lab"


# ── happy path, manifests and reproducibility ──────────────────────────────


def test_ingest_writes_immutable_dataset_and_manifest(tmp_path: Path) -> None:
    rows = _rows(3)
    fetcher = FakeFetcher([rows])
    data_dir = _data_dir(tmp_path)
    manifest = ingest_binance_spot_klines(
        symbol="BTC/USDT",
        interval="1d",
        start_ms=START,
        end_ms=START + 3 * STEP - 1,
        data_dir=data_dir,
        fetcher=fetcher,
        now_ms=NOW,
        fetched_at_utc=FETCHED_AT,
    )

    assert manifest.symbol == "BTCUSDT"
    assert manifest.interval == "1d"
    assert manifest.timeframe_ms == STEP
    assert manifest.provider == "binance_spot_public"
    assert manifest.source_url == BINANCE_SPOT_KLINES_URL
    assert manifest.candle_count == 3
    assert manifest.coverage_start_ms == START
    assert manifest.coverage_end_ms == START + 3 * STEP - 1
    assert manifest.coverage_start_utc.startswith("2023-11-14T")
    assert manifest.fetched_at_utc == FETCHED_AT
    assert manifest.validation_status == "PASSED"
    assert manifest.excluded_open_candles == 0
    assert manifest.raw_sha256.startswith("sha256:")
    assert manifest.dataset_hash == content_hash(_candles(rows))
    assert manifest.columns == (
        "open_time_ms",
        "close_time_ms",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "quote_volume",
    )

    folder = dataset_path(data_dir, manifest.dataset_id)
    assert (folder / "candles.jsonl").is_file()
    assert (folder / "manifest.json").is_file()
    raw_dir = data_dir / "raw" / "binance_spot_public" / "BTCUSDT" / "1d"
    assert list(raw_dir.glob("*.json"))
    assert not raw_dir.is_relative_to(data_dir / "datasets")
    assert len((folder / "candles.jsonl").read_text(encoding="utf-8").splitlines()) == 3

    stored_manifest, stored_candles = load_dataset(manifest.dataset_id, data_dir)
    assert stored_manifest == manifest
    assert len(stored_candles) == 3
    assert stored_candles[0].open == Decimal("100.50")


def test_same_content_reproduces_dataset_without_modifying_it(tmp_path: Path) -> None:
    rows = _rows(2)
    data_dir = _data_dir(tmp_path)
    first = ingest_binance_spot_klines(
        symbol="BTCUSDT",
        interval="1d",
        start_ms=START,
        end_ms=START + 2 * STEP - 1,
        data_dir=data_dir,
        fetcher=FakeFetcher([rows]),
        now_ms=NOW,
        fetched_at_utc=FETCHED_AT,
    )
    folder = dataset_path(data_dir, first.dataset_id)
    candles_path = folder / "candles.jsonl"
    manifest_path = folder / "manifest.json"
    before = (candles_path.read_bytes(), candles_path.stat().st_mtime_ns, manifest_path.read_bytes(), manifest_path.stat().st_mtime_ns)

    second = ingest_binance_spot_klines(
        symbol="BTC/USDT",
        interval="1d",
        start_ms=START,
        end_ms=START + 2 * STEP - 1,
        data_dir=data_dir,
        fetcher=FakeFetcher([rows]),
        now_ms=NOW,
        fetched_at_utc="2026-12-17T00:00:00+00:00",
    )
    after = (candles_path.read_bytes(), candles_path.stat().st_mtime_ns, manifest_path.read_bytes(), manifest_path.stat().st_mtime_ns)
    assert second == first
    assert second.dataset_id == first.dataset_id
    assert second.dataset_hash == first.dataset_hash
    assert second.fetched_at_utc == FETCHED_AT
    assert before == after


def test_hash_is_deterministic_and_decimal_normalized() -> None:
    candles = _candles(_rows(2))
    assert content_hash(candles) == content_hash(candles)
    assert content_hash(candles).startswith("sha256:")

    changed = _candles([_row(START, close="100.81"), _row(START + STEP)])
    assert content_hash(changed) != content_hash(candles)

    pretty = _candles(
        [
            _row(START, open_="100.5000", high="101.000", low="99.000", close="100.0000"),
            _row(START + STEP, open_="101.500", close="101.00", high="102.00", low="100.00"),
        ]
    )
    assert content_hash(pretty) == content_hash(_candles(_rows(2)))
    assert json.loads(candles_to_jsonl(pretty).splitlines()[0])["open"] == "100.5"


def test_tampered_dataset_is_detected_and_never_overwritten(tmp_path: Path) -> None:
    rows = _rows(2)
    data_dir = _data_dir(tmp_path)
    manifest = write_dataset(
        _candles(rows),
        symbol="BTCUSDT",
        interval="1d",
        fetched_at_utc=FETCHED_AT,
        raw_sha256=write_raw_pages([rows], symbol="BTCUSDT", interval="1d", data_dir=data_dir),
        data_dir=data_dir,
    )
    folder = dataset_path(data_dir, manifest.dataset_id)
    candles_path = folder / "candles.jsonl"
    tampered = candles_path.read_text(encoding="utf-8").replace("100", "999")
    candles_path.write_text(tampered, encoding="utf-8")

    with pytest.raises(DataLabError, match="hash mismatch"):
        load_dataset(manifest.dataset_id, data_dir)
    with pytest.raises(DataLabError, match="hash mismatch"):
        write_dataset(
            _candles(rows),
            symbol="BTCUSDT",
            interval="1d",
            fetched_at_utc=FETCHED_AT,
            raw_sha256=manifest.raw_sha256,
            data_dir=data_dir,
        )
    assert candles_path.read_text(encoding="utf-8") == tampered


# ── integrity validation ───────────────────────────────────────────────────


def test_duplicate_candles_are_rejected() -> None:
    rows = [_row(START), _row(START), _row(START + 2 * STEP)]
    with pytest.raises(DataQualityError) as excinfo:
        _candles(rows)
    assert any("duplicate_open_time" in issue for issue in excinfo.value.issues)


def test_missing_candle_gap_is_rejected_not_filled() -> None:
    rows = [_row(START), _row(START + 2 * STEP)]
    issues = validate_candles(_candles([_row(START)]) + _candles([_row(START + 2 * STEP)]), "1d")
    assert any("gap_after" in issue for issue in issues)
    with pytest.raises(DataQualityError):
        _candles(rows)


def test_unordered_timestamps_are_rejected() -> None:
    rows = [_row(START + STEP), _row(START)]
    with pytest.raises(DataQualityError) as excinfo:
        _candles(rows)
    assert any("unordered_open_time" in issue for issue in excinfo.value.issues)


@pytest.mark.parametrize("bad_value", ["NaN", "Infinity", "-Infinity", "abc"])
def test_non_finite_or_invalid_numbers_are_rejected(bad_value: str) -> None:
    with pytest.raises(DataQualityError):
        _candles([_row(START, close=bad_value)])


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({"low": "102.00", "high": "101.00"}, "low_above_high"),
        ({"close": "102.00", "high": "101.00"}, "ohlc_inconsistent"),
        ({"open_": "0"}, "non_positive_price"),
        ({"volume": "-1"}, "negative_volume"),
        ({"close_time_ms": START + STEP - 2}, "incomplete_candle"),
    ],
)
def test_inconsistent_candles_are_rejected(kwargs: dict[str, Any], expected: str) -> None:
    with pytest.raises(DataQualityError) as excinfo:
        _candles([_row(START, **kwargs)])
    assert any(expected in issue for issue in excinfo.value.issues)


def test_truncated_row_is_rejected() -> None:
    with pytest.raises(DataQualityError, match="truncated_kline_row"):
        _candles([_row(START)[:6]])


def test_unaligned_open_time_is_rejected() -> None:
    offset = START + 1_800_000
    candle = replace(_candles([_row(START)])[0], open_time_ms=offset, close_time_ms=offset + interval_ms("1h") - 1)
    issues = validate_candles([candle], "1h")
    assert any("unaligned_open_time" in issue for issue in issues)


def test_empty_dataset_and_write_validation(tmp_path: Path) -> None:
    with pytest.raises(DataQualityError, match="empty_dataset"):
        write_dataset([], symbol="BTCUSDT", interval="1d", fetched_at_utc=FETCHED_AT, raw_sha256="sha256:abc", data_dir=tmp_path)
    candles = _candles(_rows(1))
    with pytest.raises(DataLabError, match="fetched_at_utc"):
        write_dataset(candles, symbol="BTCUSDT", interval="1d", fetched_at_utc="", raw_sha256="sha256:abc", data_dir=tmp_path)
    with pytest.raises(DataLabError, match="raw_sha256"):
        write_dataset(candles, symbol="BTCUSDT", interval="1d", fetched_at_utc=FETCHED_AT, raw_sha256="nope", data_dir=tmp_path)
    assert not (tmp_path / "datasets").exists()


# ── closed candles, range and pagination ───────────────────────────────────


def test_open_candle_is_excluded_and_counted(tmp_path: Path) -> None:
    rows = [_row(START), _row(START + STEP), _row(START + 2 * STEP)]
    now_ms = START + 2 * STEP + 1000
    manifest = ingest_binance_spot_klines(
        symbol="BTCUSDT",
        interval="1d",
        start_ms=START,
        end_ms=START + 3 * STEP - 1,
        data_dir=_data_dir(tmp_path),
        fetcher=FakeFetcher([rows]),
        now_ms=now_ms,
        fetched_at_utc=FETCHED_AT,
    )
    assert manifest.candle_count == 2
    assert manifest.excluded_open_candles == 1
    assert manifest.coverage_end_ms == START + 2 * STEP - 1


def test_only_open_candle_raises_no_closed_candles(tmp_path: Path) -> None:
    rows = [_row(START)]
    with pytest.raises(DataQualityError, match="no_closed_candles_in_range"):
        ingest_binance_spot_klines(
            symbol="BTCUSDT",
            interval="1d",
            start_ms=START,
            end_ms=START + STEP - 1,
            data_dir=_data_dir(tmp_path),
            fetcher=FakeFetcher([rows]),
            now_ms=START + 10,
            fetched_at_utc=FETCHED_AT,
        )


def test_rows_outside_requested_range_fail_explicitly(tmp_path: Path) -> None:
    rows = [_row(START), _row(START + STEP), _row(START + 2 * STEP)]
    with pytest.raises(DataQualityError, match="out_of_requested_range"):
        ingest_binance_spot_klines(
            symbol="BTCUSDT",
            interval="1d",
            start_ms=START,
            end_ms=START + STEP - 1,
            data_dir=_data_dir(tmp_path),
            fetcher=FakeFetcher([rows]),
            now_ms=NOW,
            fetched_at_utc=FETCHED_AT,
        )


def test_pagination_uses_public_endpoint_and_advances_cursor(tmp_path: Path) -> None:
    page_one = _rows(2)
    page_two = [_row(START + 2 * STEP)]
    fetcher = FakeFetcher([page_one, page_two])
    manifest = ingest_binance_spot_klines(
        symbol="ETHUSDT",
        interval="1d",
        start_ms=START,
        end_ms=START + 3 * STEP - 1,
        data_dir=_data_dir(tmp_path),
        fetcher=fetcher,
        now_ms=NOW,
        fetched_at_utc=FETCHED_AT,
        limit=2,
    )
    assert manifest.candle_count == 3
    assert len(fetcher.calls) == 2
    for url, params in fetcher.calls:
        assert url == "https://api.binance.com/api/v3/klines"
        assert params["symbol"] == "ETHUSDT"
        assert params["interval"] == "1d"
        assert params["endTime"] == START + 3 * STEP - 1
        assert params["limit"] == 2
        assert "apiKey" not in params and "signature" not in params
        assert "X-MBX-APIKEY" not in params
    assert fetcher.calls[0][1]["startTime"] == START
    assert fetcher.calls[1][1]["startTime"] == page_one[-1][6] + 1

    raw_files = list((tmp_path / "income_lab" / "raw").rglob("*.json"))
    assert len(raw_files) == 1
    stored_pages = json.loads(raw_files[0].read_text(encoding="utf-8"))
    assert len(stored_pages) == 2


# ── input validation and public-only fetch ─────────────────────────────────


def test_symbol_interval_and_range_validation() -> None:
    assert normalize_symbol("btc/usdt") == "BTCUSDT"
    assert normalize_symbol(" ethusdt ") == "ETHUSDT"
    with pytest.raises(DataLabError):
        normalize_symbol("BTC-USDT")
    with pytest.raises(DataLabError):
        normalize_symbol("")
    with pytest.raises(DataLabError, match="unsupported interval"):
        interval_ms("5m")
    with pytest.raises(DataLabError, match="end_ms"):
        fetch_binance_spot_klines(symbol="BTCUSDT", interval="1d", start_ms=START, end_ms=START, fetcher=FakeFetcher([]))
    with pytest.raises(DataLabError, match="limit"):
        fetch_binance_spot_klines(symbol="BTCUSDT", interval="1d", start_ms=START, end_ms=START + STEP, limit=0, fetcher=FakeFetcher([]))
    with pytest.raises(DataLabError, match="unexpected klines payload"):
        fetch_binance_spot_klines(symbol="BTCUSDT", interval="1d", start_ms=START, end_ms=START + STEP, fetcher=FakeFetcher([{"error": "x"}]))


def test_missing_dataset_and_corrupt_payload_errors(tmp_path: Path) -> None:
    with pytest.raises(DataLabError, match="not found"):
        load_dataset("missing-dataset", tmp_path)
    with pytest.raises(DataLabError, match="pagination"):
        fetch_binance_spot_klines(
            symbol="BTCUSDT",
            interval="1d",
            start_ms=START,
            end_ms=START + STEP,
            limit=1,
            max_pages=1,
            fetcher=FakeFetcher([[_row(START)]]),
        )
    with pytest.raises(DataLabError, match="expected a list"):
        fetch_binance_spot_klines(
            symbol="BTCUSDT",
            interval="1d",
            start_ms=START,
            end_ms=START + STEP,
            fetcher=FakeFetcher([["not-a-list"]]),
        )


# ── F2.2 hardening: atomic publish, retries/logging (offline) ──────────────


class _FakeResponse:
    def __init__(self, payload: Any, status: int = 200) -> None:
        self.status = status
        self._body = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> _FakeResponse:
        return self

    def __exit__(self, *exc: object) -> None:
        return None


def _rate_limit_error(retry_after: str | None) -> HTTPError:
    headers = Message()
    if retry_after is not None:
        headers["Retry-After"] = retry_after
    return HTTPError(BINANCE_SPOT_KLINES_URL, 429, "Too Many Requests", headers, None)


def _http_error(status: int) -> HTTPError:
    return HTTPError(BINANCE_SPOT_KLINES_URL, status, f"HTTP {status}", Message(), None)


def test_http_429_respects_retry_after_and_succeeds() -> None:
    responses: list[Any] = [_rate_limit_error("2.5"), _FakeResponse([[1]])]
    calls: list[Any] = []
    sleeps: list[float] = []
    records: list[dict[str, Any]] = []

    def opener(request: Any, timeout: int = 0) -> Any:
        calls.append((request.full_url, timeout))
        item = responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    payload = request_json(
        BINANCE_SPOT_KLINES_URL,
        {"symbol": "BTCUSDT", "interval": "1d"},
        opener=opener,
        sleep=sleeps.append,
        log=records.append,
    )
    assert payload == [[1]]
    assert sleeps == [2.5]
    assert len(calls) == 2
    assert records[0]["error"] == "http_429_rate_limited"
    assert records[0]["retry_after_seconds"] == 2.5
    assert records[1]["status"] == 200
    assert records[1]["rows"] == 1


def test_http_429_stops_after_bounded_retries() -> None:
    sleeps: list[float] = []
    attempts: list[int] = []

    def opener(request: Any, timeout: int = 0) -> Any:
        attempts.append(1)
        raise _rate_limit_error("0")

    with pytest.raises(DataLabError, match="HTTP 429"):
        request_json(BINANCE_SPOT_KLINES_URL, {"symbol": "BTCUSDT"}, opener=opener, sleep=sleeps.append, max_retries=2)
    assert len(attempts) == 3
    assert sleeps == [0.0, 0.0]


def test_http_418_stops_without_retry() -> None:
    attempts: list[int] = []
    sleeps: list[float] = []
    records: list[dict[str, Any]] = []

    def opener(request: Any, timeout: int = 0) -> Any:
        attempts.append(1)
        raise HTTPError(BINANCE_SPOT_KLINES_URL, 418, "I am a teapot", Message(), None)

    with pytest.raises(DataLabError, match="HTTP 418"):
        request_json(BINANCE_SPOT_KLINES_URL, {"symbol": "BTCUSDT"}, opener=opener, sleep=sleeps.append, log=records.append)
    assert len(attempts) == 1
    assert sleeps == []
    assert records[-1]["error"] == "http_418_banned"


def test_http_5xx_retries_with_bounded_backoff_then_succeeds() -> None:
    responses: list[Any] = [_http_error(503), _FakeResponse([[1]])]
    sleeps: list[float] = []
    records: list[dict[str, Any]] = []

    def opener(request: Any, timeout: int = 0) -> Any:
        item = responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    payload = request_json(BINANCE_SPOT_KLINES_URL, {"symbol": "BTCUSDT"}, opener=opener, sleep=sleeps.append, log=records.append)
    assert payload == [[1]]
    assert sleeps == [1.0]
    assert records[0]["error"] == "http_503_transient"
    assert records[1]["status"] == 200


def test_http_5xx_stops_after_bounded_retries() -> None:
    attempts: list[int] = []
    sleeps: list[float] = []

    def opener(request: Any, timeout: int = 0) -> Any:
        attempts.append(1)
        raise _http_error(500)

    with pytest.raises(DataLabError, match="HTTP 500"):
        request_json(BINANCE_SPOT_KLINES_URL, {"symbol": "BTCUSDT"}, opener=opener, sleep=sleeps.append, max_retries=2)
    assert len(attempts) == 3
    assert sleeps == [1.0, 2.0]


def test_transient_network_error_retries_then_succeeds() -> None:
    responses: list[Any] = [URLError("connection reset"), _FakeResponse([[2]])]
    sleeps: list[float] = []
    records: list[dict[str, Any]] = []

    def opener(request: Any, timeout: int = 0) -> Any:
        item = responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    payload = request_json(BINANCE_SPOT_KLINES_URL, {"symbol": "BTCUSDT"}, opener=opener, sleep=sleeps.append, log=records.append)
    assert payload == [[2]]
    assert sleeps == [1.0]
    assert records[0]["error"] == "URLError_transient"


def test_transient_network_error_stops_after_bounded_retries() -> None:
    attempts: list[int] = []
    sleeps: list[float] = []

    def opener(request: Any, timeout: int = 0) -> Any:
        attempts.append(1)
        raise TimeoutError("read timed out")

    with pytest.raises(DataLabError, match="TimeoutError"):
        request_json(BINANCE_SPOT_KLINES_URL, {"symbol": "BTCUSDT"}, opener=opener, sleep=sleeps.append, max_retries=1)
    assert len(attempts) == 2
    assert sleeps == [1.0]


def test_candle_write_failure_leaves_no_dataset_and_no_staging(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data_dir = _data_dir(tmp_path)

    def fail_write_bytes(self: Path, data: bytes) -> int:
        raise OSError("disk full")

    monkeypatch.setattr(Path, "write_bytes", fail_write_bytes)
    with pytest.raises(OSError, match="disk full"):
        write_dataset(
            _candles(_rows(2)),
            symbol="BTCUSDT",
            interval="1d",
            fetched_at_utc=FETCHED_AT,
            raw_sha256="sha256:abc",
            data_dir=data_dir,
        )
    datasets_root = data_dir / "datasets"
    assert not datasets_root.exists() or not any(datasets_root.iterdir())
    staging_root = data_dir / "staging"
    assert not staging_root.exists() or not any(staging_root.iterdir())


def test_manifest_write_failure_leaves_no_dataset_and_no_staging(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data_dir = _data_dir(tmp_path)

    def fail_write_text(self: Path, data: str, *args: Any, **kwargs: Any) -> int:
        raise OSError("manifest write failed")

    monkeypatch.setattr(Path, "write_text", fail_write_text)
    with pytest.raises(OSError, match="manifest write failed"):
        write_dataset(
            _candles(_rows(2)),
            symbol="BTCUSDT",
            interval="1d",
            fetched_at_utc=FETCHED_AT,
            raw_sha256="sha256:abc",
            data_dir=data_dir,
        )
    datasets_root = data_dir / "datasets"
    assert not datasets_root.exists() or not any(datasets_root.iterdir())
    staging_root = data_dir / "staging"
    assert not staging_root.exists() or not any(staging_root.iterdir())


def test_failed_publish_leaves_no_dataset_and_no_staging(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data_dir = _data_dir(tmp_path)
    rows = _rows(2)

    def fail_rename(self: Path, target: Any) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(Path, "rename", fail_rename)
    with pytest.raises(DataLabError, match="could not publish dataset"):
        write_dataset(
            _candles(rows),
            symbol="BTCUSDT",
            interval="1d",
            fetched_at_utc=FETCHED_AT,
            raw_sha256="sha256:abc",
            data_dir=data_dir,
        )
    datasets_root = data_dir / "datasets"
    assert not datasets_root.exists() or not any(datasets_root.iterdir())
    staging_root = data_dir / "staging"
    assert not staging_root.exists() or not any(staging_root.iterdir())


def test_successful_publish_leaves_staging_clean_and_single_dataset(tmp_path: Path) -> None:
    data_dir = _data_dir(tmp_path)
    manifest = ingest_binance_spot_klines(
        symbol="BTCUSDT",
        interval="1d",
        start_ms=START,
        end_ms=START + 2 * STEP - 1,
        data_dir=data_dir,
        fetcher=FakeFetcher([_rows(2)]),
        now_ms=NOW,
        fetched_at_utc=FETCHED_AT,
    )
    datasets = list((data_dir / "datasets").iterdir())
    assert [item.name for item in datasets] == [manifest.dataset_id]
    staging_root = data_dir / "staging"
    assert not staging_root.exists() or not any(staging_root.iterdir())
    assert sorted(p.name for p in datasets[0].iterdir()) == ["candles.jsonl", "manifest.json"]


def test_ingest_writes_request_log_with_params_and_outcome(tmp_path: Path) -> None:
    data_dir = _data_dir(tmp_path)
    log_path = tmp_path / "requests.jsonl"
    manifest = ingest_binance_spot_klines(
        symbol="BTCUSDT",
        interval="1d",
        start_ms=START,
        end_ms=START + STEP - 1,
        data_dir=data_dir,
        fetcher=FakeFetcher([_rows(1)]),
        now_ms=NOW,
        fetched_at_utc=FETCHED_AT,
        request_log=log_path,
    )
    records = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines()]
    assert records[0]["url"] == BINANCE_SPOT_KLINES_URL
    assert records[0]["params"]["symbol"] == "BTCUSDT"
    assert records[0]["params"]["startTime"] == START
    assert records[0]["params"]["endTime"] == START + STEP - 1
    assert records[0]["rows"] == 1
    assert records[-1]["event"] == "ingest_complete"
    assert records[-1]["dataset_hash"] == manifest.dataset_hash
    assert records[-1]["candle_count"] == 1
    assert not (data_dir / "staging").exists() or not any((data_dir / "staging").iterdir())


def test_default_request_log_location(tmp_path: Path) -> None:
    data_dir = _data_dir(tmp_path)
    ingest_binance_spot_klines(
        symbol="ETHUSDT",
        interval="4h",
        start_ms=(START // interval_ms("4h")) * interval_ms("4h"),
        end_ms=(START // interval_ms("4h")) * interval_ms("4h") + interval_ms("4h") - 1,
        data_dir=data_dir,
        fetcher=FakeFetcher([[_row((START // interval_ms("4h")) * interval_ms("4h"), step=interval_ms("4h"))]]),
        now_ms=NOW,
        fetched_at_utc=FETCHED_AT,
    )
    logs = list((data_dir / "logs" / "binance_spot_public" / "ETHUSDT" / "4h").glob("*.jsonl"))
    assert len(logs) == 1
    assert json.loads(logs[0].read_text(encoding="utf-8").splitlines()[-1])["event"] == "ingest_complete"


# ── F2.2 live validation (public read-only Binance, opt-in) ────────────────

LIVE_TEST_ENABLED = os.environ.get("OWNEX_INCOME_LAB_LIVE_TEST") == "1"
LIVE_SYMBOLS = ("BTCUSDT", "ETHUSDT")
LIVE_CANDLE_COUNT = 1500
LIVE_PAGE_LIMIT = 1000


def _live_data_dir() -> Path:
    return Path(os.environ.get("OWNEX_INCOME_LAB_LIVE_DIR", "/tmp/ownex-income-lab-live"))


def _last_closed_daily_window(count: int = LIVE_CANDLE_COUNT, now_ms: int | None = None) -> tuple[int, int]:
    step = interval_ms("1d")
    now = int(time.time() * 1000) if now_ms is None else now_ms
    current_open = (now // step) * step
    last_closed_open = current_open - step
    start_open = last_closed_open - (count - 1) * step
    return start_open, last_closed_open + step - 1


@pytest.mark.skipif(not LIVE_TEST_ENABLED, reason="set OWNEX_INCOME_LAB_LIVE_TEST=1 to run public Binance read-only checks")
@pytest.mark.parametrize("symbol", LIVE_SYMBOLS)
def test_live_ingest_1500_daily_candles_is_reproducible(symbol: str) -> None:
    data_dir = _live_data_dir()
    start_ms, end_ms = _last_closed_daily_window()

    first = ingest_binance_spot_klines(
        symbol=symbol,
        interval="1d",
        start_ms=start_ms,
        end_ms=end_ms,
        data_dir=data_dir,
        limit=LIVE_PAGE_LIMIT,
        max_pages=4,
    )
    assert first.symbol == symbol
    assert first.interval == "1d"
    assert first.candle_count == LIVE_CANDLE_COUNT
    assert first.coverage_start_ms == start_ms
    assert first.coverage_end_ms == end_ms
    assert first.excluded_open_candles == 0
    assert first.validation_status == "PASSED"
    assert first.raw_sha256.startswith("sha256:")

    folder = dataset_path(data_dir, first.dataset_id)
    candles_path = folder / "candles.jsonl"
    manifest_path = folder / "manifest.json"
    before = (candles_path.read_bytes(), candles_path.stat().st_mtime_ns, manifest_path.read_bytes(), manifest_path.stat().st_mtime_ns)

    manifest, candles = load_dataset(first.dataset_id, data_dir)
    assert manifest == first
    assert len(candles) == LIVE_CANDLE_COUNT
    assert len(validate_candles(candles, "1d")) == 0

    second = ingest_binance_spot_klines(
        symbol=symbol,
        interval="1d",
        start_ms=start_ms,
        end_ms=end_ms,
        data_dir=data_dir,
        limit=LIVE_PAGE_LIMIT,
        max_pages=4,
    )
    after = (candles_path.read_bytes(), candles_path.stat().st_mtime_ns, manifest_path.read_bytes(), manifest_path.stat().st_mtime_ns)
    assert second == first
    assert before == after

    logs = sorted((data_dir / "logs" / "binance_spot_public" / symbol / "1d").glob("*.jsonl"))
    assert logs
    records = [json.loads(line) for line in logs[-1].read_text(encoding="utf-8").splitlines()]
    requests = [record for record in records if record.get("attempt") == 1 and record.get("event") is None]
    assert 2 <= len(requests) <= 4
    assert all(record["status"] == 200 for record in requests)
