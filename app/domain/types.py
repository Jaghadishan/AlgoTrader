"""Shared enums and the event schema (pure data, no I/O)."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class Timeframe(StrEnum):
    M5 = "5m"
    M15 = "15m"
    H1 = "1h"
    D1 = "1d"

    @property
    def seconds(self) -> int:
        return _SECONDS[self]

    @property
    def is_intraday(self) -> bool:
        return self is not Timeframe.D1


_SECONDS = {
    Timeframe.M5: 300,
    Timeframe.M15: 900,
    Timeframe.H1: 3600,
    Timeframe.D1: 86400,
}


class SignalType(StrEnum):
    ENTRY = "ENTRY"
    EXIT = "EXIT"
    SCANNER_HIT = "SCANNER_HIT"
    LEVEL = "LEVEL"


class Side(StrEnum):
    BUY = "BUY"
    SELL = "SELL"
    NONE = "NONE"


class AdjustmentStatus(StrEnum):
    ADJUSTED = "adjusted"
    UNADJUSTED = "unadjusted"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class Event:
    """A strategy output event (shared event schema)."""

    strategy_id: str
    strategy_version: str
    symbol: str
    timeframe: str
    signal_type: SignalType
    side: Side
    bar_open_ts: int
    bar_index: int
    reference_price: float
    indicator_values: dict[str, float | None] = field(default_factory=dict)
    parameters: dict[str, Any] = field(default_factory=dict)
    is_completed_bar: bool = True
    notes: str = ""
