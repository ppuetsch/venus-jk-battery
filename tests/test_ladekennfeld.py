from dataclasses import replace

import pytest
from bausteine import RUHIG
from hypothesis import given
from hypothesis import strategies as st

from venus_jk_battery.ladekennfeld import (
    LF304_DAUERLADEN,
    LF304_LADESTAND,
    ladestrom_lf304,
    ladestrom_mb31,
    moegliche_temperaturen,
    zulaessiger_ladestrom,
)

TEMPERATUREN = tuple(LF304_DAUERLADEN)


@pytest.mark.parametrize("temperatur", TEMPERATUREN)
def test_lf304_trifft_die_tabelle(temperatur: int) -> None:
    berechnet = [ladestrom_lf304(temperatur, ladestand, 3.3) for ladestand in LF304_LADESTAND]

    assert berechnet == pytest.approx([304 * c_rate for c_rate in LF304_DAUERLADEN[temperatur]])


@given(st.floats(-20, 70), st.floats(0, 100))
def test_lf304_bleibt_zwischen_den_nachbarwerten(temperatur: float, ladestand: float) -> None:
    naechste_zeilen = [
        max((t for t in TEMPERATUREN if t <= temperatur), default=TEMPERATUREN[0]),
        min((t for t in TEMPERATUREN if t >= temperatur), default=TEMPERATUREN[-1]),
    ]
    werte = [304 * c_rate for zeile in naechste_zeilen for c_rate in LF304_DAUERLADEN[zeile]]

    assert min(werte) - 1e-9 <= ladestrom_lf304(temperatur, ladestand, 3.3) <= max(werte) + 1e-9


@pytest.mark.parametrize("ladestand", [98, 99, 100])
def test_lf304_laedt_auch_bei_gemeldeten_100_prozent(ladestand: int) -> None:
    assert ladestrom_lf304(25, ladestand, 3.3) == 152


@pytest.mark.parametrize(
    ("temperatur", "p_rate"),
    [(-0.1, 0), (0, 0.05), (5, 0.12), (7.5, 0.21), (10, 0.3), (15, 0.5), (55, 0.5), (57.5, 0.25), (60, 0), (70, 0)],
)
def test_mb31_nach_datenblatt(temperatur: float, p_rate: float) -> None:
    assert ladestrom_mb31(temperatur, 50, 3.2) == pytest.approx(p_rate * 1004.8 / 3.2)


@pytest.mark.parametrize(("angezeigt", "moeglich"), [(18, (18, 19)), (-3, (-4, -3)), (0, (-1, 0, 1))])
def test_abgeschnittene_temperaturen(angezeigt: int, moeglich: tuple[int, ...]) -> None:
    assert moegliche_temperaturen(angezeigt) == moeglich


def test_mb31_laedt_nicht_wenn_der_fuehler_null_grad_zeigt() -> None:
    assert zulaessiger_ladestrom(ladestrom_mb31, replace(RUHIG, zelltemperaturen=(0, 5))) == 0


@pytest.mark.parametrize("temperaturen", [(5, 25), (25, 5)])
def test_der_unguenstigere_fuehler_gilt(temperaturen: tuple[int, int]) -> None:
    messung = replace(RUHIG, zelltemperaturen=temperaturen)

    assert zulaessiger_ladestrom(ladestrom_lf304, messung) == pytest.approx(0.25 * 304)


def test_hitze_zaehlt_mit_dem_abgeschnittenen_grad() -> None:
    messung = replace(RUHIG, zelltemperaturen=(59, 59))

    assert zulaessiger_ladestrom(ladestrom_lf304, messung) == pytest.approx(0.28 * 304)
