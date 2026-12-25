"""Compares the new driver with the replaced one while only the replaced one is in control.

Usage: PYTHONPATH=src python tools/compare_drivers.py <telegrams.jsonl> <old.jsonl>
The telegrams come from usb_recording.py, the values of the replaced driver from venus_values.py, both recorded
at the same time. Both drivers thus see the same telegrams.
"""

import sys
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from datetime import datetime
from itertools import pairwise
from pathlib import Path
from statistics import median

from replay import PortName, Row, Timestamp, VictronHistory, received_measurements, rows, states

from venus_jk_battery.battery import BatteryState
from venus_jk_battery.measurement import Measurement
from venus_jk_battery.situation import SILENT_AFTER, TIME_CONSTANT, Reception, VictronValues
from venus_jk_battery.smoothing import Smoothing

type DbusPath = str
type Pause = tuple[Timestamp, Timestamp]

MAX_AGE_SECONDS = 4
"""The maximum age of the telegram from which the replaced driver took its published value."""
TOLERANCE = 0.006
WARM_UP_SECONDS = 120
"""Until then the new driver still lacks packs, and its measurement of the current shares is warming up."""
CONTROLLING_INSTANCE = 1
"""Venus applies only the limits of this pack (BmsInstance)."""
AFTERMATH_OF_A_PAUSE_SECONDS = 120
"""This is how long the limits keep rising after a pause."""

COMPARABLE_VALUES: dict[DbusPath, Callable[[Measurement], float]] = {
    "Dc/0/Voltage": lambda measurement: measurement.voltage,
    "Dc/0/Current": lambda measurement: measurement.current,
    "Soc": lambda measurement: measurement.state_of_charge,
    "System/MinCellVoltage": lambda measurement: measurement.lowest_cell,
    "System/MaxCellVoltage": lambda measurement: measurement.highest_cell,
    "System/Temperature1": lambda measurement: measurement.cell_temperatures[0],
    "System/Temperature2": lambda measurement: measurement.cell_temperatures[1],
    "System/MOSTemperature": lambda measurement: measurement.mosfet_temperature,
    "History/ChargeCycles": lambda measurement: measurement.charge_cycles,
    "Balancing": lambda measurement: measurement.balancing,
}


@dataclass(frozen=True)
class OldDriverReport:
    recorded_at: Timestamp
    service: str
    values: dict[DbusPath, float | str | None]

    @classmethod
    def from_row(cls, row: Row) -> "OldDriverReport":
        values = row["values"]
        if not isinstance(values, dict):
            raise TypeError(f"expected values, not {values!r}")
        return cls(float(str(row["time"])), str(row["service"]), values)

    def is_from_multiplus(self) -> bool:
        return ".vebus." in self.service

    def is_controlling(self) -> bool:
        return self.values.get("DeviceInstance") == CONTROLLING_INSTANCE

    @property
    def port(self) -> PortName:
        return self.service.rsplit(".", 1)[-1]

    def number(self, path: DbusPath) -> float | None:
        value = self.values.get(path)
        return value if isinstance(value, int | float) else None


def old_driver_reports(file: Path) -> list[OldDriverReport]:
    return [OldDriverReport.from_row(row) for row in rows(file) if "values" in row]


def decoding_deviations(
    receptions: Iterable[tuple[PortName, Reception]], reports: Iterable[OldDriverReport]
) -> tuple[Counter[DbusPath], dict[DbusPath, list[str]]]:
    """A published value is right if it appears in one of the last telegrams of this port."""
    by_port: dict[PortName, list[Reception]] = defaultdict(list)
    for port, reception in receptions:
        by_port[port].append(reception)
    checked: Counter[DbusPath] = Counter()
    deviations: dict[DbusPath, list[str]] = defaultdict(list)
    for report in reports:
        latest = [
            reception.measurement
            for reception in by_port[report.port]
            if 0 <= report.recorded_at - reception.timestamp <= MAX_AGE_SECONDS
        ]
        for path, read in COMPARABLE_VALUES.items() if latest else ():
            old_value = report.number(path)
            checked[path] += 1
            if old_value is None or all(abs(read(measurement) - old_value) > TOLERANCE for measurement in latest):
                deviations[path].append(f"{report.port}: old {old_value}, new {read(latest[-1])}")
    return checked, deviations


def pauses(receptions: Iterable[Reception]) -> list[Pause]:
    """The replaced driver queries Home Assistant without a time limit and stands still while the network stalls.
    Without its requests the responses of all packs are missing. The new driver asks for itself and would have
    received them."""
    timestamps = sorted(reception.timestamp for reception in receptions)
    return [(last, following) for last, following in pairwise(timestamps) if following - last > SILENT_AFTER]


def follows_pause(timestamp: Timestamp, all_pauses: Iterable[Pause]) -> bool:
    return any(start < timestamp <= end + AFTERMATH_OF_A_PAUSE_SECONDS for start, end in all_pauses)


def settled_states(receptions: list[Reception], history: VictronHistory) -> list[BatteryState]:
    settled_from = receptions[0].timestamp + WARM_UP_SECONDS
    all_pauses = pauses(receptions)
    return [
        state
        for state in states(iter(receptions), history)
        if state.situation.now >= settled_from and not follows_pause(state.situation.now, all_pauses)
    ]


def victron_history(reports: Iterable[OldDriverReport]) -> VictronHistory:
    return [
        (report.recorded_at, VictronValues(report.number("Dc/0/Voltage"), report.number("Dc/0/Current")))
        for report in reports
        if report.is_from_multiplus()
    ]


def span(values: Iterable[float | None], unit: str) -> str:
    known = [value for value in values if value is not None]
    if not known:
        return "no values"
    return f"{min(known):8.2f} to {max(known):8.2f} {unit}, median {median(known):8.2f}"


def print_decoding(checked: Counter[DbusPath], deviations: dict[DbusPath, list[str]]) -> None:
    print("Decoding: deviating of checked values")
    for path, count in checked.items():
        examples = "; ".join(deviations[path][:3])
        print(f"  {path:24} {len(deviations[path]):6} of {count:6}  {examples}")


def print_battery(
    new_states: list[BatteryState], old_reports: list[OldDriverReport], victron: list[OldDriverReport]
) -> None:
    print("Whole battery")
    print(f"  Charge limit new      {span((state.charge_limit for state in new_states), 'A')}")
    print(f"  Charge limit old      {span((report.number('Info/MaxChargeCurrent') for report in old_reports), 'A')}")
    print(f"  Discharge limit new   {span((state.discharge_limit for state in new_states), 'A')}")
    print(f"  Discharge limit old   {span((report.number('Info/MaxDischargeCurrent') for report in old_reports), 'A')}")
    print(f"  Charge voltage new    {span((state.charge_voltage for state in new_states), 'V')}")
    print(f"  Charge voltage old    {span((report.number('Info/MaxChargeVoltage') for report in old_reports), 'V')}")
    print(f"  State of charge new   {span((state.state_of_charge for state in new_states), '%')}")
    print(f"  SoC at the MultiPlus  {span((report.number('Soc') for report in victron), '%')}")
    print(f"  Current packs-Victron {span(map(current_difference, new_states), 'A')}")
    print(f"  the same, smoothed    {span(smoothed_current_differences(new_states), 'A')}")
    print(f"  Voltage Victron-new   {span(map(voltage_difference, new_states), 'V')}")
    print(f"  Alarms new            {dict(Counter(name for state in new_states for name in state.alarms)) or 'none'}")
    with_missing_pack = sum(not state.situation.all_respond() for state in new_states)
    print(f"  Seconds with a missing pack: {with_missing_pack} of {len(new_states)}")


def print_pauses(all_pauses: list[Pause]) -> None:
    print("Pauses of the replaced driver, not counted afterwards")
    for start, end in all_pauses:
        print(f"  {datetime.fromtimestamp(start):%H:%M:%S} for {end - start:.0f} s")


def current_difference(state: BatteryState) -> float | None:
    current = state.situation.victron.current
    return None if current is None else state.situation.visible_current - current


def smoothed_current_differences(states: Iterable[BatteryState]) -> Iterator[float]:
    """From the smoothed difference the driver tells whether a silent pack carries current. If all respond, it is
    pure measuring deviation and must stay well below the current of one pack."""
    smoothing = Smoothing(TIME_CONSTANT)
    for state in states:
        difference = current_difference(state)
        if difference is not None:
            smoothing.add(state.situation.now, difference)
            yield smoothing.value


def voltage_difference(state: BatteryState) -> float | None:
    victron = state.situation.victron.voltage
    return None if victron is None or state.voltage is None else victron - state.voltage


def main() -> None:
    telegrams, old = map(Path, sys.argv[1:])
    by_port = list(received_measurements(telegrams))
    receptions = [reception for _, reception in by_port]
    reports = old_driver_reports(old)
    batteries = [report for report in reports if not report.is_from_multiplus()]
    print_decoding(*decoding_deviations(by_port, batteries))
    print_pauses(pauses(receptions))
    print_battery(
        settled_states(receptions, victron_history(reports)),
        [report for report in batteries if report.is_controlling()],
        [report for report in reports if report.is_from_multiplus()],
    )


if __name__ == "__main__":
    main()
