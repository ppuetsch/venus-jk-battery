"""Packs, measurements and time sequences for the tests of the battery logic."""

from collections.abc import Iterable
from dataclasses import replace

from venus_jk_battery.battery import Battery, BatteryState
from venus_jk_battery.measurement import Measurement
from venus_jk_battery.packs import NEW_LF304, NEW_MB31, OLD_LF304, PACKS, Pack
from venus_jk_battery.situation import Reception, Situation, VictronValues

WITHOUT_VICTRON = VictronValues(voltage=None, current=None)
AT_REST = Measurement(
    cell_voltages=(3.32,) * 16,
    mosfet_temperature=22,
    cell_temperatures=(25, 25),
    voltage=53.12,
    current=0,
    state_of_charge=50,
    charge_cycles=100,
    capacity=304,
    charge_allowed=True,
    discharge_allowed=True,
    balancing=False,
    alarms={},
    manufacture_date="2408",
    version="11.XA S11.48",
)


def with_cell(voltage: float, measurement: Measurement = AT_REST) -> Measurement:
    return replace(measurement, cell_voltages=(*measurement.cell_voltages[1:], voltage))


def with_current(current: float) -> Measurement:
    return replace(AT_REST, current=current)


def three_packs(measurement: Measurement = AT_REST) -> dict[Pack, Measurement]:
    return dict.fromkeys(PACKS, measurement)


def situation(
    visible: dict[Pack, Measurement],
    *,
    now: float = 0,
    silent: dict[Pack, float] | None = None,
    disconnected: Iterable[Pack] = (),
    victron: VictronValues = WITHOUT_VICTRON,
) -> Situation:
    return Situation(now, visible, silent or {}, frozenset(disconnected), victron)


class Installation:
    """Plays time second by second. Silent packs keep carrying current, disconnected ones do not."""

    def __init__(self) -> None:
        self.now = 1000.0
        self.measurements = three_packs()
        self.silent_packs: set[Pack] = set()
        self.disconnected_packs: set[Pack] = set()
        self.victron_reachable = True
        self.victron_deviation = 0.0
        self._receptions: dict[Pack, Reception] = {}
        self._battery = Battery()

    def current(self, total: float) -> None:
        connected_packs = [pack for pack in PACKS if pack not in self.disconnected_packs]
        for pack in PACKS:
            share = total / len(connected_packs) if pack in connected_packs else 0
            self.measurements[pack] = replace(self.measurements[pack], current=share)

    def run(self, seconds: int) -> BatteryState:
        state = self._tick()
        for _ in range(seconds - 1):
            state = self._tick()
        return state

    def _tick(self) -> BatteryState:
        self.now += 1
        for pack in set(PACKS) - self.silent_packs:
            self._receptions[pack] = Reception(self.measurements[pack], self.now)
        return self._battery.update(self.now, self._receptions, self._victron())

    def _victron(self) -> VictronValues:
        if not self.victron_reachable:
            return WITHOUT_VICTRON
        current = sum(measurement.current for measurement in self.measurements.values())
        return VictronValues(voltage=53.2, current=current + self.victron_deviation)


__all__ = ["NEW_LF304", "NEW_MB31", "OLD_LF304", "PACKS"]
