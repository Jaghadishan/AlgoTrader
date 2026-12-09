"""``ema_crossover``: EMA(9) crosses EMA(21) (source: W1-B Pine indicator, Pine v6).

Source semantics, literally: ``buySignal = ta.crossover(ema9, ema21)`` and
``sellSignal = ta.crossunder(ema9, ema21)`` on ``close``. EMA(50) is plotted by the source
and does NOT gate signals. The optional EMA50 buy filter is an app-design extension, off by default.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import numpy as np
import pandas as pd

from app.domain.types import Event, Side, SignalType, Timeframe
from app.indicators import crossover, crossunder, ema
from app.strategies.base import REQUIRED_COLUMNS, StrategyMeta

STRATEGY_ID = "ema_crossover"
VERSION = "1.0.0"

DEFAULTS: dict[str, Any] = {
    "fast": 9,
    "slow": 21,
    "trend": 50,
    "allow_short": False,
    "ema50_buy_filter": False,
}


class EmaCrossover:
    meta = StrategyMeta(
        strategy_id=STRATEGY_ID,
        version=VERSION,
        title="EMA crossover (9/21)",
        description="Buy when EMA(9) crosses above EMA(21); sell (exit) when it crosses below.",
        source="W1-B Pine v6 indicator 'SP - EMA crossover by Springpad'",
        source_notes=(
            "Signals are ta.crossover / ta.crossunder of EMA(9) and EMA(21) on close.",
            "EMA(50) is plotted only in the source; it does not filter signals.",
            "The source has an optional smoothing/Bollinger block (default None); not implemented.",
            "EMAs are seeded with the SMA of the first N closes (Pine ta.ema); NaN before that.",
        ),
        signal_types=("ENTRY", "EXIT"),
        supported_timeframes=(Timeframe.M5, Timeframe.M15, Timeframe.H1, Timeframe.D1),
        default_parameters=DEFAULTS,
        disabled_timeframes={},
        app_design_extensions=(
            "ema50_buy_filter (off by default): app design; buy only if close > EMA(50).",
            "allow_short (off by default): also emit ENTRY/SELL on a bearish cross (app design).",
        ),
    )

    def resolve_parameters(self, overrides: Mapping[str, Any] | None) -> dict[str, Any]:
        params = dict(DEFAULTS)
        for key, value in (overrides or {}).items():
            if key not in DEFAULTS:
                raise ValueError(f"unknown parameter {key!r}")
            params[key] = value
        for key in ("fast", "slow", "trend"):
            if not isinstance(params[key], int) or isinstance(params[key], bool) or params[key] < 1:
                raise ValueError(f"{key} must be an integer >= 1")
        if params["fast"] >= params["slow"]:
            raise ValueError("fast must be smaller than slow")
        for key in ("allow_short", "ema50_buy_filter"):
            if not isinstance(params[key], bool):
                raise ValueError(f"{key} must be a boolean")
        return params

    def min_bars(self, parameters: Mapping[str, Any]) -> int:
        # First slow EMA exists at index slow-1; a cross needs the previous bar too.
        return int(parameters["slow"]) + 1

    def indicator_series(
        self, close: np.ndarray[Any, np.dtype[np.float64]], parameters: Mapping[str, Any]
    ) -> dict[str, np.ndarray[Any, np.dtype[np.float64]]]:
        return {
            "ema_fast": ema(close, int(parameters["fast"])),
            "ema_slow": ema(close, int(parameters["slow"])),
            "ema_trend": ema(close, int(parameters["trend"])),
        }

    def evaluate(
        self,
        candles: pd.DataFrame,
        symbol: str,
        timeframe: Timeframe,
        parameters: Mapping[str, Any] | None = None,
    ) -> list[Event]:
        params = self.resolve_parameters(parameters)
        missing = [c for c in REQUIRED_COLUMNS if c not in candles.columns]
        if missing:
            raise ValueError(f"candles missing columns: {missing}")
        close = candles["close"].to_numpy(dtype=np.float64)
        ts = candles["ts"].to_numpy(dtype=np.int64)
        series = self.indicator_series(close, params)
        fast, slow, trend = series["ema_fast"], series["ema_slow"], series["ema_trend"]
        buys = crossover(fast, slow)
        sells = crossunder(fast, slow)
        events: list[Event] = []
        for i in np.flatnonzero(buys | sells):
            idx = int(i)
            values = {
                "ema_fast": _num(fast[idx]),
                "ema_slow": _num(slow[idx]),
                "ema_trend": _num(trend[idx]),
                "close": float(close[idx]),
            }

            def make(
                signal_type: SignalType,
                side: Side,
                idx: int = idx,
                values: dict[str, float | None] = values,
            ) -> Event:
                return Event(
                    strategy_id=STRATEGY_ID,
                    strategy_version=VERSION,
                    symbol=symbol,
                    timeframe=timeframe.value,
                    signal_type=signal_type,
                    side=side,
                    bar_open_ts=int(ts[idx]),
                    bar_index=idx,
                    reference_price=float(close[idx]),
                    indicator_values=values,
                    parameters=params,
                )

            if buys[idx]:
                if params["ema50_buy_filter"] and not (close[idx] > trend[idx]):
                    continue  # NaN trend (warm-up) also fails the filter
                events.append(make(SignalType.ENTRY, Side.BUY))
            else:
                events.append(make(SignalType.EXIT, Side.SELL))
                if params["allow_short"]:
                    events.append(make(SignalType.ENTRY, Side.SELL))
        return events


def _num(value: float) -> float | None:
    return None if np.isnan(value) else float(value)
