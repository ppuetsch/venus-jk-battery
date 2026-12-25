"""Records how the replaced driver dbus-serialbattery decodes the test telegrams (golden master).

    python tools/generate_reference.py ../dbus-serialbattery/dbus-serialbattery

Known decoding errors of the old driver are listed in corrections() and replace its values.
"""

import importlib
import logging
import sys
from itertools import chain
from pathlib import Path
from typing import Any

from case_files import RECORDED, REFERENCE, SYNTHETIC, CaseName, load_telegrams, write_rows

type Values = dict[str, object]

ALARM_NAMES = (
    "high_voltage",
    "high_cell_voltage",
    "low_voltage",
    "low_cell_voltage",
    "low_soc",
    "high_charge_current",
    "high_discharge_current",
    "cell_imbalance",
    "high_charge_temperature",
    "low_charge_temperature",
    "high_temperature",
    "low_temperature",
    "high_internal_temperature",
)


def corrections() -> dict[CaseName, Values]:
    """Negative temperatures only start at 101, the old driver already converts from 99 on. If bit 3 of the switch
    state is set ("battery down"), it reads all switches shifted by one position."""
    switch_states: dict[CaseName, Values] = {
        f"switch_state/{bits:04b}": {
            "charge_allowed": bool(bits & 0b001),
            "discharge_allowed": bool(bits & 0b010),
            "balancing": bool(bits & 0b100),
        }
        for bits in range(0b1000, 0b10000)
    }
    return {"temperature/99": {"temperature_1": 99}, "temperature/100": {"temperature_1": 100}, **switch_states}


class OldDriver:
    def __init__(self, directory: Path) -> None:
        sys.path.insert(0, str(directory))
        self._module: Any = importlib.import_module("bms.jkbms")
        logging.getLogger("SerialBattery").setLevel(logging.CRITICAL)

    def decode(self, telegram: bytes) -> Values | None:
        """None means: the old driver rejected the telegram or failed on it."""
        battery = self._battery_with_response(telegram)
        try:
            result = battery.refresh_data() and battery.get_settings() and battery.refresh_data()
        except Exception as error:
            print(f"old driver fails: {error!r}", file=sys.stderr)
            return None
        return values_of_battery(battery) if result else None

    def _battery_with_response(self, telegram: bytes) -> Any:
        self._module.read_serial_data = lambda *_, **__: bytearray(telegram)
        battery = self._module.Jkbms("recording", 115200, None)
        battery.update_ha_max_charge_current = lambda: None
        battery.update_is_pv_battery_discharge_enabled = lambda: None
        return battery


def values_of_battery(battery: Any) -> Values:
    return {
        "cell_voltages": [cell.voltage for cell in battery.cells],
        "mosfet_temperature": battery.temperature_mos,
        "temperature_1": battery.temperature_1,
        "temperature_2": battery.temperature_2,
        "voltage": battery.voltage,
        "current": battery.current + 0.0,
        "state_of_charge": battery.soc,
        "charge_cycles": battery.history.charge_cycles,
        "capacity": battery.capacity,
        "charge_allowed": battery.charge_fet,
        "discharge_allowed": battery.discharge_fet,
        "balancing": battery.balancing,
        "alarms": {name: getattr(battery.protection, name) for name in ALARM_NAMES},
        "version": battery.version,
        "pack": battery.unique_identifier(),
    }


def reference_row(case: CaseName, values: Values | None, correction: Values) -> dict[str, object]:
    """ "old_driver" keeps visible which values were corrected."""
    if values is None:
        return {"case": case, "values": None}
    wrong_values = {name: values[name] for name, correct in correction.items() if values[name] != correct}
    row: dict[str, object] = {"case": case, "values": values | correction}
    return row | {"old_driver": wrong_values} if wrong_values else row


def main() -> None:
    old_driver = OldDriver(Path(sys.argv[1]).resolve())
    known_corrections = corrections()
    cases = chain(load_telegrams(RECORDED).items(), load_telegrams(SYNTHETIC).items())
    write_rows(
        REFERENCE,
        (reference_row(case, old_driver.decode(telegram), known_corrections.get(case, {})) for case, telegram in cases),
    )


if __name__ == "__main__":
    main()
