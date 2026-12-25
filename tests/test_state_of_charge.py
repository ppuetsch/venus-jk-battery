from dataclasses import replace

import pytest
from builders import AT_REST, NEW_LF304, NEW_MB31, OLD_LF304, situation, three_packs

from venus_jk_battery.measurement import Measurement
from venus_jk_battery.state_of_charge import StateOfChargeEstimate


def charged_to(percent: float) -> Measurement:
    return replace(AT_REST, state_of_charge=percent)


@pytest.mark.parametrize(("before", "after", "silent_pack"), [(50, 60, 100), (50, 30, 0)])
def test_estimated_state_of_charge_stays_between_0_and_100(before: int, after: int, silent_pack: int) -> None:
    estimate = StateOfChargeEstimate()
    initial = 95 if after > before else 5
    estimate.compute(situation(three_packs(charged_to(before)) | {NEW_MB31: charged_to(initial)}))

    visible = {OLD_LF304: charged_to(after), NEW_LF304: charged_to(after)}
    result = estimate.compute(situation(visible, silent={NEW_MB31: 0}))

    assert result == pytest.approx((608 * after + 314 * silent_pack) / 922)


def test_without_any_response_the_last_state_of_charge_remains() -> None:
    estimate = StateOfChargeEstimate()
    estimate.compute(situation(three_packs(charged_to(70))))

    assert estimate.compute(situation({}, silent={OLD_LF304: 0, NEW_MB31: 0, NEW_LF304: 0})) == 70


def test_a_pack_never_seen_does_not_count() -> None:
    assert StateOfChargeEstimate().compute(situation({OLD_LF304: charged_to(70)}, silent={NEW_MB31: 0})) == 70


def test_previously_disconnected_pack_continues_from_its_last_state_of_charge() -> None:
    estimate = StateOfChargeEstimate()
    estimate.compute(situation(three_packs(charged_to(70))))
    visible = {OLD_LF304: charged_to(70), NEW_LF304: charged_to(70)}
    estimate.compute(situation(visible, disconnected=[NEW_MB31]))

    assert estimate.compute(situation(visible, silent={NEW_MB31: 0})) == 70
