"""Runs a recording through the battery logic and shows what the new driver would have published.

Usage: PYTHONPATH=src python tools/replay.py <recording.jsonl> <calibration_recording.jsonl>
The second recording provides voltage and current of the MultiPlus.
"""

import json
import sys
from bisect import bisect_right
from collections.abc import Iterator
from pathlib import Path

from venus_jk_battery.battery import Battery, BatteryState
from venus_jk_battery.measurement import parse_measurement
from venus_jk_battery.packs import Pack, identify_pack
from venus_jk_battery.situation import Reception, VictronValues

PRINT_EVERY_SECONDS = 15

type Timestamp = float
type PortName = str
type Row = dict[str, object]
type VictronHistory = list[tuple[Timestamp, VictronValues]]


def rows(file: Path) -> list[Row]:
    return [json.loads(row) for row in file.read_text(encoding="utf-8").splitlines()]


def received_measurements(file: Path) -> Iterator[tuple[PortName, Reception]]:
    """The recording contains a response in several fragments, it ends with the next request. As in the driver, the
    timestamp is that of the request it belongs to."""
    fragments: dict[PortName, bytes] = {}
    requested_at: dict[PortName, Timestamp] = {}
    for row in rows(file):
        port, data = str(row["port"]), bytes.fromhex(str(row["data"]))
        if row["direction"] == "response":
            fragments[port] = fragments.get(port, b"") + data
            continue
        if port in requested_at and port in fragments:
            for reception in _reception(fragments[port], requested_at[port]):
                yield port, reception
        fragments.pop(port, None)
        requested_at[port] = float(str(row["time"]))


def _reception(response: bytes, timestamp: Timestamp) -> Iterator[Reception]:
    try:
        yield Reception(parse_measurement(response), timestamp)
    except ValueError as error:
        print(f"rejected: {error}")


def victron_history(file: Path) -> VictronHistory:
    return [
        (
            float(str(row["time"])),
            VictronValues(float(str(row["victron_voltage"])), float(str(row["victron_current"]))),
        )
        for row in rows(file)
    ]


def at_time(history: VictronHistory, timestamp: Timestamp) -> VictronValues:
    position = bisect_right([recorded_at for recorded_at, _ in history], timestamp)
    return history[max(0, position - 1)][1]


def states(measurements: Iterator[Reception], history: VictronHistory) -> Iterator[BatteryState]:
    battery = Battery()
    receptions: dict[Pack, Reception] = {}
    next_tick = 0.0
    for reception in measurements:
        receptions[identify_pack(reception.measurement)] = reception
        if reception.timestamp >= next_tick:
            next_tick = reception.timestamp + 1
            victron = at_time(history, reception.timestamp)
            yield battery.update(reception.timestamp, receptions, victron)


def print_state(state: BatteryState) -> None:
    packs = " ".join(
        f"{pack.identifier}={measurement.current:6.1f}{'' if measurement.charge_allowed else '*'}"
        for pack, measurement in sorted(state.situation.visible.items(), key=lambda item: item[0].identifier)
    )
    print(
        f"{packs} | Victron {state.situation.victron.current:6.1f} A | reports {state.voltage} V "
        f"{state.current:6.1f} A {state.state_of_charge:.1f} % | up to {state.charge_voltage:.2f} V, "
        f"charge {state.charge_limit:.0f} A, discharge {state.discharge_limit:.0f} A {state.alarms or ''}"
    )


def main() -> None:
    recording, calibration_recording = map(Path, sys.argv[1:])
    history = victron_history(calibration_recording)
    measurements = (reception for _, reception in received_measurements(recording))
    for number, state in enumerate(states(measurements, history)):
        if number % PRINT_EVERY_SECONDS == 0:
            print_state(state)


if __name__ == "__main__":
    main()
