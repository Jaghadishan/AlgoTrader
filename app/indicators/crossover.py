"""Pine ``ta.crossover`` / ``ta.crossunder``: true only on the bar where the cross completes."""

from __future__ import annotations

import numpy as np
import numpy.typing as npt

BoolArray = npt.NDArray[np.bool_]


def crossover(a: npt.ArrayLike, b: npt.ArrayLike) -> BoolArray:
    x = np.asarray(a, dtype=np.float64)
    y = np.asarray(b, dtype=np.float64)
    out = np.zeros(x.shape, dtype=bool)
    if x.size > 1:
        with np.errstate(invalid="ignore"):
            out[1:] = (x[1:] > y[1:]) & (x[:-1] <= y[:-1])
    return out  # NaN comparisons are False, so warm-up bars never fire


def crossunder(a: npt.ArrayLike, b: npt.ArrayLike) -> BoolArray:
    return crossover(b, a)
