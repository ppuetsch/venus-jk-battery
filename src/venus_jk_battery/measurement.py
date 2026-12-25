"""Translates the fields of a telegram into readings with units."""

from collections.abc import Iterator
from dataclasses import dataclass

from venus_jk_battery.telegram import CELL_VOLTAGES, FieldId, Fields, parse_fields

type Volt = float
type Ampere = float
type Celsius = int
type Percent = float
type AlarmName = str
type AlarmSeverity = int
type Alarms = dict[AlarmName, AlarmSeverity]

CELL_COUNT = 16
BYTES_PER_CELL = 3

MOSFET_TEMPERATURE: FieldId = 0x80
TEMPERATURE_1: FieldId = 0x81
TEMPERATURE_2: FieldId = 0x82
VOLTAGE: FieldId = 0x83
CURRENT: FieldId = 0x84
STATE_OF_CHARGE: FieldId = 0x85
CHARGE_CYCLES: FieldId = 0x87
ALARMS: FieldId = 0x8B
SWITCH_STATE: FieldId = 0x8C
CAPACITY: FieldId = 0xAA
MANUFACTURE_DATE: FieldId = 0xB5
VERSION: FieldId = 0xB7
REQUIRED_FIELDS = frozenset(
    {
        CELL_VOLTAGES,
        MOSFET_TEMPERATURE,
        TEMPERATURE_1,
        TEMPERATURE_2,
        VOLTAGE,
        CURRENT,
        STATE_OF_CHARGE,
        CHARGE_CYCLES,
        ALARMS,
        SWITCH_STATE,
        CAPACITY,
        MANUFACTURE_DATE,
        VERSION,
    }
)

CHARGE_DIRECTION = 0x8000
HIGHEST_POSITIVE_TEMPERATURE = 100

WARNING: AlarmSeverity = 1
ALARM: AlarmSeverity = 2

ALARM_BITS: dict[int, tuple[AlarmName, AlarmSeverity]] = {
    0: ("LowSoc", ALARM),
    1: ("HighInternalTemperature", ALARM),
    2: ("HighVoltage", ALARM),
    3: ("LowVoltage", ALARM),
    5: ("HighChargeCurrent", WARNING),
    6: ("HighDischargeCurrent", WARNING),
    7: ("CellImbalance", WARNING),
    10: ("HighCellVoltage", WARNING),
    11: ("LowCellVoltage", WARNING),
    12: ("InternalFailure", WARNING),
    13: ("InternalFailure", WARNING),
}
"""Names as under /Alarms at Victron. The severities come from the replaced driver, which ignored bits 12 and 13
(protection chip)."""

HEAT_BITS = (4, 8)
COLD_BIT = 9

MIN_CELL_VOLTAGE: Volt = 1.0
MAX_CELL_VOLTAGE: Volt = 5.0
MAX_STATE_OF_CHARGE: Percent = 100


class ImplausibleMeasurementError(ValueError):
    """The telegram is formally valid, but its values cannot be right."""


@dataclass(frozen=True)
class Measurement:
    cell_voltages: tuple[Volt, ...]
    mosfet_temperature: Celsius
    cell_temperatures: tuple[Celsius, Celsius]
    voltage: Volt
    current: Ampere
    state_of_charge: Percent
    charge_cycles: int
    capacity: int
    charge_allowed: bool
    discharge_allowed: bool
    balancing: bool
    alarms: Alarms
    manufacture_date: str
    version: str

    @property
    def highest_cell(self) -> Volt:
        return max(self.cell_voltages)

    @property
    def lowest_cell(self) -> Volt:
        return min(self.cell_voltages)

    @property
    def mean_cell(self) -> Volt:
        return sum(self.cell_voltages) / len(self.cell_voltages)


def parse_measurement(telegram: bytes) -> Measurement:
    """Implausible values reject the whole telegram. The pack then soon counts as silent, and there are cautious
    rules for that. Reusing single old values would go unnoticed."""
    fields = parse_fields(telegram)
    if missing := REQUIRED_FIELDS - fields.keys():
        raise ImplausibleMeasurementError(
            f"missing fields: {', '.join(f'0x{field_id:02x}' for field_id in sorted(missing))}"
        )
    measurement = _from_fields(fields)
    _check_plausibility(measurement)
    return measurement


def _from_fields(fields: Fields) -> Measurement:
    current = _current(_to_int(fields[CURRENT]))
    switches = _to_int(fields[SWITCH_STATE])
    return Measurement(
        cell_voltages=tuple(_cell_voltages(fields[CELL_VOLTAGES][1:])),
        mosfet_temperature=_temperature(_to_int(fields[MOSFET_TEMPERATURE])),
        cell_temperatures=(_temperature(_to_int(fields[TEMPERATURE_1])), _temperature(_to_int(fields[TEMPERATURE_2]))),
        voltage=_to_int(fields[VOLTAGE]) / 100,
        current=current,
        state_of_charge=_to_int(fields[STATE_OF_CHARGE]),
        charge_cycles=_to_int(fields[CHARGE_CYCLES]),
        capacity=_to_int(fields[CAPACITY]),
        charge_allowed=_bit_set(switches, 0),
        discharge_allowed=_bit_set(switches, 1),
        balancing=_bit_set(switches, 2),
        alarms=_alarms(_to_int(fields[ALARMS]), is_charging=current > 0),
        manufacture_date=_text(fields[MANUFACTURE_DATE]),
        version=_text(fields[VERSION]).replace("_", " ").strip(),
    )


def _to_int(value: bytes) -> int:
    return int.from_bytes(value, "big")


def _text(value: bytes) -> str:
    return value.decode("ascii", errors="replace").strip("\x00 ")


def _bit_set(value: int, bit: int) -> bool:
    return bool(value >> bit & 1)


def _cell_voltages(entries: bytes) -> Iterator[Volt]:
    """For each cell a number and the voltage in millivolts."""
    for position in range(0, len(entries), BYTES_PER_CELL):
        yield _to_int(entries[position + 1 : position + BYTES_PER_CELL]) / 1000


def _temperature(raw_value: int) -> Celsius:
    """The protocol sends −1 °C as 101 and −40 °C as 140."""
    return raw_value if raw_value <= HIGHEST_POSITIVE_TEMPERATURE else HIGHEST_POSITIVE_TEMPERATURE - raw_value


def _current(raw_value: int) -> Ampere:
    """Positive is charging, as at Victron."""
    magnitude = (raw_value & ~CHARGE_DIRECTION) / 100
    return magnitude if raw_value & CHARGE_DIRECTION else 0.0 - magnitude


def _alarms(bits: int, *, is_charging: bool) -> Alarms:
    """Victron separates temperature alarms while charging from all others, the BMS does not."""
    alarms = {name: severity for bit, (name, severity) in ALARM_BITS.items() if _bit_set(bits, bit)}
    if any(_bit_set(bits, bit) for bit in HEAT_BITS):
        alarms["HighChargeTemperature" if is_charging else "HighTemperature"] = WARNING
    if _bit_set(bits, COLD_BIT):
        alarms["LowChargeTemperature" if is_charging else "LowTemperature"] = WARNING
    return alarms


def _check_plausibility(measurement: Measurement) -> None:
    if len(measurement.cell_voltages) != CELL_COUNT:
        raise ImplausibleMeasurementError(f"{len(measurement.cell_voltages)} cells")
    if measurement.lowest_cell < MIN_CELL_VOLTAGE or measurement.highest_cell > MAX_CELL_VOLTAGE:
        raise ImplausibleMeasurementError(f"cell voltages {measurement.lowest_cell} to {measurement.highest_cell} V")
    if measurement.state_of_charge > MAX_STATE_OF_CHARGE:
        raise ImplausibleMeasurementError(f"state of charge {measurement.state_of_charge} %")
