from dataclasses import replace

import pytest
from builders import AT_REST
from hypothesis import given
from hypothesis import strategies as st

from venus_jk_battery.charge_map import (
    LF304_CONTINUOUS_CHARGE,
    LF304_STATE_OF_CHARGE,
    charge_current_lf304,
    charge_current_mb31,
)
from venus_jk_battery.current_map import allowed_current, possible_temperatures

TEMPERATURES = tuple(LF304_CONTINUOUS_CHARGE)


@pytest.mark.parametrize("temperature", TEMPERATURES)
def test_lf304_hits_the_table(temperature: int) -> None:
    computed = [charge_current_lf304(temperature, state_of_charge, 3.3) for state_of_charge in LF304_STATE_OF_CHARGE]

    assert computed == pytest.approx([304 * c_rate for c_rate in LF304_CONTINUOUS_CHARGE[temperature]])


@given(st.floats(-20, 70), st.floats(0, 100))
def test_lf304_stays_between_the_neighbouring_values(temperature: float, state_of_charge: float) -> None:
    nearest_rows = [
        max((t for t in TEMPERATURES if t <= temperature), default=TEMPERATURES[0]),
        min((t for t in TEMPERATURES if t >= temperature), default=TEMPERATURES[-1]),
    ]
    values = [304 * c_rate for row in nearest_rows for c_rate in LF304_CONTINUOUS_CHARGE[row]]

    assert min(values) - 1e-9 <= charge_current_lf304(temperature, state_of_charge, 3.3) <= max(values) + 1e-9


@pytest.mark.parametrize("state_of_charge", [98, 99, 100])
def test_lf304_charges_even_at_a_reported_100_percent(state_of_charge: int) -> None:
    assert charge_current_lf304(25, state_of_charge, 3.3) == 152


@pytest.mark.parametrize(
    ("temperature", "p_rate"),
    [(-0.1, 0), (0, 0.05), (5, 0.12), (7.5, 0.21), (10, 0.3), (15, 0.5), (55, 0.5), (57.5, 0.25), (60, 0), (70, 0)],
)
def test_mb31_by_datasheet(temperature: float, p_rate: float) -> None:
    assert charge_current_mb31(temperature, 50, 3.2) == pytest.approx(p_rate * 1004.8 / 3.2)


@pytest.mark.parametrize(("displayed", "possible"), [(18, [18, 19]), (-3, [-4, -3]), (0, [-1, 0, 1])])
def test_truncated_temperatures(displayed: int, possible: list[int]) -> None:
    assert possible_temperatures(displayed) == possible


def test_mb31_does_not_charge_when_the_sensor_shows_zero_degrees() -> None:
    assert allowed_current(charge_current_mb31, replace(AT_REST, cell_temperatures=(0, 5))) == 0


@pytest.mark.parametrize("temperatures", [(5, 25), (25, 5)])
def test_the_worse_sensor_counts(temperatures: tuple[int, int]) -> None:
    measurement = replace(AT_REST, cell_temperatures=temperatures)

    assert allowed_current(charge_current_lf304, measurement) == pytest.approx(0.25 * 304)


def test_heat_counts_with_the_truncated_degree() -> None:
    measurement = replace(AT_REST, cell_temperatures=(59, 59))

    assert allowed_current(charge_current_lf304, measurement) == pytest.approx(0.28 * 304)
