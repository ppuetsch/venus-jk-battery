from dataclasses import replace

import pytest
from builders import AT_REST, NEW_LF304, NEW_MB31, OLD_LF304, PACKS, situation, three_packs, with_cell
from hypothesis import given
from hypothesis import strategies as st

from venus_jk_battery.situation import VictronValues
from venus_jk_battery.voltage import charge_voltage, reported_voltage

VOLTAGES = st.floats(48, 56)


def victron(voltage: float | None) -> VictronValues:
    return VictronValues(voltage=voltage, current=None)


def test_with_three_responses_the_highest_pack_counts() -> None:
    packs = three_packs() | {NEW_LF304: replace(AT_REST, voltage=53.3)}

    assert reported_voltage(situation(packs, victron=victron(53.6))) == 53.3


def test_if_a_pack_is_missing_victron_counts() -> None:
    packs = {OLD_LF304: AT_REST, NEW_LF304: AT_REST}

    assert reported_voltage(situation(packs, silent={NEW_MB31: 0}, victron=victron(53.5))) == 53.5
    assert reported_voltage(situation(packs, disconnected=[NEW_MB31], victron=victron(53.5))) == 53.5


def test_while_discharging_victron_is_lower_and_the_pack_counts() -> None:
    packs = {OLD_LF304: AT_REST, NEW_LF304: AT_REST}

    assert reported_voltage(situation(packs, silent={NEW_MB31: 0}, victron=victron(52.8))) == 53.12


@pytest.mark.parametrize(("victron_voltage", "reported"), [(53.7, 53.12), (53.8, 53.8), (52.0, 53.12)])
def test_with_implausible_difference_the_higher_value_counts(victron_voltage: float, reported: float) -> None:
    assert reported_voltage(situation(three_packs(), victron=victron(victron_voltage))) == reported


def test_without_packs_victron_counts_and_without_both_nothing() -> None:
    silent = dict.fromkeys(PACKS, 0.0)

    assert reported_voltage(situation({}, silent=silent, victron=victron(53.5))) == 53.5
    assert reported_voltage(situation({}, silent=silent)) is None


@given(st.lists(VOLTAGES, min_size=3, max_size=3), st.none() | VOLTAGES, st.integers(1, 3))
def test_never_less_than_the_highest_visible_pack(
    voltages: list[float], victron_voltage: float | None, count: int
) -> None:
    all_packs = {pack: replace(AT_REST, voltage=value) for pack, value in zip(PACKS, voltages, strict=True)}
    visible = dict(list(all_packs.items())[:count])
    silent = {pack: 0.0 for pack in PACKS if pack not in visible}

    reported = reported_voltage(situation(visible, silent=silent, victron=victron(victron_voltage)))

    assert reported is not None
    assert reported >= max(measurement.voltage for measurement in visible.values())


def test_equal_cells_charge_to_the_full_voltage() -> None:
    assert charge_voltage(situation(three_packs())) == pytest.approx(55.2)


@given(st.floats(3.33, 3.40))
def test_the_highest_cell_ends_at_3_45_volt(highest: float) -> None:
    measurement = with_cell(highest)

    voltage = charge_voltage(situation(three_packs() | {NEW_MB31: measurement}))

    assert voltage / 16 + (measurement.highest_cell - measurement.mean_cell) == pytest.approx(3.45)


def test_strong_outlier_reduces_at_most_to_the_float_voltage() -> None:
    assert charge_voltage(situation(three_packs(with_cell(3.6)))) == 53.2


def test_a_blocked_pack_does_not_determine_the_charge_voltage() -> None:
    blocked = replace(with_cell(3.6), charge_allowed=False)

    assert charge_voltage(situation(three_packs() | {NEW_MB31: blocked})) == pytest.approx(55.2)
