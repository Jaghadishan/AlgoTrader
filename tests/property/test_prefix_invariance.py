"""No-look-ahead proof: values and events up to bar k-1 never change when later bars are added."""

from __future__ import annotations

import numpy as np
import pandas as pd
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from app.domain.types import Timeframe
from app.indicators import atr, crossover, crossunder, ema, rma, sma
from app.strategies.ema_crossover import EmaCrossover

SETTINGS = settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow])


@st.composite
def ohlc_frames(draw: st.DrawFn, min_size: int = 30, max_size: int = 160) -> pd.DataFrame:
    """Valid bars only: positive prices, low <= open/close <= high, volume >= 0."""
    n = draw(st.integers(min_size, max_size))
    steps = draw(st.lists(st.floats(-0.04, 0.04), min_size=n, max_size=n))
    spread = draw(st.lists(st.floats(0.0, 0.03), min_size=n, max_size=n))
    close = 100.0 * np.exp(np.cumsum(steps))
    open_ = np.concatenate([[100.0], close[:-1]])
    high = np.maximum(open_, close) * (1 + np.array(spread))
    low = np.minimum(open_, close) * (1 - np.array(spread))
    return pd.DataFrame(
        {
            "ts": np.arange(n, dtype="int64") * 300 + 1_767_584_700,
            "open": open_,
            "high": high,
            "low": low,
            "close": close,
            "volume": np.full(n, 1000, dtype="int64"),
        }
    )


def same(a: np.ndarray, b: np.ndarray) -> bool:  # type: ignore[type-arg]
    return bool(np.array_equal(a, b, equal_nan=True))


@SETTINGS
@given(frame=ohlc_frames(), length=st.integers(1, 30), data=st.data())
def test_indicators_have_no_lookahead(
    frame: pd.DataFrame, length: int, data: st.DataObject
) -> None:
    k = data.draw(st.integers(1, len(frame)))
    close = frame["close"].to_numpy()
    for fn in (sma, ema, rma):
        assert same(fn(close, length)[:k], fn(close[:k], length))
    h, low, c = (frame[x].to_numpy() for x in ("high", "low", "close"))
    assert same(atr(h, low, c, length)[:k], atr(h[:k], low[:k], c[:k], length))
    fast, slow = ema(close, 3), ema(close, 8)
    assert same(crossover(fast, slow)[:k], crossover(fast[:k], slow[:k]))
    assert same(crossunder(fast, slow)[:k], crossunder(fast[:k], slow[:k]))


@SETTINGS
@given(frame=ohlc_frames(min_size=40), data=st.data(), short=st.booleans(), filt=st.booleans())
def test_ema_crossover_events_have_no_lookahead(
    frame: pd.DataFrame, data: st.DataObject, short: bool, filt: bool
) -> None:
    strategy = EmaCrossover()
    params = {"allow_short": short, "ema50_buy_filter": filt}
    full = strategy.evaluate(frame, "X", Timeframe.M5, params)
    k = data.draw(st.integers(1, len(frame)))
    prefix = strategy.evaluate(frame.iloc[:k].reset_index(drop=True), "X", Timeframe.M5, params)
    expected = [e for e in full if e.bar_index < k]
    assert [(e.bar_index, e.signal_type, e.side, e.indicator_values) for e in prefix] == [
        (e.bar_index, e.signal_type, e.side, e.indicator_values) for e in expected
    ]


@SETTINGS
@given(frame=ohlc_frames(min_size=60))
def test_one_event_per_crossing_and_no_duplicates(frame: pd.DataFrame) -> None:
    events = EmaCrossover().evaluate(frame, "X", Timeframe.M5)
    keys = [(e.bar_index, e.signal_type, e.side) for e in events]
    assert len(keys) == len(set(keys))
    assert [e.bar_index for e in events] == sorted(e.bar_index for e in events)
    assert all(e.bar_index >= 21 for e in events)  # nothing fires inside the warm-up
