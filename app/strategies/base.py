"""Strategy contract. Strategies are pure: DataFrame in, typed events out (no network, no I/O)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol

import pandas as pd

from app.domain.types import Event, Timeframe

REQUIRED_COLUMNS = ("ts", "open", "high", "low", "close", "volume")


@dataclass(frozen=True)
class StrategyMeta:
    strategy_id: str
    version: str
    title: str
    description: str
    source: str
    source_notes: tuple[str, ...]
    signal_types: tuple[str, ...]
    supported_timeframes: tuple[Timeframe, ...]
    default_parameters: Mapping[str, Any]
    disabled_timeframes: Mapping[str, str]
    app_design_extensions: tuple[str, ...] = ()

    def min_bars(self, parameters: Mapping[str, Any]) -> int:
        raise NotImplementedError


class Strategy(Protocol):
    meta: StrategyMeta

    def resolve_parameters(self, overrides: Mapping[str, Any] | None) -> dict[str, Any]: ...

    def min_bars(self, parameters: Mapping[str, Any]) -> int: ...

    def evaluate(
        self,
        candles: pd.DataFrame,
        symbol: str,
        timeframe: Timeframe,
        parameters: Mapping[str, Any] | None = None,
    ) -> list[Event]:
        """Events for every COMPLETED bar in ``candles`` (caller drops any incomplete bar)."""
        ...
