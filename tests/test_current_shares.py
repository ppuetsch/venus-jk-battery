from math import exp

import pytest
from hypothesis import given
from hypothesis import strategies as st

from venus_jk_battery.current_shares import CurrentShares

THREE = {"a": 1, "b": 1, "c": 1}


def measured(currents: dict[str, float], seconds: int = 120) -> CurrentShares:
    shares = CurrentShares()
    for now in range(seconds):
        shares.add(now, dict.fromkeys(currents, 1), currents)
    return shares


def test_without_measurement_the_equal_share_plus_surcharge_applies() -> None:
    assert measured({"a": 1, "b": 1, "c": 1}).share("a") == pytest.approx(0.4)


def test_a_single_pack_carries_everything() -> None:
    assert measured({"a": 1}).share("a") == 1


def test_measured_share_replaces_the_assumption() -> None:
    shares = measured({"a": 47, "b": 28, "c": 25})

    assert [shares.share(name) for name in "abc"] == pytest.approx([0.47, 0.28, 0.25])


def test_short_measurement_does_not_count_yet() -> None:
    assert measured({"a": 47, "b": 28, "c": 25}, seconds=59).share("a") == pytest.approx(0.4)


def test_a_barely_loaded_pack_keeps_a_minimum_share() -> None:
    assert measured({"a": 100, "b": 100, "c": 0}).share("c") == pytest.approx(1 / 6)


def test_small_current_keeps_the_last_measurement() -> None:
    shares = measured({"a": 47, "b": 28, "c": 25})
    shares.add(500, THREE, {"a": 0, "b": 5, "c": 0})

    assert shares.share("a") == pytest.approx(0.47)


def test_after_a_pause_one_skewed_value_does_not_displace_the_measurement() -> None:
    """On 2026-12-25 a load step made the discharge limit drop from 300 to 248 A this way."""
    shares = measured({"a": 33, "b": 33, "c": 34})
    shares.add(500, THREE, {"a": 3, "b": 3, "c": 3})
    shares.add(1000, THREE, {"a": 14, "b": 4, "c": 3})

    assert shares.share("a") == pytest.approx(0.33)


def test_after_a_pause_new_values_count_with_their_duration() -> None:
    shares = measured({"a": 20, "b": 40, "c": 40})
    shares.add(500, THREE, {"a": 0, "b": 0, "c": 0})
    for now in range(1000, 1031):
        shares.add(now, THREE, {"a": 40, "b": 30, "c": 30})

    new_weight = 1 - exp(-1)
    assert shares.share("a") == pytest.approx(0.2 + 0.2 * new_weight)


@pytest.mark.parametrize(("pause", "share"), [(3600, 0.47), (3601, 0.4)])
def test_measurement_expires_after_one_hour(pause: int, share: float) -> None:
    shares = measured({"a": 47, "b": 28, "c": 25}, seconds=120)
    shares.add(119 + pause, THREE, {"a": 0, "b": 0, "c": 0})

    assert shares.share("a") == pytest.approx(share)


def test_other_packs_discard_the_measurement() -> None:
    shares = measured({"a": 47, "b": 28, "c": 25})
    shares.add(500, {"a": 1, "b": 1}, {"a": 50, "b": 50})

    assert shares.share("a") == pytest.approx(0.6)


@given(st.lists(st.floats(0, 135), min_size=3, max_size=3).filter(lambda currents: sum(currents) >= 20))
def test_shares_never_underestimate_the_measurement(currents: list[float]) -> None:
    shares = measured(dict(zip("abc", currents, strict=True)))

    for name, current in zip("abc", currents, strict=True):
        assert shares.share(name) >= current / sum(currents) - 1e-9
