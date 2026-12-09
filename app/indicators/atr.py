"""True range and ATR (Pine ``ta.tr`` / ``ta.atr`` = RMA of true range)."""

from __future__ import annotations

import numpy as np
import numpy.typing as npt

from app.indicators.moving_average import FloatArray, rma


def true_range(high: npt.ArrayLike, low: npt.ArrayLike, close: npt.ArrayLike) -> FloatArray:
    h = np.asarray(high, dtype=np.float64)
    low_ = np.asarray(low, dtype=np.float64)
    c = np.asarray(close, dtype=np.float64)
    tr = h - low_
    if h.size > 1:
        prev_close = c[:-1]
        tr[1:] = np.maximum.reduce(
            [h[1:] - low_[1:], np.abs(h[1:] - prev_close), np.abs(low_[1:] - prev_close)]
        )
    return tr


def atr(
    high: npt.ArrayLike, low: npt.ArrayLike, close: npt.ArrayLike, length: int = 14
) -> FloatArray:
    return rma(true_range(high, low, close), length)
