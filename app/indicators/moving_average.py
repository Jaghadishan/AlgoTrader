"""SMA / EMA / RMA with Pine ``ta.*`` semantics.

Pine seeds ``ta.ema`` and ``ta.rma`` with the SMA of the first ``length`` values, and returns
NaN before that. ``ta.ema`` uses alpha = 2/(length+1); ``ta.rma`` uses alpha = 1/length.
NaNs are never filled forward and no value ever depends on a later bar.
"""

from __future__ import annotations

import numpy as np
import numpy.typing as npt
from numpy.lib.stride_tricks import sliding_window_view

FloatArray = npt.NDArray[np.float64]


def _as_array(values: npt.ArrayLike) -> FloatArray:
    return np.asarray(values, dtype=np.float64)


def _check_length(length: int) -> None:
    if length < 1:
        raise ValueError("length must be >= 1")


def sma(values: npt.ArrayLike, length: int) -> FloatArray:
    _check_length(length)
    x = _as_array(values)
    out = np.full(x.shape, np.nan)
    if x.size < length:
        return out
    # A NaN inside a window makes only that window NaN (mean propagates NaN).
    out[length - 1 :] = sliding_window_view(x, length).mean(axis=1)
    return out


def _seeded_smoothing(values: npt.ArrayLike, length: int, alpha: float) -> FloatArray:
    _check_length(length)
    x = _as_array(values)
    out = np.full(x.shape, np.nan)
    if x.size < length:
        return out
    seed_window = x[:length]
    if np.isnan(seed_window).any():
        return out
    prev = float(seed_window.mean())
    out[length - 1] = prev
    for i in range(length, x.size):
        if np.isnan(x[i]):
            prev = np.nan
            out[i] = np.nan
            continue
        prev = x[i] * alpha + (1.0 - alpha) * prev if not np.isnan(prev) else np.nan
        out[i] = prev
    return out


def ema(values: npt.ArrayLike, length: int) -> FloatArray:
    return _seeded_smoothing(values, length, 2.0 / (length + 1))


def rma(values: npt.ArrayLike, length: int) -> FloatArray:
    return _seeded_smoothing(values, length, 1.0 / length)
