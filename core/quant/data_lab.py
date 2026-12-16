"""OWNEX Income Lab — F2.1 Data Lab (Binance Spot public OHLCV, read-only).

Fetches closed daily/hourly candles from the public Binance Spot klines
endpoint (no API keys, no private endpoints), normalizes them to UTC epoch
milliseconds, validates integrity and stores immutable datasets with a
SHA-256 content hash and a versioned provenance manifest.

Design rules (``docs/architecture/OWNEX_INCOME_LAB_SPEC.md`` section 4.2):
- Never fill gaps, never repair candles, never invent provenance.
- Incomplete or invalid data raises an explicit error.
- Raw API pages and normalized datasets live in separate directories.
- Datasets are immutable: the same content always produces the same hash and
  re-ingesting existing content returns the stored manifest unchanged.
- No order placement, no credentials, no trading permission.

Storage format is canonical JSON Lines (one candle per line, sorted keys,
exact decimal strings). Parquet/DuckDB stay deferred to the isolated quant
environment (the main requirements do not include those dependencies).
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

BINANCE_SPOT_KLINES_URL = "https://api.binance.com/api/v3/klines"
BINANCE_SPOT_PROVIDER = "binance_spot_public"
INGESTION_VERSION = "income-lab-data-v1.0.0"
MANIFEST_VERSION = "income-lab-manifest-v1.0.0"
DEFAULT_FETCH_LIMIT = 1000
MAX_FETCH_PAGES = 10_000
MAX_RETRIES = 3
DEFAULT_RETRY_BACKOFF_SECONDS = 1.0
MAX_TRANSIENT_BACKOFF_SECONDS = 8.0
MAX_RETRY_AFTER_SECONDS = 60.0
HTTP_TIMEOUT_SECONDS = 30

LogSink = Callable[[Mapping[str, Any]], None]

INTERVAL_MS: dict[str, int] = {
    "1h": 3_600_000,
    "4h": 14_400_000,
    "1d": 86_400_000,
}

CANDLE_COLUMNS = (
    "open_time_ms",
    "close_time_ms",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "quote_volume",
)


class DataLabError(ValueError):
    """Base error of the Income Lab Data Lab."""


class DataQualityError(DataLabError):
    """Candles or API rows violate the dataset integrity rules."""

    def __init__(self, issues: Sequence[str]) -> None:
        self.issues = tuple(issues)
        super().__init__("; ".join(self.issues) or "data quality error")


def interval_ms(interval: str) -> int:
    step = INTERVAL_MS.get(interval)
    if step is None:
        raise DataLabError(f"unsupported interval {interval!r}; allowed: {sorted(INTERVAL_MS)}")
    return step


def normalize_symbol(symbol: str) -> str:
    """Accept ``BTC/USDT`` or ``BTCUSDT`` and return the Binance symbol code."""
    if not isinstance(symbol, str):
        raise DataLabError("symbol must be a string")
    code = symbol.strip().replace("/", "").upper()
    if not code or not code.isalnum() or not (4 <= len(code) <= 20):
        raise DataLabError(f"invalid symbol {symbol!r}")
    return code


def _iso_utc(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, tz=UTC).isoformat()


def default_data_dir() -> Path:
    override = os.environ.get("OWNEX_INCOME_LAB_DATA_DIR", "").strip()
    if override:
        return Path(override)
    orion = os.environ.get("ORION_DATA_DIR", "").strip()
    if orion:
        return Path(orion) / "income_lab"
    return Path.home() / ".orion" / "data" / "income_lab"


def _decimal_text(value: Decimal) -> str:
    if value == 0:
        return "0"
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


def _parse_decimal(value: Any, field: str) -> Decimal:
    if isinstance(value, bool) or value is None:
        raise DataQualityError([f"invalid_{field}: {value!r}"])
    try:
        parsed = Decimal(str(value).strip())
    except (InvalidOperation, ValueError) as exc:
        raise DataQualityError([f"invalid_{field}: {value!r}"]) from exc
    if not parsed.is_finite():
        raise DataQualityError([f"non_finite_{field}: {value!r}"])
    return parsed


def _parse_int(value: Any, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise DataQualityError([f"invalid_{field}: {value!r}"])
    return value


@dataclass(frozen=True)
class Candle:
    open_time_ms: int
    close_time_ms: int
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal
    quote_volume: Decimal

    def to_record(self) -> dict[str, Any]:
        return {
            "open_time_ms": self.open_time_ms,
            "close_time_ms": self.close_time_ms,
            "open": _decimal_text(self.open),
            "high": _decimal_text(self.high),
            "low": _decimal_text(self.low),
            "close": _decimal_text(self.close),
            "volume": _decimal_text(self.volume),
            "quote_volume": _decimal_text(self.quote_volume),
        }


def normalize_klines(rows: Sequence[Sequence[Any]], interval: str) -> tuple[Candle, ...]:
    """Parse raw Binance kline rows into validated ``Candle`` objects."""
    interval_ms(interval)
    if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes)):
        raise DataQualityError(["klines_payload_not_a_list"])
    candles: list[Candle] = []
    for index, row in enumerate(rows):
        if not isinstance(row, Sequence) or isinstance(row, (str, bytes)) or len(row) < 8:
            raise DataQualityError([f"truncated_kline_row:{index}"])
        candles.append(
            Candle(
                open_time_ms=_parse_int(row[0], f"open_time_ms_row_{index}"),
                close_time_ms=_parse_int(row[6], f"close_time_ms_row_{index}"),
                open=_parse_decimal(row[1], f"open_row_{index}"),
                high=_parse_decimal(row[2], f"high_row_{index}"),
                low=_parse_decimal(row[3], f"low_row_{index}"),
                close=_parse_decimal(row[4], f"close_row_{index}"),
                volume=_parse_decimal(row[5], f"volume_row_{index}"),
                quote_volume=_parse_decimal(row[7], f"quote_volume_row_{index}"),
            )
        )
    issues = validate_candles(candles, interval)
    if issues:
        raise DataQualityError(issues)
    return tuple(candles)


def validate_candles(candles: Sequence[Candle], interval: str) -> list[str]:
    """Return every integrity issue found; empty list means the dataset is valid."""
    step = interval_ms(interval)
    issues: list[str] = []
    if not candles:
        return ["empty_dataset"]

    seen: set[int] = set()
    previous_open: int | None = None
    for candle in candles:
        open_ms = candle.open_time_ms
        if open_ms % step != 0:
            issues.append(f"unaligned_open_time:{open_ms}")
        if candle.close_time_ms != open_ms + step - 1:
            issues.append(f"incomplete_candle:{open_ms}")
        if open_ms in seen:
            issues.append(f"duplicate_open_time:{open_ms}")
        seen.add(open_ms)
        if previous_open is not None:
            if open_ms < previous_open:
                issues.append(f"unordered_open_time:{open_ms}")
            elif open_ms > previous_open + step:
                issues.append(f"gap_after:{previous_open}:next:{open_ms}")
        previous_open = open_ms

        prices = (candle.open, candle.high, candle.low, candle.close)
        if not all(value.is_finite() for value in (candle.volume, candle.quote_volume, *prices)):
            issues.append(f"non_finite_value:{open_ms}")
            continue
        if any(value <= 0 for value in prices):
            issues.append(f"non_positive_price:{open_ms}")
        if candle.volume < 0 or candle.quote_volume < 0:
            issues.append(f"negative_volume:{open_ms}")
        if candle.low > candle.high:
            issues.append(f"low_above_high:{open_ms}")
        if candle.low > min(candle.open, candle.close) or candle.high < max(candle.open, candle.close):
            issues.append(f"ohlc_inconsistent:{open_ms}")
    return issues


def candles_to_jsonl(candles: Sequence[Candle]) -> str:
    lines = [json.dumps(candle.to_record(), sort_keys=True, separators=(",", ":")) for candle in candles]
    return "\n".join(lines) + ("\n" if lines else "")


def content_hash(candles: Sequence[Candle]) -> str:
    return "sha256:" + hashlib.sha256(candles_to_jsonl(candles).encode("utf-8")).hexdigest()


def _emit(log: LogSink | None, record: Mapping[str, Any]) -> None:
    if log is not None:
        log(dict(record))


def _retry_after_seconds(exc: HTTPError) -> float | None:
    raw = exc.headers.get("Retry-After") if exc.headers is not None else None
    if raw is None:
        return None
    try:
        parsed = float(str(raw).strip())
    except ValueError:
        return None
    if parsed != parsed or parsed < 0:  # NaN or negative
        return None
    return min(parsed, MAX_RETRY_AFTER_SECONDS)


def _transient_backoff(attempt: int) -> float:
    """Bounded exponential backoff for HTTP 5xx and transient network errors."""
    return min(DEFAULT_RETRY_BACKOFF_SECONDS * (2 ** (attempt - 1)), MAX_TRANSIENT_BACKOFF_SECONDS)


def request_json(
    url: str,
    params: Mapping[str, Any],
    *,
    opener: Callable[..., Any] = urlopen,
    sleep: Callable[[float], None] = time.sleep,
    max_retries: int = MAX_RETRIES,
    log: LogSink | None = None,
) -> Any:
    """GET a public JSON endpoint. Bounded retries on HTTP 429 and transient errors, stop on HTTP 418."""
    ordered_params = {key: params[key] for key in sorted(params)}
    query = urlencode(ordered_params)
    full_url = f"{url}?{query}"
    attempt = 0
    while True:
        attempt += 1
        record: dict[str, Any] = {"url": url, "params": dict(ordered_params), "attempt": attempt}
        try:
            request = Request(full_url, headers={"User-Agent": "OWNEX-IncomeLab/1.0"}, method="GET")
            with opener(request, timeout=HTTP_TIMEOUT_SECONDS) as response:  # noqa: S310 — fixed https URL constant
                status = int(getattr(response, "status", 200))
                payload = json.loads(response.read().decode("utf-8"))
            record["status"] = status
            record["rows"] = len(payload) if isinstance(payload, list) else None
            _emit(log, record)
            return payload
        except HTTPError as exc:
            status = int(exc.code)
            retry_after = _retry_after_seconds(exc)
            record["status"] = status
            record["retry_after_seconds"] = retry_after
            if status == 418:
                record["error"] = "http_418_banned"
                _emit(log, record)
                raise DataLabError(f"provider banned the client (HTTP 418) for {url}; stop without retry") from exc
            if status == 429 and attempt <= max_retries:
                delay = retry_after if retry_after is not None else _transient_backoff(attempt)
                record["error"] = "http_429_rate_limited"
                record["sleep_seconds"] = delay
                _emit(log, record)
                sleep(delay)
                continue
            if 500 <= status <= 599 and attempt <= max_retries:
                delay = _transient_backoff(attempt)
                record["error"] = f"http_{status}_transient"
                record["sleep_seconds"] = delay
                _emit(log, record)
                sleep(delay)
                continue
            record["error"] = f"http_{status}"
            _emit(log, record)
            raise DataLabError(f"provider error HTTP {status} for {url}") from exc
        except (URLError, TimeoutError, OSError) as exc:
            if attempt <= max_retries:
                delay = _transient_backoff(attempt)
                record["status"] = None
                record["error"] = f"{type(exc).__name__}_transient"
                record["sleep_seconds"] = delay
                _emit(log, record)
                sleep(delay)
                continue
            record["status"] = None
            record["error"] = type(exc).__name__
            _emit(log, record)
            raise DataLabError(f"request failed for {url}: {type(exc).__name__}") from exc
        except json.JSONDecodeError as exc:
            record["status"] = None
            record["error"] = "JSONDecodeError"
            _emit(log, record)
            raise DataLabError(f"request failed for {url}: JSONDecodeError") from exc


def _http_get_json(url: str, params: Mapping[str, Any]) -> Any:
    return request_json(url, params)


Fetcher = Callable[[str, Mapping[str, Any]], Any]


def jsonl_log_sink(path: str | Path) -> LogSink:
    """Return a log sink that appends one JSON object per line to ``path``."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)

    def sink(record: Mapping[str, Any]) -> None:
        line = json.dumps(dict(record), sort_keys=True, separators=(",", ":"))
        with target.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")

    return sink


@dataclass(frozen=True)
class KlinesFetch:
    pages: tuple[list[Any], ...]
    rows: tuple[list[Any], ...]


def fetch_binance_spot_klines(
    *,
    symbol: str,
    interval: str,
    start_ms: int,
    end_ms: int,
    fetcher: Fetcher | None = None,
    limit: int = DEFAULT_FETCH_LIMIT,
    max_pages: int = MAX_FETCH_PAGES,
    max_retries: int = MAX_RETRIES,
    sleep: Callable[[float], None] = time.sleep,
    log: LogSink | None = None,
) -> KlinesFetch:
    """Read public klines in [start_ms, end_ms]. GET only, no credentials."""
    code = normalize_symbol(symbol)
    interval_ms(interval)
    if not isinstance(start_ms, int) or not isinstance(end_ms, int) or isinstance(start_ms, bool) or isinstance(end_ms, bool):
        raise DataLabError("start_ms and end_ms must be integers")
    if start_ms < 0 or end_ms <= start_ms:
        raise DataLabError("end_ms must be greater than start_ms")
    if not (1 <= limit <= 1000):
        raise DataLabError("limit must be between 1 and 1000")

    pages: list[list[Any]] = []
    rows: list[list[Any]] = []
    cursor = start_ms
    for _ in range(max_pages):
        params = {
            "symbol": code,
            "interval": interval,
            "startTime": cursor,
            "endTime": end_ms,
            "limit": limit,
        }
        if fetcher is None:
            page = request_json(BINANCE_SPOT_KLINES_URL, params, sleep=sleep, max_retries=max_retries, log=log)
        else:
            page = fetcher(BINANCE_SPOT_KLINES_URL, params)
            _emit(
                log,
                {"url": BINANCE_SPOT_KLINES_URL, "params": dict(params), "attempt": 1, "status": None, "rows": len(page) if isinstance(page, list) else None},
            )
        if not isinstance(page, list):
            raise DataLabError(f"unexpected klines payload: {type(page).__name__}")
        pages.append(page)
        if not page:
            break
        for row in page:
            if not isinstance(row, list):
                raise DataLabError("unexpected kline row: expected a list")
        rows.extend(page)
        last_close = page[-1][6] if len(page[-1]) > 6 else None
        if len(page) < limit or not isinstance(last_close, int):
            break
        if last_close + 1 > end_ms:
            break
        cursor = last_close + 1
    else:
        raise DataLabError(f"pagination exceeded max_pages={max_pages}")
    return KlinesFetch(pages=tuple(pages), rows=tuple(rows))


def write_raw_pages(pages: Sequence[Sequence[Any]], *, symbol: str, interval: str, data_dir: str | Path | None = None) -> str:
    """Store raw API pages under raw/ and return their SHA-256 (``sha256:<hex>``)."""
    code = normalize_symbol(symbol)
    interval_ms(interval)
    root = Path(data_dir) if data_dir is not None else default_data_dir()
    payload = json.dumps([list(page) for page in pages], sort_keys=True, separators=(",", ":")).encode("utf-8")
    digest = "sha256:" + hashlib.sha256(payload).hexdigest()
    raw_path = root / "raw" / BINANCE_SPOT_PROVIDER / code / interval / f"{digest.split(':', 1)[1]}.json"
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    if raw_path.exists():
        if raw_path.read_bytes() != payload:
            raise DataLabError(f"raw file {raw_path} exists with different content")
        return digest
    tmp_path = raw_path.with_name(f".{raw_path.name}.{os.getpid()}.{time.time_ns()}.tmp")
    try:
        tmp_path.write_bytes(payload)
        tmp_path.replace(raw_path)
    finally:
        tmp_path.unlink(missing_ok=True)
    return digest


@dataclass(frozen=True)
class DatasetManifest:
    manifest_version: str
    dataset_id: str
    dataset_hash: str
    provider: str
    source_url: str
    symbol: str
    interval: str
    timeframe_ms: int
    coverage_start_ms: int
    coverage_end_ms: int
    coverage_start_utc: str
    coverage_end_utc: str
    candle_count: int
    fetched_at_utc: str
    raw_sha256: str
    validation_status: str
    excluded_open_candles: int
    columns: tuple[str, ...]
    storage_format: str
    ingestion_version: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "manifest_version": self.manifest_version,
            "dataset_id": self.dataset_id,
            "dataset_hash": self.dataset_hash,
            "provider": self.provider,
            "source_url": self.source_url,
            "symbol": self.symbol,
            "interval": self.interval,
            "timeframe_ms": self.timeframe_ms,
            "coverage_start_ms": self.coverage_start_ms,
            "coverage_end_ms": self.coverage_end_ms,
            "coverage_start_utc": self.coverage_start_utc,
            "coverage_end_utc": self.coverage_end_utc,
            "candle_count": self.candle_count,
            "fetched_at_utc": self.fetched_at_utc,
            "raw_sha256": self.raw_sha256,
            "validation_status": self.validation_status,
            "excluded_open_candles": self.excluded_open_candles,
            "columns": list(self.columns),
            "storage_format": self.storage_format,
            "ingestion_version": self.ingestion_version,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> DatasetManifest:
        return cls(
            manifest_version=str(data["manifest_version"]),
            dataset_id=str(data["dataset_id"]),
            dataset_hash=str(data["dataset_hash"]),
            provider=str(data["provider"]),
            source_url=str(data["source_url"]),
            symbol=str(data["symbol"]),
            interval=str(data["interval"]),
            timeframe_ms=int(data["timeframe_ms"]),
            coverage_start_ms=int(data["coverage_start_ms"]),
            coverage_end_ms=int(data["coverage_end_ms"]),
            coverage_start_utc=str(data["coverage_start_utc"]),
            coverage_end_utc=str(data["coverage_end_utc"]),
            candle_count=int(data["candle_count"]),
            fetched_at_utc=str(data["fetched_at_utc"]),
            raw_sha256=str(data["raw_sha256"]),
            validation_status=str(data["validation_status"]),
            excluded_open_candles=int(data["excluded_open_candles"]),
            columns=tuple(str(item) for item in data["columns"]),
            storage_format=str(data["storage_format"]),
            ingestion_version=str(data["ingestion_version"]),
        )


def _dataset_id(symbol: str, interval: str, start_ms: int, end_ms: int, dataset_hash: str) -> str:
    short_hash = dataset_hash.split(":", 1)[1][:12]
    return f"binance-spot-{symbol.lower()}-{interval}-{start_ms}-{end_ms}-{short_hash}"


def dataset_path(data_dir: str | Path, dataset_id: str) -> Path:
    return Path(data_dir) / "datasets" / dataset_id


def load_dataset(dataset_id: str, data_dir: str | Path | None = None) -> tuple[DatasetManifest, tuple[Candle, ...]]:
    """Load a stored dataset and verify that its bytes still match the manifest hash."""
    root = Path(data_dir) if data_dir is not None else default_data_dir()
    folder = dataset_path(root, dataset_id)
    manifest_path = folder / "manifest.json"
    candles_path = folder / "candles.jsonl"
    if not manifest_path.is_file() or not candles_path.is_file():
        raise DataLabError(f"dataset {dataset_id!r} not found in {root}")
    manifest = DatasetManifest.from_dict(json.loads(manifest_path.read_text(encoding="utf-8")))
    payload = candles_path.read_bytes()
    actual = "sha256:" + hashlib.sha256(payload).hexdigest()
    if actual != manifest.dataset_hash:
        raise DataLabError(f"dataset {dataset_id!r} content hash mismatch: expected {manifest.dataset_hash}, got {actual}")
    candles: list[Candle] = []
    for line in payload.decode("utf-8").splitlines():
        record = json.loads(line)
        candles.append(
            Candle(
                open_time_ms=int(record["open_time_ms"]),
                close_time_ms=int(record["close_time_ms"]),
                open=Decimal(record["open"]),
                high=Decimal(record["high"]),
                low=Decimal(record["low"]),
                close=Decimal(record["close"]),
                volume=Decimal(record["volume"]),
                quote_volume=Decimal(record["quote_volume"]),
            )
        )
    return manifest, tuple(candles)


def write_dataset(
    candles: Sequence[Candle],
    *,
    symbol: str,
    interval: str,
    fetched_at_utc: str,
    raw_sha256: str,
    excluded_open_candles: int = 0,
    data_dir: str | Path | None = None,
) -> DatasetManifest:
    """Persist an immutable dataset; existing identical content is never rewritten."""
    code = normalize_symbol(symbol)
    step = interval_ms(interval)
    issues = validate_candles(candles, interval)
    if issues:
        raise DataQualityError(issues)
    if not isinstance(fetched_at_utc, str) or not fetched_at_utc.strip():
        raise DataLabError("fetched_at_utc is required")
    if not isinstance(raw_sha256, str) or not raw_sha256.startswith("sha256:"):
        raise DataLabError("raw_sha256 must be a sha256:<hex> string")
    if isinstance(excluded_open_candles, bool) or not isinstance(excluded_open_candles, int) or excluded_open_candles < 0:
        raise DataLabError("excluded_open_candles must be a non-negative integer")

    ordered = tuple(candles)
    payload = candles_to_jsonl(ordered).encode("utf-8")
    digest = "sha256:" + hashlib.sha256(payload).hexdigest()
    start_ms = ordered[0].open_time_ms
    end_ms = ordered[-1].close_time_ms
    dataset_id = _dataset_id(code, interval, start_ms, end_ms, digest)
    root = Path(data_dir) if data_dir is not None else default_data_dir()
    folder = dataset_path(root, dataset_id)

    if folder.exists():
        manifest, stored = load_dataset(dataset_id, root)
        if manifest.dataset_hash != digest or candles_to_jsonl(stored) != payload.decode("utf-8"):
            raise DataLabError(f"existing dataset {dataset_id!r} differs; datasets are immutable")
        return manifest

    manifest = DatasetManifest(
        manifest_version=MANIFEST_VERSION,
        dataset_id=dataset_id,
        dataset_hash=digest,
        provider=BINANCE_SPOT_PROVIDER,
        source_url=BINANCE_SPOT_KLINES_URL,
        symbol=code,
        interval=interval,
        timeframe_ms=step,
        coverage_start_ms=start_ms,
        coverage_end_ms=end_ms,
        coverage_start_utc=_iso_utc(start_ms),
        coverage_end_utc=_iso_utc(end_ms),
        candle_count=len(ordered),
        fetched_at_utc=fetched_at_utc.strip(),
        raw_sha256=raw_sha256,
        validation_status="PASSED",
        excluded_open_candles=excluded_open_candles,
        columns=CANDLE_COLUMNS,
        storage_format="jsonl",
        ingestion_version=INGESTION_VERSION,
    )
    staging_root = root / "staging"
    staging = staging_root / f"{dataset_id}.{os.getpid()}.{time.time_ns()}"
    staging.mkdir(parents=True, exist_ok=False)
    try:
        (staging / "candles.jsonl").write_bytes(payload)
        written = (staging / "candles.jsonl").read_bytes()
        if "sha256:" + hashlib.sha256(written).hexdigest() != digest:
            raise DataLabError("staged candles hash mismatch")
        (staging / "manifest.json").write_text(json.dumps(manifest.to_dict(), indent=2, sort_keys=True) + "\n", encoding="utf-8")
        folder.parent.mkdir(parents=True, exist_ok=True)
        try:
            staging.rename(folder)
        except OSError as exc:
            raise DataLabError(f"could not publish dataset {dataset_id!r}: {exc}") from exc
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return manifest


def ingest_binance_spot_klines(
    *,
    symbol: str,
    interval: str,
    start_ms: int,
    end_ms: int,
    data_dir: str | Path | None = None,
    fetcher: Fetcher | None = None,
    now_ms: int | None = None,
    fetched_at_utc: str | None = None,
    limit: int = DEFAULT_FETCH_LIMIT,
    max_pages: int = MAX_FETCH_PAGES,
    max_retries: int = MAX_RETRIES,
    sleep: Callable[[float], None] = time.sleep,
    request_log: str | Path | None = None,
) -> DatasetManifest:
    """Fetch public closed candles, validate them and store an immutable dataset."""
    code = normalize_symbol(symbol)
    step = interval_ms(interval)
    root = Path(data_dir) if data_dir is not None else default_data_dir()
    log_path = (
        Path(request_log) if request_log is not None else root / "logs" / BINANCE_SPOT_PROVIDER / code / interval / f"ingest-{int(time.time() * 1000)}.jsonl"
    )
    log = jsonl_log_sink(log_path)
    fetched = fetch_binance_spot_klines(
        symbol=code,
        interval=interval,
        start_ms=start_ms,
        end_ms=end_ms,
        fetcher=fetcher,
        limit=limit,
        max_pages=max_pages,
        max_retries=max_retries,
        sleep=sleep,
        log=log,
    )
    now = int(time.time() * 1000) if now_ms is None else now_ms
    if isinstance(now, bool) or not isinstance(now, int):
        raise DataLabError("now_ms must be an integer")

    candles: list[Candle] = []
    excluded_open = 0
    issues: list[str] = []
    for row in fetched.rows:
        parsed = normalize_klines([row], interval)[0]
        if parsed.close_time_ms >= now:
            excluded_open += 1
            continue
        if parsed.open_time_ms < start_ms or parsed.close_time_ms > end_ms:
            issues.append(f"out_of_requested_range:{parsed.open_time_ms}")
            continue
        candles.append(parsed)
    if issues:
        raise DataQualityError(issues)
    if not candles:
        raise DataQualityError(["no_closed_candles_in_range"])
    dataset_issues = validate_candles(candles, interval)
    if dataset_issues:
        raise DataQualityError(dataset_issues)
    if candles[0].close_time_ms - candles[0].open_time_ms + 1 != step:
        raise DataQualityError(["incomplete_first_candle"])

    fetched_at = fetched_at_utc or datetime.now(UTC).replace(microsecond=0).isoformat()
    raw_sha256 = write_raw_pages(fetched.pages, symbol=code, interval=interval, data_dir=root)
    manifest = write_dataset(
        candles,
        symbol=code,
        interval=interval,
        fetched_at_utc=fetched_at,
        raw_sha256=raw_sha256,
        excluded_open_candles=excluded_open,
        data_dir=root,
    )
    log(
        {
            "event": "ingest_complete",
            "symbol": code,
            "interval": interval,
            "start_ms": start_ms,
            "end_ms": end_ms,
            "candle_count": manifest.candle_count,
            "excluded_open_candles": manifest.excluded_open_candles,
            "dataset_id": manifest.dataset_id,
            "dataset_hash": manifest.dataset_hash,
        }
    )
    return manifest
