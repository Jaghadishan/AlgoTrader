"""CSV candle parsing and validation. Pure: bytes in, candles + rejections out.

File-level problems (empty file, bad encoding, missing columns, bad timezone) raise
``CsvFileError``.
Row-level problems never drop data silently: each bad row becomes a ``Rejection`` (quarantine).
"""

from __future__ import annotations

import csv
import io
import math
from dataclasses import dataclass, field
from datetime import UTC, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pandas as pd

from app.core.calendar import IST, TradingCalendar
from app.domain.types import Timeframe

REQUIRED_COLUMNS = ("timestamp", "open", "high", "low", "close", "volume")
MAX_ROWS = 2_000_000


class CsvFileError(Exception):
    def __init__(self, code: str, message: str, details: object | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details


@dataclass(frozen=True)
class Rejection:
    row_number: int  # 1-based data row (header is row 0)
    reason: str
    message: str
    raw: tuple[str, ...]


@dataclass
class ParseResult:
    candles: pd.DataFrame
    rejections: list[Rejection] = field(default_factory=list)
    rows_total: int = 0


def resolve_timezone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        raise CsvFileError("invalid_timezone", f"Unknown timezone {name!r}") from None


def _parse_epoch_or_datetime(text: str, tz: ZoneInfo) -> int:
    value = text.strip()
    if not value:
        raise ValueError("empty timestamp")
    try:
        number = float(value)
    except ValueError:
        number = math.nan
    if not math.isnan(number):
        if not math.isfinite(number) or number <= 0:
            raise ValueError("epoch must be a positive number")
        return int(number / 1000 if number >= 1e11 else number)
    iso = value.replace("Z", "+00:00") if value.endswith("Z") else value
    parsed = datetime.fromisoformat(iso)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=tz)
    return int(parsed.astimezone(UTC).timestamp())


def _to_float(text: str, name: str) -> float:
    try:
        value = float(text.strip())
    except ValueError:
        raise ValueError(f"{name} is not numeric") from None
    if not math.isfinite(value):
        raise ValueError(f"{name} is not finite")
    return value


def parse_csv(
    raw: bytes,
    *,
    timeframe: Timeframe,
    timezone_name: str,
    calendar: TradingCalendar,
) -> ParseResult:
    tz = resolve_timezone(timezone_name)
    if not raw.strip():
        raise CsvFileError("empty_file", "The file is empty")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise CsvFileError("invalid_encoding", "The file must be UTF-8 text") from None
    reader = csv.reader(io.StringIO(text))
    try:
        header = next(reader)
    except StopIteration:
        raise CsvFileError("empty_file", "The file is empty") from None
    names = [h.strip().lower() for h in header]
    missing = [c for c in REQUIRED_COLUMNS if c not in names]
    if missing:
        raise CsvFileError(
            "missing_columns",
            f"Missing required column(s): {', '.join(missing)}",
            {"required": list(REQUIRED_COLUMNS), "found": names},
        )
    if len(set(names)) != len(names):
        raise CsvFileError("duplicate_columns", "The header has duplicate column names")
    idx = {c: names.index(c) for c in REQUIRED_COLUMNS}

    good: list[tuple[int, int, float, float, float, float, int, tuple[str, ...]]] = []
    rejections: list[Rejection] = []
    total = 0
    for row_number, row in enumerate(reader, start=1):
        if not any(cell.strip() for cell in row):
            continue  # blank line
        total += 1
        if total > MAX_ROWS:
            raise CsvFileError("too_many_rows", f"More than {MAX_ROWS} rows")
        raw_row = tuple(row)

        def reject(
            reason: str, message: str, rn: int = row_number, rr: tuple[str, ...] = raw_row
        ) -> None:
            rejections.append(Rejection(rn, reason, message, rr))

        if len(row) < len(names):
            reject("short_row", f"Row has {len(row)} fields, header has {len(names)}")
            continue
        try:
            ts = _parse_epoch_or_datetime(row[idx["timestamp"]], tz)
        except (ValueError, OverflowError, OSError) as exc:
            reject("unparsable_timestamp", f"Cannot parse timestamp: {exc}")
            continue
        try:
            o = _to_float(row[idx["open"]], "open")
            h = _to_float(row[idx["high"]], "high")
            low = _to_float(row[idx["low"]], "low")
            c = _to_float(row[idx["close"]], "close")
            v_float = _to_float(row[idx["volume"]], "volume")
        except ValueError as exc:
            reject("non_numeric", str(exc))
            continue
        if min(o, h, low, c) <= 0:
            reject("non_positive_price", "Prices must be positive")
            continue
        if h < low:
            reject("high_below_low", f"high {h} < low {low}")
            continue
        if not (low <= o <= h):
            reject("open_outside_range", f"open {o} outside [{low}, {h}]")
            continue
        if not (low <= c <= h):
            reject("close_outside_range", f"close {c} outside [{low}, {h}]")
            continue
        if v_float < 0:
            reject("negative_volume", f"volume {v_float} < 0")
            continue
        if v_float != int(v_float):
            reject("non_integer_volume", f"volume {v_float} is not a whole number")
            continue

        local = datetime.fromtimestamp(ts, tz=IST)
        if timeframe is Timeframe.D1:
            if not calendar.is_trading_day(local.date()):
                reject("non_trading_day", f"{local.date()} is not an NSE trading day")
                continue
            ts = calendar.daily_bar_open(local.date())
        else:
            if not calendar.bar_open_in_session(ts):
                reject(
                    "outside_session",
                    f"{local:%Y-%m-%d %H:%M} IST is outside the NSE session (09:15-15:30)",
                )
                continue
            if not calendar.aligned_to_grid(timeframe, ts):
                reject("off_grid", f"{local:%H:%M} IST is not on the {timeframe.value} bar grid")
                continue
        good.append((row_number, ts, o, h, low, c, int(v_float), raw_row))

    # Duplicate timestamps: quarantine every row that shares one (we cannot know which is right).
    counts: dict[int, int] = {}
    for item in good:
        counts[item[1]] = counts.get(item[1], 0) + 1
    kept = []
    for item in good:
        if counts[item[1]] > 1:
            rejections.append(
                Rejection(
                    item[0], "duplicate_timestamp", "Timestamp appears more than once", item[7]
                )
            )
        else:
            kept.append(item)
    kept.sort(key=lambda r: r[1])
    rejections.sort(key=lambda r: r.row_number)
    frame = pd.DataFrame(
        {
            "ts": pd.Series([r[1] for r in kept], dtype="int64"),
            "open": pd.Series([r[2] for r in kept], dtype="float64"),
            "high": pd.Series([r[3] for r in kept], dtype="float64"),
            "low": pd.Series([r[4] for r in kept], dtype="float64"),
            "close": pd.Series([r[5] for r in kept], dtype="float64"),
            "volume": pd.Series([r[6] for r in kept], dtype="int64"),
        }
    )
    return ParseResult(candles=frame, rejections=rejections, rows_total=total)


def quarantine_report(rejections: list[Rejection]) -> str:
    """CSV text of rejected rows for download: never silently dropped."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["row_number", "reason", "message", "original_row"])
    for r in rejections:
        writer.writerow([r.row_number, r.reason, r.message, ",".join(r.raw)])
    return out.getvalue()
