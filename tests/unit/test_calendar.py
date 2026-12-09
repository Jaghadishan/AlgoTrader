from __future__ import annotations

from datetime import date, datetime, time
from pathlib import Path

from app.core.calendar import IST, SpecialSession, TradingCalendar, ist_midnight_to_epoch
from app.domain.types import Timeframe


def epoch(y: int, m: int, d: int, hh: int, mm: int) -> int:
    return int(datetime(y, m, d, hh, mm, tzinfo=IST).timestamp())


def test_weekends_are_not_trading_days() -> None:
    cal = TradingCalendar()
    assert cal.is_trading_day(date(2026, 1, 5))  # Monday
    assert not cal.is_trading_day(date(2026, 1, 3))  # Saturday
    assert not cal.is_trading_day(date(2026, 1, 4))  # Sunday


def test_holiday_and_special_session() -> None:
    cal = TradingCalendar(
        holidays=frozenset({date(2026, 1, 26)}),
        special_sessions=(SpecialSession(date(2026, 11, 8), time(18, 0), time(19, 0), "Muhurat"),),
    )
    assert not cal.is_trading_day(date(2026, 1, 26))
    assert cal.is_trading_day(date(2026, 11, 8))  # a Sunday, but an explicit session
    assert cal.session_hours(date(2026, 11, 8)) == (time(18, 0), time(19, 0))
    assert cal.bar_open_in_session(epoch(2026, 11, 8, 18, 30))
    assert not cal.bar_open_in_session(epoch(2026, 11, 8, 10, 0))


def test_previous_trading_day_skips_weekend_holiday_and_year_boundary() -> None:
    cal = TradingCalendar(holidays=frozenset({date(2026, 1, 1)}))
    assert cal.previous_trading_day(date(2026, 1, 5)) == date(2026, 1, 2)  # Mon -> Fri
    assert cal.previous_trading_day(date(2026, 1, 2)) == date(
        2025, 12, 31
    )  # skips holiday, year edge
    assert cal.previous_trading_day(date(2025, 12, 31)) == date(2025, 12, 30)


def test_session_grid_sizes() -> None:
    cal = TradingCalendar()
    day = date(2026, 1, 5)
    assert len(cal.expected_bar_opens(Timeframe.M5, day, day)) == 75
    assert len(cal.expected_bar_opens(Timeframe.M15, day, day)) == 25
    assert len(cal.expected_bar_opens(Timeframe.H1, day, day)) == 7  # last bar 15:15 is short
    assert cal.expected_bar_opens(Timeframe.D1, day, day) == [
        ist_midnight_to_epoch(day, time(9, 15))
    ]
    # First and last 5m bars
    grid = cal.expected_bar_opens(Timeframe.M5, day, day)
    assert grid[0] == epoch(2026, 1, 5, 9, 15)
    assert grid[-1] == epoch(2026, 1, 5, 15, 25)


def test_grid_skips_non_trading_days() -> None:
    cal = TradingCalendar()
    assert len(cal.expected_bar_opens(Timeframe.D1, date(2026, 1, 2), date(2026, 1, 5))) == 2


def test_bar_completed_logic() -> None:
    open_ts = epoch(2026, 1, 5, 9, 15)
    assert not TradingCalendar.is_bar_completed(open_ts, Timeframe.M5, open_ts + 299)
    assert TradingCalendar.is_bar_completed(open_ts, Timeframe.M5, open_ts + 300)


def test_alignment() -> None:
    cal = TradingCalendar()
    assert cal.aligned_to_grid(Timeframe.M5, epoch(2026, 1, 5, 9, 20))
    assert not cal.aligned_to_grid(Timeframe.M5, epoch(2026, 1, 5, 9, 17))
    assert cal.aligned_to_grid(Timeframe.M15, epoch(2026, 1, 5, 9, 30))
    assert not cal.aligned_to_grid(Timeframe.M15, epoch(2026, 1, 5, 9, 20))
    assert not cal.aligned_to_grid(Timeframe.M5, epoch(2026, 1, 5, 9, 10))  # before open


def test_loads_yaml_and_reports_unverified_years(tmp_path: Path) -> None:
    (tmp_path / "nse_holidays_2030.yaml").write_text(
        "year: 2030\nverified: false\nholidays:\n  - date: 2030-01-01\n    name: Test\n"
        "special_sessions:\n  - date: 2030-11-03\n    open: '18:00'\n    close: '19:00'\n",
        encoding="utf-8",
    )
    cal = TradingCalendar.from_directory(tmp_path)
    assert not cal.is_trading_day(date(2030, 1, 1))
    assert cal.is_trading_day(date(2030, 11, 3))
    assert 2030 in cal.unverified_years


def test_shipped_calendar_loads_and_is_flagged_unverified() -> None:
    cal = TradingCalendar.from_directory()
    assert 2026 in cal.unverified_years
