from itertools import pairwise

import pytest
from hypothesis import given
from hypothesis import strategies as st

from venus_jk_battery.entladekennfeld import entladestrom_lf304, entladestrom_mb31


@pytest.mark.parametrize(
    ("temperatur", "ladestand", "c_rate"),
    [
        (-40, 50, 0),
        (-35, 50, 0.1),
        (-20, 50, 0.5),
        (-10, 20, 0.5),
        (0, 10, 0.56),
        (0, 20, 1),
        (5, 10, 0.598),
        (25, 5, 0.38),
        (25, 100, 1),
        (60, 50, 1),
        (65, 50, 0),
    ],
)
def test_lf304_nach_datenblatt(temperatur: float, ladestand: int, c_rate: float) -> None:
    assert entladestrom_lf304(temperatur, ladestand, 3.3) == pytest.approx(c_rate * 304)


@pytest.mark.parametrize(
    ("temperatur", "p_rate"), [(-31, 0), (-30, 0), (-25, 0.25), (-20, 0.5), (0, 0.5), (55, 0.5), (57.5, 0.25), (60, 0)]
)
def test_mb31_nach_datenblatt(temperatur: float, p_rate: float) -> None:
    assert entladestrom_mb31(temperatur, 50, 3.2) == pytest.approx(p_rate * 1004.8 / 3.2)


@pytest.mark.parametrize("ladestand", [0, 3, 5])
def test_lf304_entlaedt_auch_bei_gemeldeten_null_prozent(ladestand: int) -> None:
    assert entladestrom_lf304(25, ladestand, 3.3) == pytest.approx(0.38 * 304)


@given(st.floats(0, 100))
def test_lf304_erlaubt_bei_waerme_nie_weniger_als_bei_kaelte(ladestand: float) -> None:
    stroeme = [entladestrom_lf304(temperatur, ladestand, 3.3) for temperatur in range(-40, 61)]

    assert all(kaelter <= waermer + 1e-9 for kaelter, waermer in pairwise(stroeme))
