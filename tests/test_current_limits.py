from dataclasses import replace

import pytest
from builders import AT_REST, NEW_LF304, NEW_MB31, OLD_LF304, PACKS, situation, three_packs, with_cell, with_current

from venus_jk_battery.current_limits import CurrentLimits, LimitCalculation, charge_limits_per_pack
from venus_jk_battery.measurement import Measurement
from venus_jk_battery.packs import Pack
from venus_jk_battery.situation import Situation, VictronValues

SHARE_PER_PACK_OF_THREE = 0.4
SHARE_PER_PACK_OF_TWO = 0.6
MB31_BY_DATASHEET = 0.8 * 0.5 * 1004.8 / 3.32


def limits(given_situation: Situation) -> CurrentLimits:
    return LimitCalculation().compute(given_situation)


def without(failed_pack: Pack) -> dict[Pack, Measurement]:
    return {pack: AT_REST for pack in PACKS if pack is not failed_pack}


def internally_switched_off(pack: Pack) -> dict[Pack, Measurement]:
    return three_packs() | {pack: replace(AT_REST, charge_allowed=False, discharge_allowed=False)}


def test_all_healthy_packs_reach_the_total_limit() -> None:
    assert limits(situation(three_packs())) == CurrentLimits(charge=300, discharge=300)


@pytest.mark.parametrize("pack", [OLD_LF304, NEW_MB31])
@pytest.mark.parametrize("visible", [True, False])
def test_busbar_pack_failure_reduces_to_100_ampere_per_pack(pack: Pack, visible: bool) -> None:
    failed = situation(internally_switched_off(pack)) if visible else situation(without(pack), disconnected=[pack])

    result = limits(failed)

    assert (result.charge, result.discharge) == pytest.approx((100 / SHARE_PER_PACK_OF_TWO,) * 2)


def test_failure_of_the_middle_pack_leaves_every_pack_its_full_limit() -> None:
    expected = MB31_BY_DATASHEET / SHARE_PER_PACK_OF_TWO

    assert limits(situation(internally_switched_off(NEW_LF304))).discharge == pytest.approx(expected)


def test_pack_blocked_only_for_charging_keeps_discharging() -> None:
    packs = three_packs() | {OLD_LF304: replace(AT_REST, charge_allowed=False)}

    result = limits(situation(packs))

    assert (result.charge, result.discharge) == pytest.approx((100 / SHARE_PER_PACK_OF_TWO, 300))


def test_charge_limit_per_pack_follows_its_own_datasheet() -> None:
    at_ten_degrees = replace(AT_REST, cell_temperatures=(10, 10), state_of_charge=70)

    limits_per_pack = charge_limits_per_pack(situation(three_packs(at_ten_degrees)))

    assert limits_per_pack[OLD_LF304] == limits_per_pack[NEW_LF304] == pytest.approx(0.8 * 0.37 * 304)
    assert limits_per_pack[NEW_MB31] == pytest.approx(0.8 * 0.3 * 1004.8 / 3.32)


def test_blocked_pack_may_not_charge_and_silent_pack_is_absent() -> None:
    packs = {OLD_LF304: replace(AT_REST, charge_allowed=False), NEW_LF304: AT_REST}

    limits_per_pack = charge_limits_per_pack(situation(packs, silent={NEW_MB31: 0}))

    assert limits_per_pack == {OLD_LF304: 0, NEW_LF304: 100}


def test_silent_pack_halves_only_charging() -> None:
    with_silent_pack = situation(without(NEW_MB31), silent={NEW_MB31: 0})

    assert limits(with_silent_pack) == CurrentLimits(charge=150, discharge=300)


@pytest.mark.parametrize(("duration", "charge"), [(3599, 150), (3600, 0)])
def test_after_one_silent_hour_charging_ends(duration: int, charge: int) -> None:
    with_silent_pack = situation(without(NEW_MB31), now=duration, silent={NEW_MB31: 0})

    assert limits(with_silent_pack) == CurrentLimits(charge=charge, discharge=300)


@pytest.mark.parametrize(("seconds", "discharge"), [(1, 300), (299, 300), (300, 0)])
def test_without_any_response_charging_ends_first_then_discharging(seconds: int, discharge: int) -> None:
    calculation = LimitCalculation()
    calculation.compute(situation(three_packs()))

    with_silent_pack = situation({}, now=seconds, silent=dict.fromkeys(PACKS, 1))

    assert calculation.compute(with_silent_pack) == CurrentLimits(charge=0, discharge=discharge)


def test_before_the_first_response_nothing_flows() -> None:
    assert limits(situation({}, silent=dict.fromkeys(PACKS, 0))) == CurrentLimits(charge=0, discharge=0)


def test_if_all_packs_are_blocked_nothing_flows() -> None:
    blocked = replace(AT_REST, charge_allowed=False, discharge_allowed=False)

    assert limits(situation(three_packs(blocked))) == CurrentLimits(charge=0, discharge=0)


def test_the_coldest_pack_limits_through_its_share() -> None:
    packs = three_packs() | {OLD_LF304: replace(AT_REST, cell_temperatures=(5, 25))}

    datasheet = 0.25 * 304 * 0.8
    assert limits(situation(packs)).charge == pytest.approx(datasheet / SHARE_PER_PACK_OF_THREE)


@pytest.mark.parametrize(("cell", "share"), [(3.45, 1), (3.50, 0.05), (3.55, 0), (3.65, 0)])
def test_high_cell_limits_charging(cell: float, share: float) -> None:
    packs = three_packs() | {NEW_LF304: with_cell(cell)}

    assert limits(situation(packs)).charge == pytest.approx(min(300, 135 * share / SHARE_PER_PACK_OF_THREE))


@pytest.mark.parametrize(("cell", "share"), [(3.13, 1), (3.12, 0.06), (3.00, 0), (2.5, 0)])
def test_low_cell_limits_discharging(cell: float, share: float) -> None:
    packs = three_packs() | {NEW_LF304: with_cell(cell)}

    assert limits(situation(packs)).discharge == pytest.approx(min(300, 135 * share / SHARE_PER_PACK_OF_THREE))


@pytest.mark.parametrize("degrees", [-5, 0, 5, 14, 40])
def test_cold_no_longer_limits_discharging(degrees: int) -> None:
    measurement = replace(AT_REST, cell_temperatures=(degrees, degrees))

    assert limits(situation(three_packs(measurement))).discharge == 300


def test_severe_frost_limits_discharging_by_datasheet() -> None:
    measurement = replace(AT_REST, cell_temperatures=(-20, -20))

    # A displayed −20 °C can be as low as −21 °C.
    lf304_at_minus_21 = 0.8 * 304 * (0.5 - 0.025)
    assert limits(situation(three_packs(measurement))).discharge == pytest.approx(
        min(lf304_at_minus_21, 0.9 * MB31_BY_DATASHEET) / SHARE_PER_PACK_OF_THREE
    )


@pytest.mark.parametrize(("degrees", "share"), [(45, 0.5), (50, 0)])
def test_heat_limits_discharging_as_before(degrees: int, share: float) -> None:
    hot = {OLD_LF304: replace(AT_REST, cell_temperatures=(25, degrees))}

    assert limits(situation(three_packs() | hot)).discharge == pytest.approx(135 * share / SHARE_PER_PACK_OF_THREE)


def test_the_worst_visible_pack_stands_in_for_the_silent_one() -> None:
    cold = replace(AT_REST, cell_temperatures=(5, 5))
    packs = {OLD_LF304: cold, NEW_LF304: AT_REST}
    mb31_at_5_degrees = 0.8 * 0.12 * 1004.8 / 3.32

    computed = limits(situation(packs, silent={NEW_MB31: 0})).charge

    assert computed == pytest.approx(0.5 * mb31_at_5_degrees / SHARE_PER_PACK_OF_THREE)


def test_no_pack_exceeds_its_limit_with_uneven_sharing() -> None:
    calculation = LimitCalculation()
    packs = {OLD_LF304: with_current(-60), NEW_MB31: with_current(-20), NEW_LF304: with_current(-20)}
    for now in range(120):
        result = calculation.compute(situation(packs, now=now))

    assert result.discharge * 0.6 == pytest.approx(135)


def test_hidden_current_counts_as_the_share_of_the_silent_packs() -> None:
    calculation = LimitCalculation()
    packs = {OLD_LF304: with_current(-20), NEW_LF304: with_current(-20)}
    for now in range(120):
        result = calculation.compute(
            situation(packs, now=now, silent={NEW_MB31: 0}, victron=VictronValues(voltage=53, current=-100))
        )

    assert result.discharge * 0.6 == pytest.approx(MB31_BY_DATASHEET)
