"""Chart payload: candles + EMA overlays + signal markers + data-source label and age."""

from __future__ import annotations

from typing import Any

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.types import Timeframe
from app.persistence.models import Dataset, Signal
from app.services.candles import find_instrument, load_candles
from app.services.datasets import SOURCE_LABEL_UPLOADED, ImportRejected
from app.services.scans import parameters_hash
from app.strategies.ema_crossover import STRATEGY_ID, EmaCrossover

MAX_BARS = 10_000


def build_chart(
    session: Session, *, symbol: str, timeframe: str, limit: int, now_ts: int
) -> dict[str, Any]:
    try:
        tf = Timeframe(timeframe)
    except ValueError:
        raise ImportRejected(
            422, "invalid_timeframe", f"timeframe must be one of {[t.value for t in Timeframe]}"
        ) from None
    inst = find_instrument(session, symbol)
    if inst is None:
        raise ImportRejected(404, "unknown_symbol", f"No stored data for symbol {symbol!r}")
    frame = load_candles(session, inst.id, tf)
    if frame.empty:
        raise ImportRejected(404, "no_candles", f"No {tf.value} candles stored for {inst.symbol}")

    strategy = EmaCrossover()
    params = strategy.resolve_parameters(None)
    series = strategy.indicator_series(frame["close"].to_numpy(dtype=np.float64), params)
    tail = frame.tail(min(limit, MAX_BARS))
    first_ts = int(tail["ts"].iloc[0])
    start = len(frame) - len(tail)

    def overlay(values: np.ndarray[Any, np.dtype[np.float64]]) -> list[dict[str, float | int]]:
        return [
            {"time": int(t), "value": float(v)}
            for t, v in zip(tail["ts"].tolist(), values[start:].tolist(), strict=True)
            if not np.isnan(v)
        ]

    p_hash = parameters_hash(params)
    signals = session.scalars(
        select(Signal)
        .where(
            Signal.instrument_id == inst.id,
            Signal.timeframe == tf.value,
            Signal.strategy_id == STRATEGY_ID,
            Signal.parameters_hash == p_hash,
            Signal.bar_open_ts >= first_ts,
        )
        .order_by(Signal.bar_open_ts)
    ).all()
    datasets = session.scalars(
        select(Dataset).where(Dataset.instrument_id == inst.id, Dataset.timeframe == tf.value)
    ).all()
    last_ts = int(frame["ts"].iloc[-1])
    statuses = sorted({d.adjustment_status for d in datasets})
    warnings = []
    if any(s != "adjusted" for s in statuses):
        warnings.append(
            "Adjustment status is unknown or unadjusted for some data: prices may be distorted "
            "across corporate actions."
        )
    return {
        "symbol": inst.symbol,
        "timeframe": tf.value,
        "data_source": SOURCE_LABEL_UPLOADED,
        "last_bar_ts": last_ts,
        "data_age_seconds": max(0, now_ts - (last_ts + tf.seconds)),
        "adjustment_statuses": statuses,
        "warnings": warnings,
        "candles": [
            {"time": int(t), "open": o, "high": h, "low": low, "close": c, "volume": int(v)}
            for t, o, h, low, c, v in zip(
                tail["ts"].tolist(),
                tail["open"].tolist(),
                tail["high"].tolist(),
                tail["low"].tolist(),
                tail["close"].tolist(),
                tail["volume"].tolist(),
                strict=True,
            )
        ],
        "overlays": {
            "ema_fast": overlay(series["ema_fast"]),
            "ema_slow": overlay(series["ema_slow"]),
            "ema_trend": overlay(series["ema_trend"]),
        },
        "markers": [
            {
                "time": s.bar_open_ts,
                "signal_type": s.signal_type,
                "side": s.side,
                "price": s.reference_price,
                "label": f"{s.signal_type} {s.side}",
            }
            for s in signals
        ],
        "parameters": params,
    }
