from __future__ import annotations

from collections.abc import Iterator

from fastapi import Request
from sqlalchemy.orm import Session

from app.core.calendar import TradingCalendar


def get_session(request: Request) -> Iterator[Session]:
    factory = request.app.state.session_factory
    with factory() as session:
        yield session


def get_calendar(request: Request) -> TradingCalendar:
    cal: TradingCalendar = request.app.state.calendar
    return cal


def now_ts(request: Request) -> int:
    return int(request.app.state.clock())


def correlation_id(request: Request) -> str:
    return str(getattr(request.state, "correlation_id", ""))
