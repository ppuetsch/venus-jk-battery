"""How much current the whole battery may charge and discharge. Reasons for all numbers: docs/design_decisions.md."""

from dataclasses import dataclass
from enum import Enum

from venus_jk_battery.current_map import allowed_current, interpolate
from venus_jk_battery.current_shares import Branch, CurrentShares, PackCount
from venus_jk_battery.measurement import Ampere, Measurement
from venus_jk_battery.packs import PACKS, Pack
from venus_jk_battery.situation import Situation
from venus_jk_battery.smoothing import Seconds

type DeratingCurve = dict[float, float]
"""A reading and the fraction of the continuous current that is still allowed there."""

CONTINUOUS_CURRENT_PER_PACK: Ampere = 135
"""The BMS switch off by themselves at 150 A, after 30 s of charging or 300 s of discharging."""

CONTINUOUS_CURRENT_AFTER_BUSBAR_PACK_FAILURE: Ampere = 100
"""If a pack with its own connection to the busbar switches off, the whole current of the middle pack flows through a
single pack link cable. No circuit breaker protects that cable. With 100 A it stays below 60 °C."""

MAX_TOTAL_CURRENT: Ampere = 300

DATASHEET_MARGIN = 0.8

CHARGE_FACTOR_WITH_SILENT_PACK = 0.5
CHARGE_STOP_WITH_SILENT_PACK_AFTER: Seconds = 3600
DISCHARGE_STOP_WITHOUT_RESPONSE_AFTER: Seconds = 300

CHARGE_DERATING_BY_HIGHEST_CELL: DeratingCurve = {3.45: 1, 3.50: 0.05, 3.55: 0}
DISCHARGE_DERATING_BY_LOWEST_CELL: DeratingCurve = {3.00: 0, 3.05: 0.003, 3.11: 0.02, 3.12: 0.06, 3.13: 1}
DISCHARGE_DERATING_IN_HEAT: DeratingCurve = {40: 1, 50: 0}
"""Stricter than the datasheet. For cold, only the discharge map applies."""

SILENT_PACKS: Branch = "silent packs"


class Direction(Enum):
    CHARGE = 1
    DISCHARGE = -1

    def is_allowed(self, measurement: Measurement) -> bool:
        return measurement.charge_allowed if self is Direction.CHARGE else measurement.discharge_allowed


@dataclass(frozen=True)
class CurrentLimits:
    charge: Ampere
    discharge: Ampere


class LimitCalculation:
    def __init__(self) -> None:
        self._shares = {direction: CurrentShares() for direction in Direction}
        self._last_response: Seconds | None = None
        self._last_discharge_limit: Ampere = 0

    def compute(self, situation: Situation) -> CurrentLimits:
        for direction, shares in self._shares.items():
            shares.add(situation.now, _pack_counts(situation, direction), _currents(situation, direction))
        return CurrentLimits(charge=self._charge_limit(situation), discharge=self._discharge_limit(situation))

    def _charge_limit(self, situation: Situation) -> Ampere:
        if situation.none_responds() or _is_silent_for_too_long(situation):
            return 0
        factor = CHARGE_FACTOR_WITH_SILENT_PACK if situation.silent else 1
        return factor * self._total_limit(situation, Direction.CHARGE)

    def _discharge_limit(self, situation: Situation) -> Ampere:
        """If no pack responds, the last limit stays valid for a while, so that a short failure does not immediately
        cut the house off from the battery."""
        if not situation.none_responds():
            self._last_response = situation.now
            self._last_discharge_limit = self._total_limit(situation, Direction.DISCHARGE)
        return 0 if self._deadline_has_passed(situation.now) else self._last_discharge_limit

    def _deadline_has_passed(self, now: Seconds) -> bool:
        return self._last_response is None or now - self._last_response >= DISCHARGE_STOP_WITHOUT_RESPONSE_AFTER

    def _total_limit(self, situation: Situation, direction: Direction) -> Ampere:
        """The total current at which the first pack reaches its own limit."""
        shares = self._shares[direction]
        limits = _branch_limits(situation, direction)
        if not limits:
            return 0
        return min(MAX_TOTAL_CURRENT, *(limit / shares.share(branch) for branch, limit in limits.items()))


def charge_limits_per_pack(situation: Situation) -> dict[Pack, Ampere]:
    """What each visible pack may charge on its own. If its BMS blocks charging, that is 0 A."""
    return dict.fromkeys(situation.visible, 0.0) | _participant_limits(situation, Direction.CHARGE)


def _is_silent_for_too_long(situation: Situation) -> bool:
    return any(situation.now - since >= CHARGE_STOP_WITH_SILENT_PACK_AFTER for since in situation.silent.values())


def _participants(situation: Situation, direction: Direction) -> dict[Pack, Measurement]:
    return {pack: measurement for pack, measurement in situation.visible.items() if direction.is_allowed(measurement)}


def _pack_counts(situation: Situation, direction: Direction) -> dict[Branch, PackCount]:
    counts = {pack.name: 1 for pack in _participants(situation, direction)}
    return counts | ({SILENT_PACKS: len(situation.silent)} if situation.silent else {})


def _currents(situation: Situation, direction: Direction) -> dict[Branch, Ampere]:
    currents = {pack.name: measurement.current for pack, measurement in _participants(situation, direction).items()}
    if situation.silent and situation.hidden_current is not None:
        currents[SILENT_PACKS] = situation.hidden_current
    return {branch: max(0.0, direction.value * current) for branch, current in currents.items()}


def _branch_limits(situation: Situation, direction: Direction) -> dict[Branch, Ampere]:
    """Together the silent packs only get the limit of a single one, because possibly only one of them still carries
    current."""
    limits = {pack.name: limit for pack, limit in _participant_limits(situation, direction).items()}
    if situation.silent:
        limits[SILENT_PACKS] = min(
            _continuous_current(situation, direction), _estimated_cell_limit(situation, direction)
        )
    return limits


def _participant_limits(situation: Situation, direction: Direction) -> dict[Pack, Ampere]:
    continuous_current = _continuous_current(situation, direction)
    return {
        pack: min(continuous_current, _cell_limit(pack, measurement, direction))
        for pack, measurement in _participants(situation, direction).items()
    }


def _continuous_current(situation: Situation, direction: Direction) -> Ampere:
    participants = _participants(situation, direction).keys() | situation.silent.keys()
    non_participants = frozenset(PACKS) - participants
    busbar_pack_failed = any(pack.connected_to_busbar for pack in non_participants)
    if busbar_pack_failed or _could_be_switched_off_unnoticed(situation):
        return CONTINUOUS_CURRENT_AFTER_BUSBAR_PACK_FAILURE
    return CONTINUOUS_CURRENT_PER_PACK


def _could_be_switched_off_unnoticed(situation: Situation) -> bool:
    """Of several silent packs only the common current is known. If one of them carries none, nobody notices."""
    return len(situation.silent) > 1


def _cell_limit(pack: Pack, measurement: Measurement, direction: Direction) -> Ampere:
    if direction is Direction.CHARGE:
        by_datasheet = DATASHEET_MARGIN * allowed_current(pack.charge_map, measurement)
        by_cell_voltage = _derating_factor(CHARGE_DERATING_BY_HIGHEST_CELL, measurement.highest_cell)
        return min(CONTINUOUS_CURRENT_PER_PACK, by_datasheet) * by_cell_voltage
    by_datasheet = DATASHEET_MARGIN * allowed_current(pack.discharge_map, measurement)
    in_heat = min(
        _derating_factor(DISCHARGE_DERATING_IN_HEAT, temperature) for temperature in measurement.cell_temperatures
    )
    by_cell_voltage = _derating_factor(DISCHARGE_DERATING_BY_LOWEST_CELL, measurement.lowest_cell)
    return min(CONTINUOUS_CURRENT_PER_PACK, by_datasheet) * min(in_heat, by_cell_voltage)


def _estimated_cell_limit(situation: Situation, direction: Direction) -> Ampere:
    """The packs stand together and are wired in parallel. The worst visible pack serves as a substitute."""
    return min(
        _cell_limit(silent_pack, measurement, direction)
        for silent_pack in situation.silent
        for measurement in situation.visible.values()
    )


def _derating_factor(curve: DeratingCurve, position: float) -> float:
    return interpolate(tuple(curve), tuple(curve.values()), position)
