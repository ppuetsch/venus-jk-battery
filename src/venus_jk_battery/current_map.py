"""Calculates with the current tables of the cell datasheets. Origin and rules: docs/design_decisions.md."""

from bisect import bisect_right
from collections.abc import Callable, Mapping, Sequence

from venus_jk_battery.measurement import Ampere, Celsius, Measurement, Percent, Volt

type CRate = float
type PRate = float
type CurrentMap = Callable[[float, Percent, Volt], Ampere]
"""Cell temperature, state of charge and cell voltage give the current, still without margin."""

LF304_NOMINAL_CAPACITY_AH = 304
MB31_POWER_AT_1P_WATT = 1004.8


def interpolate(grid_points: Sequence[float], values: Sequence[float], position: float) -> float:
    """Linear between the grid points, the edge value applies outside."""
    if position <= grid_points[0]:
        return values[0]
    if position >= grid_points[-1]:
        return values[-1]
    right = bisect_right(grid_points, position)
    left = right - 1
    progress = (position - grid_points[left]) / (grid_points[right] - grid_points[left])
    return values[left] + progress * (values[right] - values[left])


def current_lf304(
    table: Mapping[Celsius, Sequence[CRate]],
    states_of_charge: Sequence[Percent],
    temperature: float,
    state_of_charge: Percent,
) -> Ampere:
    by_temperature = [interpolate(states_of_charge, row, state_of_charge) for row in table.values()]
    return LF304_NOMINAL_CAPACITY_AH * interpolate(tuple(table), by_temperature, temperature)


def current_mb31(table: Mapping[Celsius, PRate], temperature: float, cell_voltage: Volt) -> Ampere:
    """The datasheet limits the power. A higher cell voltage therefore allows less current."""
    p_rate = interpolate(tuple(table), tuple(table.values()), temperature)
    return p_rate * MB31_POWER_AT_1P_WATT / cell_voltage


def allowed_current(current_map: CurrentMap, measurement: Measurement) -> Ampere:
    """The worst temperature of both sensors applies, because cold and heat both limit the current."""
    return min(
        current_map(temperature, measurement.state_of_charge, measurement.highest_cell)
        for displayed in measurement.cell_temperatures
        for temperature in possible_temperatures(displayed)
    )


def possible_temperatures(displayed: Celsius) -> list[float]:
    """The BMS cuts off decimals: 18.7 °C arrives as 18, −0.7 °C presumably as 0."""
    if displayed > 0:
        return [displayed, displayed + 1]
    if displayed < 0:
        return [displayed - 1, displayed]
    return [-1, 0, 1]
