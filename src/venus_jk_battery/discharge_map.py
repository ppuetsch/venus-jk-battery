"""Allowed continuous discharge current of the cells by datasheet. Origin and rules: docs/design_decisions.md."""

from venus_jk_battery.current_map import CRate, PRate, current_lf304, current_mb31
from venus_jk_battery.measurement import Ampere, Celsius, Percent, Volt

LF304_STATE_OF_CHARGE: tuple[Percent, ...] = (5, 10, 20, 30)
LF304_CONTINUOUS_DISCHARGE: dict[Celsius, tuple[CRate, ...]] = {
    -36: (0, 0, 0, 0),
    -35: (0, 0, 0.1, 0.1),
    -30: (0.03, 0.06, 0.12, 0.25),
    -20: (0.06, 0.12, 0.25, 0.5),
    -10: (0.19, 0.38, 0.5, 0.5),
    0: (0.28, 0.56, 1, 1),
    25: (0.38, 0.75, 1, 1),
    60: (0.38, 0.75, 1, 1),
    65: (0, 0, 0, 0),
}
"""EVE PBRI-LF304-D06-01, version E, table 12. Nothing changes above 30 %. The 0 % column (all zero) is left out on
purpose: a BMS that shows 0 % too early would otherwise block the whole battery. The cell voltage decides when
discharging ends."""

MB31_CONTINUOUS_DISCHARGE: dict[Celsius, PRate] = {-30: 0, -20: 0.5, 55: 0.5, 60: 0}
"""EVE PBRI-MB31-D06-01, version A, table 7, valid for every state of charge."""


def discharge_current_lf304(temperature: float, state_of_charge: Percent, _cell_voltage: Volt) -> Ampere:
    return current_lf304(LF304_CONTINUOUS_DISCHARGE, LF304_STATE_OF_CHARGE, temperature, state_of_charge)


def discharge_current_mb31(temperature: float, _state_of_charge: Percent, cell_voltage: Volt) -> Ampere:
    return current_mb31(MB31_CONTINUOUS_DISCHARGE, temperature, cell_voltage)
