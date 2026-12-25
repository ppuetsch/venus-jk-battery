"""The three packs of the installation and how the driver recognises them."""

from dataclasses import dataclass

from venus_jk_battery.charge_map import charge_current_lf304, charge_current_mb31
from venus_jk_battery.current_map import CurrentMap
from venus_jk_battery.discharge_map import discharge_current_lf304, discharge_current_mb31
from venus_jk_battery.measurement import Measurement

type PackName = str


@dataclass(frozen=True)
class Pack:
    name: PackName
    identifier: str
    """Part of the D-Bus paths and therefore without spaces. Home Assistant reads these paths, so the German labels
    stay."""
    manufacture_year: str
    reported_capacities: frozenset[int]
    capacity_ah: float
    charge_map: CurrentMap
    discharge_map: CurrentMap
    connected_to_busbar: bool

    def matches(self, measurement: Measurement) -> bool:
        return (
            measurement.manufacture_date.startswith(self.manufacture_year)
            and measurement.capacity in self.reported_capacities
        )


OLD_LF304 = Pack(
    "Alt LF304", "AltLf304", "22", frozenset({304}), 304, charge_current_lf304, discharge_current_lf304, True
)
NEW_MB31 = Pack(
    "Neu MB31", "NeuMb31", "24", frozenset({310, 314}), 314, charge_current_mb31, discharge_current_mb31, True
)
NEW_LF304 = Pack(
    "Neu LF304", "NeuLf304", "24", frozenset({304}), 304, charge_current_lf304, discharge_current_lf304, False
)
PACKS = (OLD_LF304, NEW_MB31, NEW_LF304)
"""The BMS of Neu MB31 is set to 310 Ah. 314 Ah as in the datasheet is accepted too, in case someone corrects it."""


class UnknownPackError(ValueError):
    """Manufacture year and capacity match none of the packs."""


def identify_pack(measurement: Measurement) -> Pack:
    """By content, not by port: the USB adapters have no serial number and can be swapped."""
    for pack in PACKS:
        if pack.matches(measurement):
            return pack
    raise UnknownPackError(f"manufacture date {measurement.manufacture_date}, capacity {measurement.capacity} Ah")
