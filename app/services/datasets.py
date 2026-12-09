"""CSV import service: validate, quarantine, persist candles durably, record metadata."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import datetime

import pandas as pd
from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from app.core.calendar import IST, TradingCalendar
from app.domain.types import AdjustmentStatus, Timeframe
from app.marketdata.csv_loader import (
    CsvFileError,
    Rejection,
    parse_csv,
    quarantine_report,
)
from app.persistence.models import Candle, Dataset, Instrument
from app.services import audit

SYMBOL_RE = re.compile(r"^[A-Z0-9&_-]{1,32}$")
MAX_UPLOAD_BYTES = 50 * 1024 * 1024
SOURCE_LABEL_UPLOADED = "UPLOADED"


class ImportRejected(Exception):
    """The request was understood but the data cannot be imported (maps to HTTP 4xx)."""

    def __init__(self, status: int, code: str, message: str, details: object | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.details = details


@dataclass(frozen=True)
class ImportOutcome:
    dataset: Dataset
    rejections: list[Rejection]
    warnings: list[str]


def get_or_create_instrument(session: Session, symbol: str, now_ts: int) -> Instrument:
    inst = session.scalar(
        select(Instrument).where(
            Instrument.exchange == "NSE", Instrument.symbol == symbol, Instrument.series == "EQ"
        )
    )
    if inst is None:
        inst = Instrument(exchange="NSE", symbol=symbol, series="EQ", created_at=now_ts)
        session.add(inst)
        session.flush()
    return inst


def count_missing_bars(
    calendar: TradingCalendar, timeframe: Timeframe, present: set[int], first_ts: int, last_ts: int
) -> int:
    start = datetime.fromtimestamp(first_ts, tz=IST).date()
    end = datetime.fromtimestamp(last_ts, tz=IST).date()
    expected = [
        t for t in calendar.expected_bar_opens(timeframe, start, end) if first_ts <= t <= last_ts
    ]
    return sum(1 for t in expected if t not in present)


def import_csv(
    session: Session,
    calendar: TradingCalendar,
    *,
    raw: bytes,
    file_name: str | None,
    symbol: str,
    timeframe: str,
    timezone_name: str,
    adjustment_status: str,
    now_ts: int,
    correlation_id: str | None = None,
) -> ImportOutcome:
    symbol = symbol.strip().upper()
    if not SYMBOL_RE.match(symbol):
        raise ImportRejected(
            422, "invalid_symbol", "Symbol must be 1-32 characters: A-Z, 0-9, & _ -"
        )
    try:
        tf = Timeframe(timeframe)
    except ValueError:
        raise ImportRejected(
            422, "invalid_timeframe", f"timeframe must be one of {[t.value for t in Timeframe]}"
        ) from None
    try:
        adj = AdjustmentStatus(adjustment_status)
    except ValueError:
        raise ImportRejected(
            422,
            "invalid_adjustment_status",
            f"adjustment_status must be one of {[a.value for a in AdjustmentStatus]}",
        ) from None
    if file_name is not None and not file_name.lower().endswith(".csv"):
        raise ImportRejected(415, "not_csv", "Only .csv files are accepted")
    if len(raw) > MAX_UPLOAD_BYTES:
        raise ImportRejected(413, "file_too_large", f"File exceeds {MAX_UPLOAD_BYTES} bytes")

    try:
        parsed = parse_csv(raw, timeframe=tf, timezone_name=timezone_name, calendar=calendar)
    except CsvFileError as exc:
        raise ImportRejected(422, exc.code, exc.message, exc.details) from None

    digest = hashlib.sha256(raw).hexdigest()
    inst = get_or_create_instrument(session, symbol, now_ts)
    existing = session.scalar(
        select(Dataset).where(
            Dataset.instrument_id == inst.id,
            Dataset.timeframe == tf.value,
            Dataset.sha256 == digest,
        )
    )
    if existing is not None:
        raise ImportRejected(
            409,
            "dataset_already_imported",
            "This exact file was already imported for this symbol and timeframe",
            {"dataset_id": existing.id},
        )

    rejections = list(parsed.rejections)
    frame = parsed.candles
    duplicates_existing = 0
    if not frame.empty:
        lo, hi = int(frame["ts"].iloc[0]), int(frame["ts"].iloc[-1])
        stored = {
            r.ts: r
            for r in session.scalars(
                select(Candle).where(
                    Candle.instrument_id == inst.id,
                    Candle.timeframe == tf.value,
                    Candle.ts >= lo,
                    Candle.ts <= hi,
                )
            )
        }
        keep_rows = []
        for i, (ts, o, h, low, c, v) in enumerate(_rows(frame)):
            prior = stored.get(ts)
            if prior is None:
                keep_rows.append(i)
            elif (prior.open, prior.high, prior.low, prior.close, prior.volume) == (
                o,
                h,
                low,
                c,
                v,
            ):
                duplicates_existing += 1
            else:
                rejections.append(
                    Rejection(
                        0,
                        "conflicts_with_stored_candle",
                        f"A different candle is already stored for ts={ts}; not overwritten",
                        (str(ts), str(o), str(h), str(low), str(c), str(v)),
                    )
                )
        frame = frame.iloc[keep_rows].reset_index(drop=True)

    if frame.empty and duplicates_existing == 0:
        raise ImportRejected(
            422,
            "no_valid_rows",
            "No valid rows to import; see rejected rows",
            {
                "rows_total": parsed.rows_total,
                "rejected": [_rejection_json(r) for r in rejections[:50]],
                "rejected_total": len(rejections),
            },
        )

    first_ts = int(frame["ts"].iloc[0]) if not frame.empty else None
    last_ts = int(frame["ts"].iloc[-1]) if not frame.empty else None
    missing = 0
    if first_ts is not None and last_ts is not None:
        missing = count_missing_bars(calendar, tf, {int(t) for t in frame["ts"]}, first_ts, last_ts)

    dataset = Dataset(
        instrument_id=inst.id,
        timeframe=tf.value,
        source="csv",
        data_source_label=SOURCE_LABEL_UPLOADED,
        file_name=file_name,
        sha256=digest,
        timezone=timezone_name,
        adjustment_status=adj.value,
        rows_total=parsed.rows_total,
        rows_accepted=len(frame),
        rows_quarantined=len(rejections),
        rows_duplicate_existing=duplicates_existing,
        first_ts=first_ts,
        last_ts=last_ts,
        missing_bars=missing,
        quarantine_csv=quarantine_report(rejections) if rejections else None,
        created_at=now_ts,
    )
    session.add(dataset)
    session.flush()
    if not frame.empty:
        _insert_candles(session, inst.id, tf.value, dataset.id, frame)

    warnings = _warnings(adj, calendar, first_ts, last_ts, missing, len(rejections))
    audit.record(
        session,
        ts=now_ts,
        action="dataset.import_csv",
        entity_type="dataset",
        entity_id=dataset.id,
        correlation_id=correlation_id,
        details={
            "symbol": symbol,
            "timeframe": tf.value,
            "sha256": digest,
            "rows_total": parsed.rows_total,
            "rows_accepted": dataset.rows_accepted,
            "rows_quarantined": dataset.rows_quarantined,
        },
    )
    session.commit()
    return ImportOutcome(dataset=dataset, rejections=rejections, warnings=warnings)


def _insert_candles(
    session: Session, instrument_id: int, timeframe: str, dataset_id: int, frame: pd.DataFrame
) -> None:
    session.execute(
        insert(Candle),
        [
            {
                "instrument_id": instrument_id,
                "timeframe": timeframe,
                "ts": ts,
                "open": o,
                "high": h,
                "low": low,
                "close": c,
                "volume": v,
                "dataset_id": dataset_id,
            }
            for ts, o, h, low, c, v in _rows(frame)
        ],
    )


def _rows(frame: pd.DataFrame) -> list[tuple[int, float, float, float, float, int]]:
    return list(
        zip(
            (int(x) for x in frame["ts"].tolist()),
            (float(x) for x in frame["open"].tolist()),
            (float(x) for x in frame["high"].tolist()),
            (float(x) for x in frame["low"].tolist()),
            (float(x) for x in frame["close"].tolist()),
            (int(x) for x in frame["volume"].tolist()),
            strict=True,
        )
    )


def _warnings(
    adj: AdjustmentStatus,
    calendar: TradingCalendar,
    first_ts: int | None,
    last_ts: int | None,
    missing: int,
    quarantined: int,
) -> list[str]:
    out: list[str] = []
    if adj is not AdjustmentStatus.ADJUSTED:
        out.append(
            f"Adjustment status is '{adj.value}': prices may be distorted across splits, bonuses "
            "or other corporate actions in this range."
        )
    if quarantined:
        out.append(f"{quarantined} row(s) were quarantined; download the error report.")
    if missing:
        out.append(f"{missing} expected bar(s) are missing from the session grid.")
    if first_ts is not None and last_ts is not None:
        years = {
            datetime.fromtimestamp(t, tz=IST).year for t in (first_ts, last_ts)
        } & calendar.unverified_years
        for y in sorted(years):
            out.append(
                f"The {y} NSE holiday list is unverified; holidays are not excluded, so "
                "missing-bar counts may include market holidays."
            )
    return out


def _rejection_json(r: Rejection) -> dict[str, object]:
    return {"row_number": r.row_number, "reason": r.reason, "message": r.message}
