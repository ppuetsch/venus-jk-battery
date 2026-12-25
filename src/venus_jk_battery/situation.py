"""Classifies each pack: visible, silent or disconnected."""

from collections.abc import Mapping
from dataclasses import dataclass

from venus_jk_battery.measurement import Ampere, Measurement, Volt
from venus_jk_battery.packs import PACKS, Pack
from venus_jk_battery.smoothing import Seconds, Smoothing

SILENT_AFTER: Seconds = 5
"""Five missed polls. An old pack voltage must not influence the charge voltage for longer than that."""

OBSERVATION_TIME: Seconds = 60
TIME_CONSTANT: Seconds = 20
"""Victron and the BMS do not measure at the same moment. During fast changes they differ by up to 19 A, smoothed by
up to 2.1 A."""

MIN_HIDDEN_CURRENT: Ampere = 3
MIN_TOTAL_CURRENT_FOR_VERDICT: Ampere = 25
"""A pack carries at least 30 %, here 7.5 A. Even with twice the measured deviation (4.2 A), 3.3 A of that remain,
which is more than MIN_HIDDEN_CURRENT."""


@dataclass(frozen=True)
class Reception:
    measurement: Measurement
    timestamp: Seconds

    def is_fresh(self, now: Seconds) -> bool:
        return now - self.timestamp <= SILENT_AFTER


@dataclass(frozen=True)
class VictronValues:
    """Measured by the MultiPlus, positive current charges the battery. None means not available."""

    voltage: Volt | None
    current: Ampere | None


type Receptions = Mapping[Pack, Reception]


@dataclass(frozen=True)
class Situation:
    now: Seconds
    visible: dict[Pack, Measurement]
    silent: dict[Pack, Seconds]
    """Packs without a response that may still carry current, and the time since when that has been so."""
    disconnected: frozenset[Pack]
    """Packs without a response that are proven to carry no current."""
    victron: VictronValues

    @property
    def visible_current(self) -> Ampere:
        return sum(measurement.current for measurement in self.visible.values())

    @property
    def hidden_current(self) -> Ampere | None:
        """What the silent packs carry together."""
        return None if self.victron.current is None else self.victron.current - self.visible_current

    def all_respond(self) -> bool:
        return not self.silent and not self.disconnected

    def none_responds(self) -> bool:
        return not self.visible


class SituationAssessment:
    """Until proven otherwise, a silent pack counts as connected: a broken adapter is more likely than a pack that
    switched off, and the assumption leads to the lower charge limit."""

    def __init__(self) -> None:
        self._silent_since: dict[Pack, Seconds] = {}
        self._disconnected: frozenset[Pack] = frozenset()
        self._current_comparison = _CurrentComparison()

    def assess(self, now: Seconds, receptions: Receptions, victron: VictronValues) -> Situation:
        visible = {pack: reception.measurement for pack, reception in receptions.items() if reception.is_fresh(now)}
        without_response = frozenset(PACKS) - visible.keys()
        current = sum(measurement.current for measurement in visible.values())
        self._current_comparison.add(now, without_response, victron.current, current)
        self._disconnected = self._determine_disconnected(without_response)
        self._silent_since = {
            pack: self._silent_since.get(pack, now) for pack in PACKS if pack in self._silent(without_response)
        }
        return Situation(now, visible, dict(self._silent_since), self._disconnected, victron)

    def _silent(self, without_response: frozenset[Pack]) -> frozenset[Pack]:
        return without_response - self._disconnected

    def _determine_disconnected(self, without_response: frozenset[Pack]) -> frozenset[Pack]:
        if self._current_comparison.proves_current():
            return frozenset()
        if self._current_comparison.proves_disconnection():
            return without_response
        return self._disconnected & without_response


class _CurrentComparison:
    """Compares the current at the MultiPlus with the sum of the visible packs."""

    def __init__(self) -> None:
        self._without_response: frozenset[Pack] = frozenset()
        self._start_over()

    def _start_over(self) -> None:
        self._started_at: Seconds | None = None
        self._duration: Seconds = 0
        self._total = Smoothing(TIME_CONSTANT)
        self._hidden = Smoothing(TIME_CONSTANT)

    def add(
        self, now: Seconds, without_response: frozenset[Pack], total_current: Ampere | None, visible_current: Ampere
    ) -> None:
        if without_response != self._without_response or total_current is None:
            self._start_over()
        self._without_response = without_response
        if total_current is None:
            return
        self._started_at = now if self._started_at is None else self._started_at
        self._duration = now - self._started_at
        self._total.add(now, total_current)
        self._hidden.add(now, total_current - visible_current)

    def proves_current(self) -> bool:
        return self._is_conclusive() and abs(self._hidden.value) >= MIN_HIDDEN_CURRENT

    def proves_disconnection(self) -> bool:
        enough_current = abs(self._total.value) >= MIN_TOTAL_CURRENT_FOR_VERDICT
        return self._is_conclusive() and enough_current and not self.proves_current()

    def _is_conclusive(self) -> bool:
        return bool(self._without_response) and self._duration >= OBSERVATION_TIME
