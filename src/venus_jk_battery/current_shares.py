"""Measures how the total current is shared between the parallel packs."""

from collections.abc import Mapping

from venus_jk_battery.measurement import Ampere
from venus_jk_battery.smoothing import Seconds, Smoothing

type Branch = str
"""A pack or the group of all silent packs."""
type Share = float
type PackCount = int

TIME_CONSTANT: Seconds = 30
MEASURING_TIME_UNTIL_VALID: Seconds = 60
MIN_TOTAL_CURRENT_TO_MEASURE: Ampere = 20
MEASUREMENT_EXPIRES_AFTER: Seconds = 3600
"""The sharing depends on the state of charge. What was true yesterday with a full battery is wrong today."""

SURCHARGE_WITHOUT_MEASUREMENT = 1.2
"""At a medium state of charge one pack carried up to 36 instead of 33 %, above 90 % state of charge up to 41 %."""

MIN_FRACTION_OF_EQUAL_SHARE = 0.5
"""A pack that carries little current now may soon carry more again."""


class CurrentShares:
    """Valid for one direction, because the current is shared differently while charging and discharging."""

    def __init__(self) -> None:
        self._pack_counts: dict[Branch, PackCount] = {}
        self._discard_measurement()

    def _discard_measurement(self) -> None:
        self._currents = {branch: Smoothing(TIME_CONSTANT) for branch in self._pack_counts}
        self._measuring_time: Seconds = 0
        self._last_measurement: Seconds | None = None
        self._measuring_without_pause = False

    def add(self, now: Seconds, pack_counts: Mapping[Branch, PackCount], currents: Mapping[Branch, Ampere]) -> None:
        """Currents in the direction in question count as positive. If the current of a branch is missing, the old
        state remains."""
        if pack_counts != self._pack_counts or self._measurement_has_expired(now):
            self._pack_counts = dict(pack_counts)
            self._discard_measurement()
        if currents.keys() == pack_counts.keys() and sum(currents.values()) >= MIN_TOTAL_CURRENT_TO_MEASURE:
            self._measure(now, currents)
        else:
            self._measuring_without_pause = False

    def _measurement_has_expired(self, now: Seconds) -> bool:
        return self._last_measurement is not None and now - self._last_measurement > MEASUREMENT_EXPIRES_AFTER

    def _measure(self, now: Seconds, currents: Mapping[Branch, Ampere]) -> None:
        """Smooths over the measuring time instead of the clock. Otherwise the first value after a pause displaces
        all earlier ones, and during a load step it is skewed because the packs do not respond at the same moment."""
        if self._measuring_without_pause and self._last_measurement is not None:
            self._measuring_time += now - self._last_measurement
        self._last_measurement = now
        self._measuring_without_pause = True
        for branch, current in currents.items():
            self._currents[branch].add(self._measuring_time, current)

    def share(self, branch: Branch) -> Share:
        equal_share = self._pack_counts[branch] / sum(self._pack_counts.values())
        if self._measuring_time < MEASURING_TIME_UNTIL_VALID:
            return min(1.0, SURCHARGE_WITHOUT_MEASUREMENT * equal_share)
        measured = self._currents[branch].value / sum(current.value for current in self._currents.values())
        return max(measured, MIN_FRACTION_OF_EQUAL_SHARE * equal_share)
