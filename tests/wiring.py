"""Calculates the cable currents of the installation from the pack currents.

Plus and minus each form a ring: busbar, pack 1, middle pack, pack 2, busbar. The terminals of a switched-off
pack stay part of the ring.
"""

from collections.abc import Mapping
from dataclasses import dataclass

from venus_jk_battery.measurement import Ampere
from venus_jk_battery.packs import NEW_LF304, NEW_MB31, OLD_LF304, Pack

type Milliohm = float

COPPER_MILLIOHM_MM2_PER_METER = 17.5
CONTACT_RESISTANCE_PER_CABLE: Milliohm = 0.2
"""Matches the resistances measured at the installation."""


@dataclass(frozen=True)
class Cable:
    cross_section_mm2: float
    length_m: float
    max_current: Ampere
    """With 30 °C air the conductor reaches about 60 °C at this current."""

    @property
    def resistance(self) -> Milliohm:
        return COPPER_MILLIOHM_MM2_PER_METER * self.length_m / self.cross_section_mm2 + CONTACT_RESISTANCE_PER_CABLE


THIN_SUPPLY_CABLE = Cable(cross_section_mm2=25, length_m=2, max_current=120)
THICK_SUPPLY_CABLE = Cable(cross_section_mm2=50, length_m=1.5, max_current=192)
PACK_LINK_CABLE = Cable(cross_section_mm2=21.15, length_m=0.5, max_current=110)

type CableCurrents = list[tuple[Cable, Ampere]]


def cable_currents(pack_currents: Mapping[Pack, Ampere]) -> CableCurrents:
    plus = _ring_currents(pack_currents, to_pack_1=THIN_SUPPLY_CABLE, to_pack_2=THICK_SUPPLY_CABLE)
    minus = _ring_currents(pack_currents, to_pack_1=THICK_SUPPLY_CABLE, to_pack_2=THIN_SUPPLY_CABLE)
    return plus + minus


def _ring_currents(pack_currents: Mapping[Pack, Ampere], to_pack_1: Cable, to_pack_2: Cable) -> CableCurrents:
    """Around the ring the voltage drops cancel out. That determines how the middle pack splits its current."""
    pack_1, pack_2, middle = (pack_currents[pack] for pack in (OLD_LF304, NEW_MB31, NEW_LF304))
    ring_resistance = to_pack_1.resistance + to_pack_2.resistance + 2 * PACK_LINK_CABLE.resistance
    via_pack_1 = (
        PACK_LINK_CABLE.resistance * middle + to_pack_2.resistance * (pack_2 + middle) - to_pack_1.resistance * pack_1
    ) / ring_resistance
    via_pack_2 = middle - via_pack_1
    return [
        (PACK_LINK_CABLE, via_pack_1),
        (PACK_LINK_CABLE, via_pack_2),
        (to_pack_1, pack_1 + via_pack_1),
        (to_pack_2, pack_2 + via_pack_2),
    ]
