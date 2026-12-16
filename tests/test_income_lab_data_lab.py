"""F2.1 Data Lab tests: offline fixtures only (no network, no Binance credentials)."""

from __future__ import annotations

import json
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from typing import Any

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

    pretty = _candles([_row(START, open_="100.5000", high="101.000", low="99.000", close="100.0000"), _row(START + STEP, open_="101.500", close="101.00", high="102.00", low="100.00")])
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
