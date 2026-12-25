from dataclasses import replace

import pytest
from builders import AT_REST, NEW_LF304, NEW_MB31, OLD_LF304, PACKS, Installation, with_current


def test_healthy_installation_is_one_battery() -> None:
    installation = Installation()
    installation.current(90)

    state = installation.run(120)

    assert (state.current, state.voltage, state.state_of_charge) == pytest.approx((90, 53.12, 50))
    assert (state.charge_limit, state.discharge_limit, state.capacity_ah) == (300, 300, 922)
    assert state.alarms == {}


def test_single_missed_responses_change_nothing() -> None:
    installation = Installation()
    installation.run(10)
    installation.silent_packs = {NEW_MB31}

    assert installation.run(5).situation.all_respond()
    assert not installation.run(1).situation.all_respond()


def test_silent_pack_with_current_stays_connected_for_one_hour() -> None:
    installation = Installation()
    installation.current(90)
    installation.run(120)
    installation.silent_packs = {NEW_MB31}

    state = installation.run(3600)
    assert (state.charge_limit, state.current) == pytest.approx((150, 90))
    assert state.alarms == {"BmsCable": 1}
    assert state.situation.silent.keys() == {NEW_MB31}
    state = installation.run(10)
    assert (state.charge_limit, state.discharge_limit) == (0, 300)


def test_silent_pack_without_current_counts_as_disconnected_after_one_minute() -> None:
    installation = Installation()
    installation.silent_packs = installation.disconnected_packs = {NEW_MB31}
    installation.current(90)
    installation.run(30)
    assert installation.run(1).situation.silent

    state = installation.run(300)

    assert state.situation.disconnected == {NEW_MB31}
    assert state.charge_limit == pytest.approx(200)
    assert state.capacity_ah == 608
    assert installation.run(4000).charge_limit == pytest.approx(200)


def test_when_idle_the_silent_pack_counts_as_connected_to_be_safe() -> None:
    installation = Installation()
    installation.silent_packs = installation.disconnected_packs = {NEW_MB31}
    installation.current(8)

    assert installation.run(300).situation.silent.keys() == {NEW_MB31}


def test_without_victron_values_there_is_no_verdict_on_disconnected_packs() -> None:
    installation = Installation()
    installation.victron_reachable = False
    installation.silent_packs = installation.disconnected_packs = {NEW_MB31}
    installation.current(90)

    assert installation.run(300).situation.silent.keys() == {NEW_MB31}


def test_disconnected_pack_that_carries_current_again_is_noticed() -> None:
    installation = Installation()
    installation.silent_packs = installation.disconnected_packs = {NEW_MB31}
    installation.current(90)
    installation.run(120)
    installation.disconnected_packs = set()
    installation.current(90)

    state = installation.run(10)

    assert state.situation.silent.keys() == {NEW_MB31}
    assert state.charge_limit <= 150


def test_returned_pack_counts_again_at_once() -> None:
    installation = Installation()
    installation.run(10)
    installation.silent_packs = {NEW_MB31}
    installation.run(60)
    installation.silent_packs = set()

    assert installation.run(1).situation.all_respond()
    assert installation.run(60).charge_limit == 300


def test_without_any_response_charging_ends_at_once_and_discharging_after_five_minutes() -> None:
    installation = Installation()
    installation.run(10)
    installation.silent_packs = set(PACKS)

    state = installation.run(6)
    assert (state.charge_limit, state.discharge_limit, state.alarms) == (0, 300, {"BmsCable": 2})
    assert installation.run(290).discharge_limit == 300
    assert installation.run(10).discharge_limit == 0


def test_limits_rise_slowly_and_fall_at_once() -> None:
    installation = Installation()
    installation.run(10)
    cold = replace(AT_REST, cell_temperatures=(5, 5))
    installation.measurements[OLD_LF304] = cold
    reduced = installation.run(1).charge_limit
    installation.measurements[OLD_LF304] = AT_REST

    assert reduced == pytest.approx(152)
    assert installation.run(1).charge_limit == pytest.approx(155)


def test_state_of_charge_does_not_jump_when_a_pack_falls_silent() -> None:
    installation = Installation()
    installation.measurements[NEW_MB31] = replace(AT_REST, state_of_charge=80)
    before = installation.run(10).state_of_charge
    installation.silent_packs = {NEW_MB31}

    assert installation.run(10).state_of_charge == pytest.approx(before)

    for pack in (OLD_LF304, NEW_LF304):
        installation.measurements[pack] = replace(AT_REST, state_of_charge=55)
    assert installation.run(1).state_of_charge == pytest.approx((608 * 55 + 314 * 85) / 922)


def test_alarms_of_all_packs_with_the_highest_severity() -> None:
    installation = Installation()
    installation.measurements[OLD_LF304] = replace(AT_REST, alarms={"LowSoc": 1})
    installation.measurements[NEW_MB31] = replace(AT_REST, alarms={"LowSoc": 2, "HighVoltage": 2})

    assert installation.run(1).alarms == {"LowSoc": 2, "HighVoltage": 2}


def test_two_silent_packs_do_not_stop_discharging() -> None:
    """On 2026-12-24 two data connectors were unplugged for two hours. Venus blocked charging and discharging."""
    installation = Installation()
    installation.current(-60)
    installation.run(120)
    installation.silent_packs = {NEW_MB31, NEW_LF304}

    state = installation.run(7200)

    assert state.situation.silent.keys() == {NEW_MB31, NEW_LF304}
    assert state.current == pytest.approx(-60)
    assert state.discharge_limit == pytest.approx(150)
    assert state.charge_limit == 0


def test_short_deviation_does_not_turn_a_disconnected_pack_into_a_connected_one() -> None:
    """Victron and the BMS do not measure at the same moment, during load changes they briefly differ by up to 19 A."""
    installation = Installation()
    installation.silent_packs = installation.disconnected_packs = {NEW_MB31}
    installation.current(90)
    installation.run(120)

    installation.victron_deviation = 9
    assert installation.run(2).situation.disconnected == {NEW_MB31}
    assert installation.run(60).situation.disconnected == set()


@pytest.mark.parametrize("total_current", [*range(-60, 0, 5), *range(5, 65, 5)])
@pytest.mark.parametrize("deviation", [-4.2, 4.2])
def test_twice_the_measured_deviation_never_makes_a_connected_pack_look_disconnected(
    total_current: int, deviation: float
) -> None:
    """At most 2.1 A smoothed and at least 30 % current share per pack were measured."""
    installation = Installation()
    for pack, share in {OLD_LF304: 0.35, NEW_MB31: 0.30, NEW_LF304: 0.35}.items():
        installation.measurements[pack] = with_current(share * total_current)
    installation.silent_packs = {NEW_MB31}
    installation.victron_deviation = deviation

    assert installation.run(120).situation.disconnected == set()


def test_when_another_pack_falls_silent_the_observation_starts_over() -> None:
    installation = Installation()
    installation.silent_packs = {NEW_MB31}
    installation.current(90)
    installation.run(120)
    installation.disconnected_packs = {NEW_MB31, NEW_LF304}
    installation.current(90)
    installation.silent_packs = {NEW_MB31, NEW_LF304}

    assert installation.run(60).situation.silent.keys() == {NEW_MB31, NEW_LF304}
    assert installation.run(60).situation.disconnected == {NEW_MB31, NEW_LF304}
