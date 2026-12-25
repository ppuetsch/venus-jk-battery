from math import exp

import pytest

from venus_jk_battery.smoothing import RiseLimiter, Smoothing


def test_after_one_time_constant_63_percent_are_reached() -> None:
    smoothing = Smoothing(time_constant=20)
    smoothing.add(100, 0)

    smoothing.add(110, 50)
    smoothing.add(120, 50)

    assert smoothing.value == pytest.approx(50 * (1 - exp(-1)))


def test_before_the_first_value_the_smoothing_is_zero() -> None:
    assert Smoothing(time_constant=20).value == 0


def test_limiter_uses_the_elapsed_time() -> None:
    limiter = RiseLimiter(rise_per_second=3)
    limiter.limit(100, 10)

    assert limiter.limit(104, 100) == 22
    assert limiter.limit(105, 5) == 5
