"""Drives the installation to its limit in every combination of failed packs and checks the cables."""

from collections.abc import Iterator
from dataclasses import replace
from itertools import chain, combinations

import pytest
from builders import AT_REST, NEW_LF304, NEW_MB31, OLD_LF304, PACKS, Installation
from wiring import PACK_LINK_CABLE, THICK_SUPPLY_CABLE, THIN_SUPPLY_CABLE, cable_currents

from venus_jk_battery.packs import Pack

type PackSelection = tuple[Pack, ...]

CHARGE, DISCHARGE = 1, -1
UNTIL_ALL_DEADLINES_HAVE_PASSED = 320
"""If no pack responds, the last discharge limit stays valid for five minutes. The cables do not get hot that fast."""
MAX_CURRENT_PER_PACK = 135


def selections() -> Iterator[PackSelection]:
    return chain.from_iterable(combinations(PACKS, count) for count in range(len(PACKS) + 1))


FAILURES = [(silent_packs, off) for silent_packs in selections() for off in selections() if len(off) < len(PACKS)]


def label(packs: object) -> str:
    return "+".join(pack.identifier for pack in packs) or "none" if isinstance(packs, tuple) else str(packs)


def installation_with_failure(silent_packs: PackSelection, switched_off: PackSelection) -> Installation:
    installation = Installation()
    installation.run(10)
    installation.silent_packs, installation.disconnected_packs = set(silent_packs), set(switched_off)
    for pack in switched_off:
        installation.measurements[pack] = replace(AT_REST, charge_allowed=False, discharge_allowed=False)
    return installation


@pytest.mark.parametrize("direction", [CHARGE, DISCHARGE], ids=["charge", "discharge"])
@pytest.mark.parametrize(("silent_packs", "switched_off"), FAILURES, ids=label)
def test_no_cable_and_no_pack_is_overloaded(
    silent_packs: PackSelection, switched_off: PackSelection, direction: int
) -> None:
    installation = installation_with_failure(silent_packs, switched_off)
    installation.current(direction * 60)

    state = installation.run(UNTIL_ALL_DEADLINES_HAVE_PASSED)
    installation.current(direction * (state.charge_limit if direction == CHARGE else state.discharge_limit))

    pack_currents = {pack: measurement.current for pack, measurement in installation.measurements.items()}
    assert all(abs(current) <= MAX_CURRENT_PER_PACK for current in pack_currents.values())
    for cable, current in cable_currents(pack_currents):
        assert abs(current) <= cable.max_current, cable


def test_wiring_matches_the_documentation() -> None:
    without_pack_1 = cable_currents({OLD_LF304: 0, NEW_MB31: 135, NEW_LF304: 135})

    highest = {
        wanted: max(current for cable, current in without_pack_1 if cable is wanted)
        for wanted in (THICK_SUPPLY_CABLE, THIN_SUPPLY_CABLE, PACK_LINK_CABLE)
    }

    assert highest == pytest.approx({THICK_SUPPLY_CABLE: 192, THIN_SUPPLY_CABLE: 125, PACK_LINK_CABLE: 145}, abs=0.5)
