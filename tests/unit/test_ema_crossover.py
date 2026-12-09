from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.domain.types import Side, SignalType, Timeframe
from app.strategies.ema_crossover import EmaCrossover
from app.strategies.registry import get_strategy, list_strategies


def frame_from_close(close: list[float]) -> pd.DataFrame:
    c = np.array(close, dtype=float)
    return pd.DataFrame(
        {
            "ts": np.arange(len(c), dtype="int64") * 300 + 1_767_584_700,
            "open": c,
            "high": c * 1.001,
            "low": c * 0.999,
            "close": c,
            "volume": np.full(len(c), 100, dtype="int64"),
        }
    )


def v_shape() -> pd.DataFrame:
    """Falls then rises then falls: exactly one bullish and one bearish cross after warm-up."""
    return frame_from_close(
        [100 - i * 0.5 for i in range(40)]
        + [80 + i * 1.0 for i in range(40)]
        + [120 - i * 1.5 for i in range(40)]
    )


def test_metadata_and_registry() -> None:
    meta = EmaCrossover().meta
    assert meta.strategy_id == "ema_crossover"
    assert meta.version == "1.0.0"
    assert dict(meta.default_parameters)["fast"] == 9
    assert get_strategy("ema_crossover").meta.version == "1.0.0"
    assert [s.meta.strategy_id for s in list_strategies()] == ["ema_crossover"]
    assert EmaCrossover().min_bars(EmaCrossover().resolve_parameters(None)) == 22
    with pytest.raises(KeyError):
        get_strategy("nope")


def test_buy_then_sell_exit_events() -> None:
    events = EmaCrossover().evaluate(v_shape(), "SYN", Timeframe.M5)
    kinds = [(e.signal_type, e.side) for e in events]
    assert kinds == [(SignalType.ENTRY, Side.BUY), (SignalType.EXIT, Side.SELL)]
    buy, sell = events
    assert buy.bar_index < sell.bar_index
    assert buy.indicator_values["ema_fast"] > buy.indicator_values["ema_slow"]  # type: ignore[operator]
    assert sell.indicator_values["ema_fast"] < sell.indicator_values["ema_slow"]  # type: ignore[operator]
    assert buy.is_completed_bar and buy.symbol == "SYN" and buy.timeframe == "5m"


def test_ema50_is_plotted_only_and_does_not_gate_by_default() -> None:
    events = EmaCrossover().evaluate(v_shape(), "SYN", Timeframe.M5)
    assert events[0].signal_type is SignalType.ENTRY  # not gated by EMA50 (still warming up here)
    # With the (off by default) filter, the first buy occurs below EMA50 here, so it is suppressed.
    filtered = EmaCrossover().evaluate(v_shape(), "SYN", Timeframe.M5, {"ema50_buy_filter": True})
    assert len(filtered) < len(events)


def test_allow_short_adds_entry_sell_only_when_enabled() -> None:
    default = EmaCrossover().evaluate(v_shape(), "S", Timeframe.M5)
    short = EmaCrossover().evaluate(v_shape(), "S", Timeframe.M5, {"allow_short": True})
    assert not any(e.signal_type is SignalType.ENTRY and e.side is Side.SELL for e in default)
    assert any(e.signal_type is SignalType.ENTRY and e.side is Side.SELL for e in short)


def test_too_few_bars_produce_no_events() -> None:
    assert EmaCrossover().evaluate(frame_from_close([100.0] * 10), "S", Timeframe.M5) == []


def test_parameter_validation() -> None:
    s = EmaCrossover()
    with pytest.raises(ValueError, match="unknown parameter"):
        s.resolve_parameters({"bogus": 1})
    with pytest.raises(ValueError, match="smaller"):
        s.resolve_parameters({"fast": 30, "slow": 20})
    with pytest.raises(ValueError, match="integer"):
        s.resolve_parameters({"fast": 0})
    with pytest.raises(ValueError, match="boolean"):
        s.resolve_parameters({"allow_short": "yes"})


def test_missing_columns_rejected() -> None:
    with pytest.raises(ValueError, match="missing columns"):
        EmaCrossover().evaluate(pd.DataFrame({"ts": [1], "close": [1.0]}), "S", Timeframe.M5)
