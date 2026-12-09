"""Indicator tests: hand-calculated fixtures, edge cases, and an independent reference cross-check."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.indicators import atr, crossover, crossunder, ema, rma, sma, true_range

nan = np.nan


def assert_nan_equal(actual: np.ndarray, expected: list[float]) -> None:  # type: ignore[type-arg]
    np.testing.assert_allclose(actual, np.array(expected), rtol=1e-12, atol=1e-12, equal_nan=True)


def test_sma_hand_calculated() -> None:
    assert_nan_equal(sma([1, 2, 3, 4, 5], 3), [nan, nan, 2, 3, 4])


def test_ema_hand_calculated_sma_seed() -> None:
    # length 3 -> alpha 0.5; seed = SMA(2,4,6) = 4; then 8*.5+4*.5 = 6; 4*.5+6*.5 = 5
    assert_nan_equal(ema([2, 4, 6, 8, 4], 3), [nan, nan, 4, 6, 5])


def test_rma_hand_calculated() -> None:
    # alpha 1/3; seed 4; 8/3 + 2/3*4 = 16/3; 4/3 + 2/3*16/3 = 44/9
    assert_nan_equal(rma([2, 4, 6, 8, 4], 3), [nan, nan, 4, 16 / 3, 44 / 9])


def test_true_range_and_atr_hand_calculated() -> None:
    high, low, close = [10, 12, 11], [8, 9, 9], [9, 11, 10]
    assert_nan_equal(true_range(high, low, close), [2, 3, 2])
    # ATR(2): seed (2+3)/2 = 2.5; then 2*.5 + 2.5*.5 = 2.25
    assert_nan_equal(atr(high, low, close, 2), [nan, 2.5, 2.25])


def test_series_shorter_than_length_is_all_nan() -> None:
    for fn in (sma, ema, rma):
        assert np.isnan(fn([1.0, 2.0], 5)).all()


def test_length_must_be_positive() -> None:
    with pytest.raises(ValueError):
        ema([1, 2, 3], 0)


def test_nan_in_input_is_not_filled_or_smeared() -> None:
    out = sma([1, 2, nan, 4, 5, 6], 2)
    assert_nan_equal(out, [nan, 1.5, nan, nan, 4.5, 5.5])
    out_ema = ema([1, 2, 3, nan, 5, 6], 2)
    assert np.isnan(out_ema[3]) and np.isnan(out_ema[4]) and np.isnan(out_ema[5])


def test_constant_series() -> None:
    assert_nan_equal(ema([5.0] * 6, 3), [nan, nan, 5, 5, 5, 5])


def test_crossover_and_crossunder_fixtures() -> None:
    a = [1, 2, 3, 2, 1]
    b = [2, 2, 2, 2, 2]
    # a goes 1<=2, 2<=2, then 3>2 at index 2 (cross up); 2<=2 at 3; 1<2 at 4 (cross under needs a<b and a[1]>=b[1])
    assert crossover(a, b).tolist() == [False, False, True, False, False]
    assert crossunder(a, b).tolist() == [False, False, False, False, True]


def test_crossover_never_fires_during_warmup() -> None:
    fast, slow = ema(np.arange(1.0, 30.0), 3), ema(np.arange(1.0, 30.0), 10)
    assert not crossover(fast, slow)[:9].any()


@pytest.mark.parametrize("length", [3, 9, 21, 50])
def test_ema_matches_independent_reference_after_convergence(length: int) -> None:
    """Reference cross-check against pandas ``ewm(adjust=False)``.

    The only documented difference is seeding: Pine (and this code) seed with the SMA of the
    first ``length`` values, pandas seeds with the first value. The gap decays like
    (1 - alpha)^k, so after ~25 * length bars both agree to better than 1e-9 (relative).
    """
    rng = np.random.default_rng(7)
    close = 100 + np.cumsum(rng.normal(0, 1, 1500))
    mine = ema(close, length)
    ref = pd.Series(close).ewm(span=length, adjust=False).mean().to_numpy()
    start = 25 * length
    np.testing.assert_allclose(mine[start:], ref[start:], rtol=1e-9)


def test_ema_matches_pure_python_reference_exactly() -> None:
    rng = np.random.default_rng(11)
    close = list(100 + np.cumsum(rng.normal(0, 1, 300)))
    length = 21
    alpha = 2 / (length + 1)
    expected = [nan] * (length - 1)
    prev = sum(close[:length]) / length
    expected.append(prev)
    for x in close[length:]:
        prev = alpha * x + (1 - alpha) * prev
        expected.append(prev)
    assert_nan_equal(ema(close, length), expected)
