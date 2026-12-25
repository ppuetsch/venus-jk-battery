"""Allowed continuous charge current of the cells by datasheet. Origin and rules: docs/design_decisions.md."""

from venus_jk_battery.current_map import CRate, PRate, current_lf304, current_mb31
from venus_jk_battery.measurement import Ampere, Celsius, Percent, Volt

LF304_STATE_OF_CHARGE: tuple[Percent, ...] = (0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 95, 98)
LF304_CONTINUOUS_CHARGE: dict[Celsius, tuple[CRate, ...]] = {
    -10: (0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
    -5: (0.15, 0.15, 0.15, 0.15, 0.12, 0.12, 0.08, 0.08, 0.07, 0.05, 0.05, 0.05),
    0: (0.3, 0.3, 0.3, 0.25, 0.12, 0.12, 0.1, 0.1, 0.08, 0.08, 0.05, 0.05),
    5: (0.45, 0.45, 0.35, 0.35, 0.25, 0.25, 0.19, 0.16, 0.13, 0.12, 0.12, 0.12),
    10: (0.7, 0.68, 0.65, 0.56, 0.5, 0.5, 0.37, 0.37, 0.37, 0.37, 0.12, 0.12),
    25: (1, 1, 1, 1, 1, 1, 1, 1, 1, 0.8, 0.5, 0.5),
    45: (1, 1, 1, 1, 1, 1, 1, 1, 1, 0.8, 0.5, 0.5),
    55: (0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.4, 0.4),
    60: (0.28, 0.28, 0.28, 0.28, 0.28, 0.28, 0.28, 0.28, 0.28, 0.28, 0.28, 0.28),
    65: (0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
}
"""EVE PBRI-LF304-D06-01, version E, table 9. The 100 % column (all zero) is left out on purpose: if a BMS reports
100 % too early, the installation would otherwise never reach the real full charge that recalibrates the state of
charge."""

MB31_COLD_LIMIT: Celsius = 0
MB31_CONTINUOUS_CHARGE: dict[Celsius, PRate] = {0: 0.05, 5: 0.12, 10: 0.3, 15: 0.5, 55: 0.5, 60: 0}
"""EVE PBRI-MB31-D06-01, version A, table 5, valid for every state of charge."""


def charge_current_lf304(temperature: float, state_of_charge: Percent, _cell_voltage: Volt) -> Ampere:
    return current_lf304(LF304_CONTINUOUS_CHARGE, LF304_STATE_OF_CHARGE, temperature, state_of_charge)


def charge_current_mb31(temperature: float, _state_of_charge: Percent, cell_voltage: Volt) -> Ampere:
    return 0 if temperature < MB31_COLD_LIMIT else current_mb31(MB31_CONTINUOUS_CHARGE, temperature, cell_voltage)
