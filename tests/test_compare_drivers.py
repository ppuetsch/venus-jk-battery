from dataclasses import replace

import pytest
from builders import AT_REST
from compare_drivers import (
    COMPARABLE_VALUES,
    OldDriverReport,
    decoding_deviations,
    follows_pause,
    pauses,
)

from venus_jk_battery.measurement import Measurement
from venus_jk_battery.situation import Reception

REPORTED: dict[str, float | str | None] = {path: read(AT_REST) for path, read in COMPARABLE_VALUES.items()}


def deviating_paths(measurement: Measurement, reported_at: float = 101) -> list[str]:
    report = OldDriverReport(reported_at, "com.victronenergy.battery.ttyUSB1", REPORTED)
    _, deviations = decoding_deviations([("ttyUSB1", Reception(measurement, 100))], [report])
    return list(deviations)


def test_equal_values_do_not_deviate() -> None:
    assert deviating_paths(AT_REST) == []


@pytest.mark.parametrize(
    ("measurement", "path"),
    [
        (replace(AT_REST, current=0.2), "Dc/0/Current"),
        (replace(AT_REST, cell_temperatures=(25, 24)), "System/Temperature2"),
        (replace(AT_REST, state_of_charge=51), "Soc"),
    ],
)
def test_deviation_is_noticed(measurement: Measurement, path: str) -> None:
    assert deviating_paths(measurement) == [path]


def test_outdated_telegram_is_not_compared() -> None:
    assert deviating_paths(replace(AT_REST, current=0.2), reported_at=110) == []


def test_pause_without_any_response_is_noticed() -> None:
    receptions = [Reception(AT_REST, timestamp) for timestamp in (100, 101, 112, 113)]
    assert pauses(receptions) == [(101, 112)]


@pytest.mark.parametrize(("timestamp", "affected"), [(101, False), (112, True), (232, True), (233, False)])
def test_ticks_after_a_pause_do_not_count(timestamp: float, affected: bool) -> None:
    assert follows_pause(timestamp, [(101, 112)]) is affected
