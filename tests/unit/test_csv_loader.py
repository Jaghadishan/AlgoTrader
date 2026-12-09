from __future__ import annotations

import pytest

from app.core.calendar import TradingCalendar
from app.domain.types import Timeframe
from app.marketdata.csv_loader import CsvFileError, parse_csv, quarantine_report

CAL = TradingCalendar()
HEADER = "timestamp,open,high,low,close,volume\n"


def parse(body: str, tf: Timeframe = Timeframe.M5, tz: str = "Asia/Kolkata"):  # type: ignore[no-untyped-def]
    return parse_csv((HEADER + body).encode(), timeframe=tf, timezone_name=tz, calendar=CAL)


def reasons(result) -> dict[int, str]:  # type: ignore[no-untyped-def]
    return {r.row_number: r.reason for r in result.rejections}


def test_valid_rows_sorted_and_timestamps_are_utc_epoch_of_bar_open() -> None:
    res = parse("2026-01-05 09:20:00,10,11,9,10.5,100\n2026-01-05 09:15:00,10,11,9,10,50\n")
    assert res.rejections == []
    assert res.candles["ts"].tolist() == sorted(res.candles["ts"].tolist())
    # 09:15 IST = 03:45 UTC
    assert res.candles["ts"].iloc[0] == 1767584700


def test_each_row_rejection_reason() -> None:
    body = "\n".join(
        [
            "garbage,1,2,3,4,5",  # 1 unparsable timestamp
            "2026-01-05 09:15:00,abc,11,9,10,5",  # 2 non numeric
            "2026-01-05 09:20:00,0,11,9,10,5",  # 3 non positive
            "2026-01-05 09:25:00,10,9,11,10,5",  # 4 high < low
            "2026-01-05 09:30:00,12,11,9,10,5",  # 5 open outside
            "2026-01-05 09:35:00,10,11,9,12,5",  # 6 close outside
            "2026-01-05 09:40:00,10,11,9,10,-1",  # 7 negative volume
            "2026-01-05 09:45:00,10,11,9,10,1.5",  # 8 non-integer volume
            "2026-01-05 08:00:00,10,11,9,10,5",  # 9 outside session
            "2026-01-05 09:17:00,10,11,9,10,5",  # 10 off grid
            "2026-01-03 09:15:00,10,11,9,10,5",  # 11 Saturday
            "2026-01-05 10:00:00,10,11,9,10",  # 12 short row
            "2026-01-05 10:05:00,nan,11,9,10,5",  # 13 NaN
        ]
    )
    res = parse(body)
    assert res.candles.empty
    assert reasons(res) == {
        1: "unparsable_timestamp",
        2: "non_numeric",
        3: "non_positive_price",
        4: "high_below_low",
        5: "open_outside_range",
        6: "close_outside_range",
        7: "negative_volume",
        8: "non_integer_volume",
        9: "outside_session",
        10: "off_grid",
        11: "outside_session",
        12: "short_row",
        13: "non_numeric",
    }


def test_duplicate_timestamps_quarantine_every_occurrence() -> None:
    res = parse(
        "2026-01-05 09:15:00,10,11,9,10,5\n2026-01-05 09:15:00,10,11,9,10.5,6\n2026-01-05 09:20:00,10,11,9,10,5\n"
    )
    assert len(res.candles) == 1
    assert [r.reason for r in res.rejections] == ["duplicate_timestamp", "duplicate_timestamp"]


def test_timezone_is_applied_to_naive_timestamps_and_offsets_are_respected() -> None:
    naive_ist = parse("2026-01-05 09:15:00,10,11,9,10,5\n")
    utc = parse("2026-01-05 03:45:00,10,11,9,10,5\n", tz="UTC")
    explicit = parse("2026-01-05T09:15:00+05:30,10,11,9,10,5\n", tz="UTC")  # offset wins
    z = parse("2026-01-05T03:45:00Z,10,11,9,10,5\n")
    epoch = naive_ist.candles["ts"].iloc[0]
    assert utc.candles["ts"].iloc[0] == epoch
    assert explicit.candles["ts"].iloc[0] == epoch
    assert z.candles["ts"].iloc[0] == epoch


def test_epoch_seconds_and_milliseconds() -> None:
    assert parse("1767584700,10,11,9,10,5\n").candles["ts"].iloc[0] == 1767584700
    assert parse("1767584700000,10,11,9,10,5\n").candles["ts"].iloc[0] == 1767584700


def test_daily_bars_normalise_to_session_open_and_reject_weekends() -> None:
    res = parse("2026-01-05,10,11,9,10,5\n2026-01-03,10,11,9,10,5\n", tf=Timeframe.D1)
    assert len(res.candles) == 1
    assert res.candles["ts"].iloc[0] == 1767584700  # 09:15 IST of that day
    assert [r.reason for r in res.rejections] == ["non_trading_day"]


def test_file_level_errors() -> None:
    def code(raw: bytes, tz: str = "Asia/Kolkata") -> str:
        with pytest.raises(CsvFileError) as exc:
            parse_csv(raw, timeframe=Timeframe.M5, timezone_name=tz, calendar=CAL)
        return exc.value.code

    assert code(b"") == "empty_file"
    assert code(b"   \n") == "empty_file"
    assert code(b"\xff\xfe\x00bad") == "invalid_encoding"
    assert code(b"timestamp,open,high,low,close\n1,2,3,4,5\n") == "missing_columns"
    assert code(b"timestamp,open,high,low,close,volume,close\n") == "duplicate_columns"
    assert code((HEADER + "x").encode(), tz="Mars/Base") == "invalid_timezone"


def test_header_is_case_insensitive_extra_columns_and_bom_ignored() -> None:
    raw = "﻿Timestamp,OPEN,High,Low,Close,Volume,extra\n2026-01-05 09:15:00,10,11,9,10,5,zzz\n"
    res = parse_csv(
        raw.encode(), timeframe=Timeframe.M5, timezone_name="Asia/Kolkata", calendar=CAL
    )
    assert len(res.candles) == 1 and res.rejections == []


def test_quarantine_report_contains_every_rejected_row() -> None:
    res = parse("bad,1,2,3,4,5\n2026-01-05 09:15:00,10,9,11,10,5\n")
    text = quarantine_report(res.rejections)
    lines = text.strip().splitlines()
    assert lines[0] == "row_number,reason,message,original_row"
    assert len(lines) == 3
