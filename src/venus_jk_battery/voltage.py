"""Which voltage the driver reports and up to which voltage it charges."""

from venus_jk_battery.measurement import CELL_COUNT, Measurement, Volt
from venus_jk_battery.situation import Situation

FULL_CELL_VOLTAGE: Volt = 3.45
MAX_CHARGE_VOLTAGE: Volt = CELL_COUNT * FULL_CELL_VOLTAGE
MIN_CHARGE_VOLTAGE: Volt = 53.2
"""3.325 V per cell, the previous float voltage. Below it a full cell takes no more charge."""

DISCHARGE_CUTOFF_VOLTAGE: Volt = 49.6

MAX_DEVIATION_FROM_VICTRON: Volt = 0.6
"""Up to 135 A, at most 0.41 V were measured between MultiPlus and pack."""


def reported_voltage(situation: Situation) -> Volt | None:
    """Venus compensates the cable loss with this value and raises the charge voltage as long as it is too low. When
    in doubt, the higher value therefore counts."""
    pack_voltages = [measurement.voltage for measurement in situation.visible.values()]
    if (
        pack_voltages
        and situation.all_respond()
        and _agrees_with_victron(max(pack_voltages), situation.victron.voltage)
    ):
        return max(pack_voltages)
    victron_voltage = [] if situation.victron.voltage is None else [situation.victron.voltage]
    return max(pack_voltages + victron_voltage, default=None)


def _agrees_with_victron(pack_voltage: Volt, victron_voltage: Volt | None) -> bool:
    return victron_voltage is None or abs(victron_voltage - pack_voltage) <= MAX_DEVIATION_FROM_VICTRON


def charge_voltage(situation: Situation) -> Volt:
    charging = [measurement for measurement in situation.visible.values() if measurement.charge_allowed]
    return min((_charge_voltage_for(measurement) for measurement in charging), default=MAX_CHARGE_VOLTAGE)


def _charge_voltage_for(measurement: Measurement) -> Volt:
    """The pack voltage at which the highest cell is full if its lead over the mean stays as it is."""
    lead = measurement.highest_cell - measurement.mean_cell
    return max(MIN_CHARGE_VOLTAGE, MAX_CHARGE_VOLTAGE - CELL_COUNT * lead)
