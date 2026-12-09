"""NSE trading calendar: sessions, holidays, bar-completion logic (no network).

All internal time is UTC epoch seconds; session logic uses ``Asia/Kolkata``.
A bar's timestamp is its OPEN time. A bar is completed when ``now >= open + timeframe``.

Holiday data comes from ``data/calendar/nse_holidays_<year>.yaml``. Only weekends are known
without it; an unverified or missing file is reported, never silently assumed complete.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

from app.domain.types import Timeframe

IST = ZoneInfo("Asia/Kolkata")
SESSION_OPEN = time(9, 15)
SESSION_CLOSE = time(15, 30)
DEFAULT_CALENDAR_DIR = Path(__file__).resolve().parents[2] / "data" / "calendar"


@dataclass(frozen=True)
class SpecialSession:
    """An explicit special session (for example Muhurat) with its own hours."""

    day: date
    open: time
    close: time
    name: str = ""


def ist_midnight_to_epoch(day: date, at: time) -> int:
    return int(datetime.combine(day, at, tzinfo=IST).timestamp())


def epoch_to_ist(ts: int) -> datetime:
    return datetime.fromtimestamp(ts, tz=IST)


class TradingCalendar:
    def __init__(
        self,
        holidays: frozenset[date] = frozenset(),
        special_sessions: tuple[SpecialSession, ...] = (),
        unverified_years: frozenset[int] = frozenset(),
    ) -> None:
        self._holidays = holidays
        self._special = {s.day: s for s in special_sessions}
        self.unverified_years = unverified_years

    # ---- loading -------------------------------------------------------------------------
    @classmethod
    def from_directory(cls, directory: Path | None = None) -> TradingCalendar:
        folder = directory or DEFAULT_CALENDAR_DIR
        holidays: set[date] = set()
        special: list[SpecialSession] = []
        unverified: set[int] = set()
        for path in sorted(folder.glob("nse_holidays_*.yaml")):
            doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            year = int(doc["year"])
            if not doc.get("verified", False):
                unverified.add(year)
            for item in doc.get("holidays") or []:
                holidays.add(_to_date(item["date"]))
            for item in doc.get("special_sessions") or []:
                special.append(
                    SpecialSession(
                        day=_to_date(item["date"]),
                        open=_to_time(item["open"]),
                        close=_to_time(item["close"]),
                        name=str(item.get("name", "")),
                    )
                )
        return cls(frozenset(holidays), tuple(special), frozenset(unverified))

    # ---- day logic -----------------------------------------------------------------------
    def is_trading_day(self, day: date) -> bool:
        if day in self._special:
            return True
        return day.weekday() < 5 and day not in self._holidays

    def session_hours(self, day: date) -> tuple[time, time] | None:
        if day in self._special:
            s = self._special[day]
            return s.open, s.close
        if not self.is_trading_day(day):
            return None
        return SESSION_OPEN, SESSION_CLOSE

    def session_bounds(self, day: date) -> tuple[int, int] | None:
        hours = self.session_hours(day)
        if hours is None:
            return None
        return ist_midnight_to_epoch(day, hours[0]), ist_midnight_to_epoch(day, hours[1])

    def trading_days(self, start: date, end: date) -> list[date]:
        days: list[date] = []
        d = start
        while d <= end:
            if self.is_trading_day(d):
                days.append(d)
            d += timedelta(days=1)
        return days

    def previous_trading_day(self, day: date) -> date:
        d = day - timedelta(days=1)
        while not self.is_trading_day(d):
            d -= timedelta(days=1)
        return d

    # ---- bars ----------------------------------------------------------------------------
    def bar_open_in_session(self, ts: int) -> bool:
        """True when ``ts`` falls inside a trading session (open inclusive, close exclusive)."""
        local = epoch_to_ist(ts)
        bounds = self.session_bounds(local.date())
        return bounds is not None and bounds[0] <= ts < bounds[1]

    def daily_bar_open(self, day: date) -> int:
        """Convention: a daily bar's open time is the session open of that trading day."""
        hours = self.session_hours(day) or (SESSION_OPEN, SESSION_CLOSE)
        return ist_midnight_to_epoch(day, hours[0])

    def expected_bar_opens(self, timeframe: Timeframe, start: date, end: date) -> list[int]:
        """The session grid of bar-open timestamps for trading days in ``[start, end]``."""
        opens: list[int] = []
        for day in self.trading_days(start, end):
            bounds = self.session_bounds(day)
            if bounds is None:
                continue
            if timeframe is Timeframe.D1:
                opens.append(bounds[0])
                continue
            ts = bounds[0]
            while ts < bounds[1]:
                opens.append(ts)
                ts += timeframe.seconds
        return opens

    def aligned_to_grid(self, timeframe: Timeframe, ts: int) -> bool:
        """5m/15m bars must sit on the session grid. 1h alignment is provider-defined."""
        if timeframe is Timeframe.D1:
            return True
        if timeframe is Timeframe.H1:
            return self.bar_open_in_session(ts)
        local = epoch_to_ist(ts)
        bounds = self.session_bounds(local.date())
        if bounds is None or not (bounds[0] <= ts < bounds[1]):
            return False
        return (ts - bounds[0]) % timeframe.seconds == 0

    @staticmethod
    def is_bar_completed(bar_open_ts: int, timeframe: Timeframe, now_ts: int) -> bool:
        return now_ts >= bar_open_ts + timeframe.seconds


def _to_date(value: object) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value))


def _to_time(value: object) -> time:
    if isinstance(value, time):
        return value
    return time.fromisoformat(str(value))
