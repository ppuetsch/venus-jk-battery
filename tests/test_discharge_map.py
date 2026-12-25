from itertools import pairwise

import pytest
from hypothesis import given
from hypothesis import strategies as st

from venus_jk_battery.discharge_map import discharge_current_lf304, discharge_current_mb31


@pytest.mark.parametrize(
    ("temperature", "state_of_charge", "c_rate"),
    [
        (-40, 50, 0),
        (-35, 50, 0.1),
        (-20, 50, 0.5),
        (-10, 20, 0.5),
        (0, 10, 0.56),
        (0, 20, 1),
        (5, 10, 0.598),
        (25, 5, 0.38),
        (25, 100, 1),
        (60, 50, 1),
        (65, 50, 0),
    ],
)
def test_lf304_by_datasheet(temperature: float, state_of_charge: int, c_rate: float) -> None:
    assert discharge_current_lf304(temperature, state_of_charge, 3.3) == pytest.approx(c_rate * 304)


@pytest.mark.parametrize(
    ("temperature", "p_rate"), [(-31, 0), (-30, 0), (-25, 0.25), (-20, 0.5), (0, 0.5), (55, 0.5), (57.5, 0.25), (60, 0)]
)
def test_mb31_by_datasheet(temperature: float, p_rate: float) -> None:
    assert discharge_current_mb31(temperature, 50, 3.2) == pytest.approx(p_rate * 1004.8 / 3.2)


@pytest.mark.parametrize("state_of_charge", [0, 3, 5])
def test_lf304_discharges_even_at_a_reported_zero_percent(state_of_charge: int) -> None:
    assert discharge_current_lf304(25, state_of_charge, 3.3) == pytest.approx(0.38 * 304)


@given(st.floats(0, 100))
def test_lf304_never_allows_less_when_warm_than_when_cold(state_of_charge: float) -> None:
    currents = [discharge_current_lf304(temperature, state_of_charge, 3.3) for temperature in range(-40, 61)]

    assert all(colder <= warmer + 1e-9 for colder, warmer in pairwise(currents))
